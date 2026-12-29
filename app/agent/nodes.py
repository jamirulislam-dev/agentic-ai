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

logger = get_logger(__name__)

_TRUNCATION_SUFFIX = "\n...[truncated: exceeded AGENT_MAX_TOOL_RESULT_CHARS]"

NodeFn = Callable[..., Awaitable[dict[str, Any]]]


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


def _format_tool_error(exc: Exception) -> str:
    """Format tool execution exceptions into safe, concise messages for the model."""
    return f"Tool execution failed ({type(exc).__name__}): {exc}"


def _build_denial_message(
    tool_call_id: str,
    tool_name: str,
    reason: str,
) -> ToolMessage:
    """Create a structured error ToolMessage for a tool call that was not executed."""
    return ToolMessage(
        content=f"Tool '{tool_name}' was not executed: {reason}",
        tool_call_id=tool_call_id,
        name=tool_name or "unknown_tool",
        status="error",
    )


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
) -> NodeFn:
    """Construct the async LLM invocation node with tools bound once at build time."""
    tool_list = list(tools)
    bound_llm = llm.bind_tools(tool_list) if tool_list else llm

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

        model_messages: list[BaseMessage] = [
            SystemMessage(content=system_prompt),
            *state["messages"],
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
) -> NodeFn:
    """Construct the tool execution node wrapping LangGraph's ToolNode with safeguards.

    Enforces tool permissions, unknown tool rejection, malformed argument handling,
    per-call and per-round budgets, and tool-result truncation while preserving every
    `tool_call_id`.
    """
    tool_list = list(tools)
    tool_map = {tool.name: tool for tool in tool_list}
    permitted = (
        frozenset(tool_map.keys())
        if allowed_tool_names is None
        else frozenset(tool_map.keys()) & allowed_tool_names
    )
    inner_tool_node = ToolNode(tool_list, handle_tool_errors=_format_tool_error)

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

        # Round-level safeguard before executing any tool in this batch.
        if current_rounds >= settings.agent_max_tool_rounds:
            reason = f"max_tool_rounds_reached ({settings.agent_max_tool_rounds})"
            denials = [
                _build_denial_message(tc.get("id") or f"denied-{i}", tc.get("name", ""), reason)
                for i, tc in enumerate(requested_calls)
            ]
            for i, bad in enumerate(invalid_calls):
                denials.append(
                    _build_denial_message(
                        bad.get("id") or f"invalid-{i}",
                        bad.get("name") or "unknown_tool",
                        reason,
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
            msg = _build_denial_message(bad_id, bad_name, f"invalid arguments ({bad_error})")
            result_messages.append(msg)
            _emit_custom_event(
                {
                    "event_type": "tool_failed",
                    "node": "tools",
                    "tool": bad_name,
                    "tool_call_id": bad_id,
                    "error": "invalid_arguments",
                }
            )

        # Validate permissions, existence, argument shape, and per-call budget.
        for i, tc in enumerate(requested_calls):
            tc_id = tc.get("id") or f"call-{current_rounds}-{i}"
            tc_name = tc.get("name")
            tc_args = tc.get("args")

            if not isinstance(tc_name, str) or tc_name not in tool_map:
                msg = _build_denial_message(
                    tc_id,
                    str(tc_name or "unknown_tool"),
                    f"unknown tool '{tc_name}' (available: {', '.join(sorted(permitted)) or 'none'})",
                )
                result_messages.append(msg)
                _emit_custom_event(
                    {
                        "event_type": "tool_failed",
                        "node": "tools",
                        "tool": str(tc_name or "unknown_tool"),
                        "tool_call_id": tc_id,
                        "error": "unknown_tool",
                    }
                )
                continue

            if tc_name not in permitted:
                msg = _build_denial_message(tc_id, tc_name, "tool is not permitted")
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

            if current_calls + len(allowed_calls) >= settings.agent_max_tool_calls:
                limit_reason = f"max_tool_calls_reached ({settings.agent_max_tool_calls})"
                result_messages.append(_build_denial_message(tc_id, tc_name, limit_reason))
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
                if was_truncated:
                    msg = msg.model_copy(update={"content": bounded_content})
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
                    )
                )

        next_calls = current_calls + executed_count
        status: ExecutionStatus = "limit_reached" if limit_reason else "running"
        return {
            "messages": result_messages,
            "tool_calls": next_calls,
            "tool_rounds": next_rounds,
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
