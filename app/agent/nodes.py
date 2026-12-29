"""Graph node factories for LLM invocation, budgeted tool execution, and finalization."""

import json
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.config import get_stream_writer
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime

from app.agent.edges import check_budget_limit, get_pending_tool_calls
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.state import AgentState, ExecutionStatus
from app.core.config import Settings
from app.core.exceptions import classify_llm_error
from app.core.logging import get_logger
from app.security.framing import build_canary_instruction, frame_untrusted_content, generate_nonce
from app.security.policy import (
    SecurityPolicy,
    canonical_tool_call_signature,
    validate_tool_arg_strings,
)
from app.security.redaction import TextRedactor
from app.security.sanitizer import sanitize_tool_error_text, sanitize_untrusted_label

logger = get_logger(__name__)

_TRUNCATION_SUFFIX = "\n...[truncated: exceeded AGENT_MAX_TOOL_RESULT_CHARS]"

NodeFn = Callable[..., Awaitable[dict[str, Any]]]


def _default_policy(settings: Settings) -> SecurityPolicy:
    return SecurityPolicy(
        input_sanitization=settings.security_input_sanitization,
        frame_tool_outputs=settings.security_frame_tool_outputs,
        injection_detection_mode=settings.security_injection_detection_mode,
        redact_output_secrets=settings.security_redact_output_secrets,
        max_identical_tool_calls=settings.security_max_identical_tool_calls,
        max_tool_arg_string_chars=settings.security_max_tool_arg_string_chars,
        canary_enabled=settings.security_canary_enabled,
        secrets=settings.secret_values(),
    )


def _ensure_tool_node_config(config: RunnableConfig | None) -> RunnableConfig:
    """Ensure ToolNode receives a config carrying a Runtime (for direct unit calls)."""
    if config is not None:
        configurable = config.get("configurable")
        if isinstance(configurable, dict) and "__pregel_runtime" in configurable:
            return config
        merged = dict(config)
        merged_cfg = dict(configurable) if isinstance(configurable, dict) else {}
        merged_cfg["__pregel_runtime"] = Runtime()
        merged["configurable"] = merged_cfg
        return merged  # type: ignore[return-value]
    return {"configurable": {"__pregel_runtime": Runtime()}}


def _emit_custom_event(payload: dict[str, Any]) -> None:
    """Emit a custom LangGraph streaming event when running inside a graph stream."""
    try:
        writer = get_stream_writer()
        writer(payload)
    except Exception:
        # Safe no-op when nodes are executed directly in unit tests outside a graph context.
        pass


def truncate_tool_content(content: Any, max_chars: int) -> tuple[Any, bool]:
    """Bound oversized tool output strings to `max_chars` characters."""
    if isinstance(content, str):
        if len(content) <= max_chars:
            return content, False
        keep = max(0, max_chars - len(_TRUNCATION_SUFFIX))
        return content[:keep] + _TRUNCATION_SUFFIX, True

    if isinstance(content, list):
        serialized = json.dumps(content, ensure_ascii=False, default=str)
        if len(serialized) <= max_chars:
            return content, False
        keep = max(0, max_chars - len(_TRUNCATION_SUFFIX))
        return serialized[:keep] + _TRUNCATION_SUFFIX, True

    text = str(content)
    if len(text) <= max_chars:
        return content, False
    keep = max(0, max_chars - len(_TRUNCATION_SUFFIX))
    return text[:keep] + _TRUNCATION_SUFFIX, True


def _format_tool_error(exc: Exception, redactor: TextRedactor | None = None) -> str:
    """Format tool execution exceptions into safe, concise messages for the model."""
    safe_detail = sanitize_tool_error_text(str(exc))
    if redactor is not None:
        safe_detail = redactor.redact_text(safe_detail)
    return f"Tool execution failed ({type(exc).__name__}): {safe_detail}"


def _build_denial_message(
    tool_call_id: str,
    tool_name: str,
    reason: str,
    redactor: TextRedactor | None = None,
) -> ToolMessage:
    """Create a structured error ToolMessage for a tool call that was not executed."""
    safe_name = sanitize_untrusted_label(tool_name, max_chars=64, fallback="unknown_tool")
    safe_reason = sanitize_tool_error_text(reason, max_chars=300)
    if redactor is not None:
        safe_reason = redactor.redact_text(safe_reason)
    return ToolMessage(
        content=f"Tool '{safe_name}' was not executed: {safe_reason}",
        tool_call_id=tool_call_id,
        name=safe_name,
        status="error",
    )


def _project_messages_for_model(
    messages: Sequence[BaseMessage],
    policy: SecurityPolicy,
    settings: Settings,
    redactor: TextRedactor,
) -> list[BaseMessage]:
    """Project state messages for LLM invocation without mutating checkpointed state.

    When `policy.frame_tool_outputs` is enabled, every `ToolMessage` (including
    historical turns loaded from memory) is wrapped in a fresh nonce-delimited
    `<untrusted_tool_data>` envelope with embedded delimiter tags escaped.
    """
    if not policy.frame_tool_outputs and not policy.redact_output_secrets:
        return list(messages)

    nonce = generate_nonce() if policy.frame_tool_outputs else ""
    projected: list[BaseMessage] = []
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            projected.append(msg)
            continue

        content: Any = msg.content
        if policy.redact_output_secrets and isinstance(content, str):
            content = redactor.redact_text(content)

        if policy.frame_tool_outputs:
            framed = frame_untrusted_content(
                content,
                tool_name=msg.name or "unknown_tool",
                tool_call_id=msg.tool_call_id or "unknown_call",
                nonce=nonce,
                max_chars=settings.agent_max_tool_result_chars + 256,
            )
            projected.append(msg.model_copy(update={"content": framed}))
        elif content is not msg.content:
            projected.append(msg.model_copy(update={"content": content}))
        else:
            projected.append(msg)
    return projected


def _find_unresolved_tool_calls(messages: Sequence[BaseMessage]) -> list[dict[str, Any]]:
    """Return tool calls from the latest AIMessage that lack matching ToolMessages."""
    if not messages:
        return []

    last_ai_idx: int | None = None
    for idx in range(len(messages) - 1, -1, -1):
        msg = messages[idx]
        if isinstance(msg, AIMessage):
            last_ai_idx = idx
            break
        if isinstance(msg, ToolMessage):
            continue
        # Stop if a newer user/system message already superseded prior assistant turns.
        return []

    if last_ai_idx is None:
        return []

    last_ai = messages[last_ai_idx]
    assert isinstance(last_ai, AIMessage)
    tool_calls, _ = get_pending_tool_calls(last_ai)
    if not tool_calls:
        return []

    resolved_ids = {
        msg.tool_call_id
        for msg in messages[last_ai_idx + 1 :]
        if isinstance(msg, ToolMessage) and getattr(msg, "tool_call_id", None)
    }
    return [tc for tc in tool_calls if tc.get("id") and tc["id"] not in resolved_ids]


def create_agent_node(
    llm: BaseChatModel,
    tools: Sequence[BaseTool],
    settings: Settings,
    *,
    system_prompt: str = SYSTEM_PROMPT,
    security_policy: SecurityPolicy | None = None,
) -> NodeFn:
    """Construct the async LLM invocation node with tools bound once at build time."""
    tool_list = list(tools)
    bound_llm = llm.bind_tools(tool_list) if tool_list else llm
    policy = security_policy or _default_policy(settings)
    redactor = policy.build_redactor()

    async def agent_node(state: AgentState) -> dict[str, Any]:
        current_llm_calls = state.get("llm_calls", 0)
        if current_llm_calls >= settings.agent_max_llm_calls:
            reason = f"max_llm_calls_reached ({settings.agent_max_llm_calls})"
            logger.warning(
                "LLM call budget reached before invocation",
                extra={"node": "agent", "llm_calls": current_llm_calls, "status": "limit_reached"},
            )
            return {
                "status": "limit_reached",
                "termination_reason": reason,
            }

        effective_system_prompt = system_prompt
        canary = state.get("security_canary")
        if policy.canary_enabled and canary:
            effective_system_prompt = system_prompt + build_canary_instruction(canary)

        projected_messages = _project_messages_for_model(
            state["messages"],
            policy,
            settings,
            redactor,
        )
        model_messages: list[BaseMessage] = [
            SystemMessage(content=effective_system_prompt),
            *projected_messages,
        ]

        started = time.perf_counter()
        next_llm_calls = current_llm_calls + 1
        try:
            response = await bound_llm.ainvoke(model_messages)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            classified = classify_llm_error(exc)
            logger.error(
                "LLM invocation failed",
                extra={
                    "node": "agent",
                    "duration_ms": duration_ms,
                    "llm_calls": next_llm_calls,
                    "status": "failed",
                    "error_category": classified.category,
                },
            )
            return {
                "llm_calls": next_llm_calls,
                "status": "failed",
                "termination_reason": classified.category,
                "error": classified.user_message,
            }

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        if not isinstance(response, AIMessage):
            logger.error(
                "LLM returned unexpected message type",
                extra={
                    "node": "agent",
                    "duration_ms": duration_ms,
                    "llm_calls": next_llm_calls,
                    "status": "failed",
                    "error_category": "invalid_model_response",
                },
            )
            return {
                "llm_calls": next_llm_calls,
                "status": "failed",
                "termination_reason": "invalid_model_response",
                "error": "The language model returned an unexpected response format.",
            }

        tool_calls, invalid_calls = get_pending_tool_calls(response)
        logger.info(
            "Agent node completed",
            extra={
                "node": "agent",
                "duration_ms": duration_ms,
                "llm_calls": next_llm_calls,
                "tool_calls": len(tool_calls) + len(invalid_calls),
                "status": "running",
            },
        )
        return {
            "messages": [response],
            "llm_calls": next_llm_calls,
            "status": "running",
            "termination_reason": None,
            "error": None,
        }

    return agent_node


def create_tools_node(
    tools: Sequence[BaseTool],
    settings: Settings,
    *,
    allowed_tool_names: frozenset[str] | None = None,
    security_policy: SecurityPolicy | None = None,
) -> NodeFn:
    """Construct the tool execution node wrapping LangGraph's ToolNode with safeguards.

    Enforces tool permissions, unknown tool rejection, malformed argument handling,
    argument size limits, outbound secret checks, repeated-call oscillation limits,
    optional HITL approval hooks, per-call and per-round budgets, secret redaction,
    and tool-result truncation while preserving every `tool_call_id`.
    """
    tool_list = list(tools)
    tool_map = {tool.name: tool for tool in tool_list}
    policy = security_policy or _default_policy(settings)
    redactor = policy.build_redactor()
    configured_allowed = (
        allowed_tool_names if allowed_tool_names is not None else policy.allowed_tools
    )
    if allowed_tool_names is not None and policy.allowed_tools is not None:
        configured_allowed = allowed_tool_names & policy.allowed_tools
    permitted = (
        frozenset(tool_map.keys())
        if configured_allowed is None
        else frozenset(tool_map.keys()) & configured_allowed
    )

    def _error_formatter(exc: Exception) -> str:
        return _format_tool_error(exc, redactor if policy.redact_output_secrets else None)

    inner_tool_node = ToolNode(tool_list, handle_tool_errors=_error_formatter)

    async def tools_node(
        state: AgentState,
        config: RunnableConfig | None = None,
    ) -> dict[str, Any]:
        messages = state.get("messages") or []
        if not messages or not isinstance(messages[-1], AIMessage):
            return {
                "status": "failed",
                "termination_reason": "missing_tool_call_message",
                "error": "Tool execution node received no assistant tool-call message.",
            }

        last_ai = messages[-1]
        requested_calls, invalid_calls = get_pending_tool_calls(last_ai)
        current_calls = state.get("tool_calls", 0)
        current_rounds = state.get("tool_rounds", 0)
        call_counts: dict[str, int] = dict(state.get("tool_call_counts") or {})
        active_redactor = redactor if policy.redact_output_secrets else None

        # Round-level safeguard before executing any tool in this batch.
        if current_rounds >= settings.agent_max_tool_rounds:
            reason = f"max_tool_rounds_reached ({settings.agent_max_tool_rounds})"
            denials = [
                _build_denial_message(
                    tc.get("id") or f"denied-{i}",
                    tc.get("name", ""),
                    reason,
                    active_redactor,
                )
                for i, tc in enumerate(requested_calls)
            ]
            for i, bad in enumerate(invalid_calls):
                denials.append(
                    _build_denial_message(
                        bad.get("id") or f"invalid-{i}",
                        bad.get("name") or "unknown_tool",
                        reason,
                        active_redactor,
                    )
                )
            logger.warning(
                "Tool round limit reached",
                extra={"node": "tools", "tool_rounds": current_rounds, "status": "limit_reached"},
            )
            return {
                "messages": denials,
                "status": "limit_reached",
                "termination_reason": reason,
            }

        result_messages: list[ToolMessage] = []
        allowed_calls: list[dict[str, Any]] = []
        limit_reason: str | None = None

        # Handle malformed tool calls reported by the model adapter.
        for i, bad in enumerate(invalid_calls):
            bad_id = bad.get("id") or f"invalid-{current_rounds}-{i}"
            bad_name = bad.get("name") or "unknown_tool"
            bad_error = bad.get("error") or "malformed tool call arguments"
            msg = _build_denial_message(
                bad_id,
                bad_name,
                f"invalid arguments ({bad_error})",
                active_redactor,
            )
            result_messages.append(msg)
            _emit_custom_event(
                {
                    "event_type": "tool_failed",
                    "node": "tools",
                    "tool": msg.name,
                    "tool_call_id": bad_id,
                    "error": "invalid_arguments",
                }
            )

        # Validate permissions, existence, argument shape, security policy, and per-call budget.
        for i, tc in enumerate(requested_calls):
            tc_id = tc.get("id") or f"call-{current_rounds}-{i}"
            tc_name = tc.get("name")
            tc_args = tc.get("args")

            if not isinstance(tc_name, str) or tc_name not in tool_map:
                msg = _build_denial_message(
                    tc_id,
                    str(tc_name or "unknown_tool"),
                    f"unknown tool '{tc_name}' (available: {', '.join(sorted(permitted)) or 'none'})",
                    active_redactor,
                )
                result_messages.append(msg)
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": msg.name,
                        "tool_call_id": tc_id,
                        "error": "unknown_tool",
                    }
                )
                continue

            if tc_name not in permitted:
                msg = _build_denial_message(
                    tc_id, tc_name, "tool is not permitted", active_redactor
                )
                result_messages.append(msg)
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "error": "permission_denied",
                    }
                )
                continue

            if not isinstance(tc_args, dict):
                msg = _build_denial_message(
                    tc_id,
                    tc_name,
                    "tool arguments must be a structured JSON object",
                    active_redactor,
                )
                result_messages.append(msg)
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "error": "invalid_arguments",
                    }
                )
                continue

            arg_error = validate_tool_arg_strings(
                tc_args,
                max_string_chars=policy.max_tool_arg_string_chars,
            )
            if arg_error is not None:
                msg = _build_denial_message(tc_id, tc_name, arg_error, active_redactor)
                result_messages.append(msg)
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "error": "invalid_arguments",
                    }
                )
                continue

            if redactor.contains_secret_in_value(tc_args):
                logger.warning(
                    "Blocked tool call containing secret-like argument",
                    extra={
                        "node": "tools",
                        "tool": tc_name,
                        "error_category": "secret_exfiltration_blocked",
                    },
                )
                msg = _build_denial_message(
                    tc_id,
                    tc_name,
                    "tool arguments appear to contain sensitive credentials",
                    active_redactor,
                )
                result_messages.append(msg)
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "error": "secret_exfiltration_blocked",
                    }
                )
                continue

            if policy.approval_hook is not None:
                approved, denial_reason = policy.approval_hook(tc_name, tc_args)
                if not approved:
                    msg = _build_denial_message(
                        tc_id,
                        tc_name,
                        denial_reason or "tool call denied by approval policy",
                        active_redactor,
                    )
                    result_messages.append(msg)
                    _emit_custom_event(
                        {
                            "event_type": "tool_failed",
                            "node": "tools",
                            "tool": tc_name,
                            "tool_call_id": tc_id,
                            "error": "approval_denied",
                        }
                    )
                    continue

            signature = canonical_tool_call_signature(tc_name, tc_args)
            seen_count = call_counts.get(signature, 0)
            if seen_count >= policy.max_identical_tool_calls:
                limit_reason = (
                    f"max_identical_tool_calls_reached ({policy.max_identical_tool_calls})"
                )
                logger.warning(
                    "Blocked repeated identical tool call",
                    extra={
                        "node": "tools",
                        "tool": tc_name,
                        "status": "limit_reached",
                        "error_category": "repeated_tool_call_blocked",
                    },
                )
                result_messages.append(
                    _build_denial_message(tc_id, tc_name, limit_reason, active_redactor)
                )
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "error": "repeated_tool_call_blocked",
                    }
                )
                continue

            if current_calls + len(allowed_calls) >= settings.agent_max_tool_calls:
                limit_reason = f"max_tool_calls_reached ({settings.agent_max_tool_calls})"
                result_messages.append(
                    _build_denial_message(tc_id, tc_name, limit_reason, active_redactor)
                )
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": tc_name,
                        "tool_call_id": tc_id,
                        "error": "max_tool_calls_reached",
                    }
                )
                continue

            call_counts[signature] = seen_count + 1
            allowed_calls.append({"id": tc_id, "name": tc_name, "args": tc_args})

        executed_count = 0
        next_rounds = current_rounds
        if allowed_calls:
            started = time.perf_counter()
            for tc in allowed_calls:
                _emit_custom_event(
                    {
                        "event_type": "tool_started",
                        "node": "tools",
                        "tool": tc["name"],
                        "tool_call_id": tc["id"],
                    }
                )

            try:
                raw_output = await inner_tool_node.ainvoke(
                    {"messages": [AIMessage(content="", tool_calls=allowed_calls)]},
                    config=_ensure_tool_node_config(config),
                )
                produced_messages = list(raw_output.get("messages") or [])
            except Exception as exc:
                logger.error(
                    "ToolNode batch execution failed unexpectedly",
                    extra={"node": "tools", "error_category": "tool_execution_error"},
                )
                produced_messages = [
                    _build_denial_message(
                        tc["id"],
                        tc["name"],
                        f"unexpected execution failure ({type(exc).__name__})",
                        active_redactor,
                    )
                    for tc in allowed_calls
                ]

            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            executed_count = len(allowed_calls)
            next_rounds = current_rounds + 1

            for msg in produced_messages:
                if not isinstance(msg, ToolMessage):
                    continue
                bounded_content, was_truncated = truncate_tool_content(
                    msg.content, settings.agent_max_tool_result_chars
                )
                updated_content = bounded_content
                if policy.redact_output_secrets and isinstance(updated_content, str):
                    updated_content = redactor.redact_text(updated_content)
                if was_truncated or updated_content is not msg.content:
                    msg = msg.model_copy(update={"content": updated_content})
                result_messages.append(msg)

                is_error = getattr(msg, "status", None) == "error" or (
                    isinstance(msg.content, str) and msg.content.startswith("Tool execution failed")
                )
                _emit_custom_event(
                    {
                        "event_type": "tool_failed" if is_error else "tool_completed",
                        "node": "tools",
                        "tool": msg.name or "unknown_tool",
                        "tool_call_id": msg.tool_call_id,
                        "duration_ms": duration_ms,
                        "truncated": was_truncated,
                        "status": "error" if is_error else "success",
                    }
                )
                logger.info(
                    "Tool finished",
                    extra={
                        "node": "tools",
                        "tool": msg.name or "unknown_tool",
                        "duration_ms": duration_ms,
                        "status": "error" if is_error else "success",
                    },
                )

        # Ensure every requested valid tool_call_id has a corresponding ToolMessage.
        seen_ids = {m.tool_call_id for m in result_messages if getattr(m, "tool_call_id", None)}
        for i, tc in enumerate(requested_calls):
            tc_id = tc.get("id") or f"call-{current_rounds}-{i}"
            if tc_id not in seen_ids:
                result_messages.append(
                    _build_denial_message(
                        tc_id,
                        str(tc.get("name") or "unknown_tool"),
                        "no result returned by tool runner",
                        active_redactor,
                    )
                )

        next_calls = current_calls + executed_count
        status: ExecutionStatus = "limit_reached" if limit_reason else "running"
        return {
            "messages": result_messages,
            "tool_calls": next_calls,
            "tool_rounds": next_rounds,
            "tool_call_counts": call_counts,
            "status": status,
            "termination_reason": limit_reason,
        }

    return tools_node


def create_finalize_node(settings: Settings) -> NodeFn:
    """Construct the finalization node ensuring valid terminal state and message history."""

    async def finalize_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages") or []
        status: ExecutionStatus = state.get("status", "running")
        termination_reason = state.get("termination_reason")
        error = state.get("error")

        unresolved = _find_unresolved_tool_calls(messages)

        # Detect limit reached when edge routed directly from agent -> finalize.
        if status == "running" and unresolved:
            budget_reason = check_budget_limit(state, settings)
            if budget_reason is not None:
                status = "limit_reached"
                termination_reason = budget_reason

        additions: list[BaseMessage] = []
        if unresolved:
            reason = termination_reason or "execution terminated before tool execution"
            for tc in unresolved:
                additions.append(
                    _build_denial_message(
                        tc["id"],
                        str(tc.get("name") or "unknown_tool"),
                        reason,
                    )
                )

        if status == "failed":
            final_reason = termination_reason or "execution_failed"
            fallback = (
                error
                or "I could not complete your request due to an execution error. Please try again."
            )
            additions.append(AIMessage(content=fallback))
            logger.warning(
                "Execution finalized with failure",
                extra={
                    "node": "finalize",
                    "status": "failed",
                    "error_category": final_reason,
                    "llm_calls": state.get("llm_calls", 0),
                    "tool_calls": state.get("tool_calls", 0),
                    "tool_rounds": state.get("tool_rounds", 0),
                },
            )
            return {
                "messages": additions,
                "status": "failed",
                "termination_reason": final_reason,
                "error": fallback,
            }

        if status == "limit_reached":
            final_reason = termination_reason or "execution_limit_reached"
            has_tool_results = any(isinstance(m, ToolMessage) for m in messages[-6:])
            suffix = (
                " Partial tool results were gathered above, but another step was required."
                if has_tool_results
                else ""
            )
            fallback = (
                f"I stopped before completing this request because an execution limit was "
                f"reached ({final_reason}).{suffix} Try narrowing your request or adjusting "
                f"the configured execution limits."
            )
            additions.append(AIMessage(content=fallback))
            logger.warning(
                "Execution finalized due to limit",
                extra={
                    "node": "finalize",
                    "status": "limit_reached",
                    "llm_calls": state.get("llm_calls", 0),
                    "tool_calls": state.get("tool_calls", 0),
                    "tool_rounds": state.get("tool_rounds", 0),
                },
            )
            return {
                "messages": additions,
                "status": "limit_reached",
                "termination_reason": final_reason,
            }

        final_reason = termination_reason or "final_answer"
        last_message = messages[-1] if messages else None
        if not isinstance(last_message, AIMessage) or unresolved:
            additions.append(
                AIMessage(content="I completed processing but could not produce a final response.")
            )

        logger.info(
            "Execution finalized successfully",
            extra={
                "node": "finalize",
                "status": "completed",
                "llm_calls": state.get("llm_calls", 0),
                "tool_calls": state.get("tool_calls", 0),
                "tool_rounds": state.get("tool_rounds", 0),
            },
        )
        return {
            "messages": additions,
            "status": "completed",
            "termination_reason": final_reason,
            "error": None,
        }

    return finalize_node
