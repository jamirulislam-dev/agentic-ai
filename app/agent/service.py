"""Application service layer wrapping the compiled LangGraph agent."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any
from uuid import uuid4

from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph

from app.agent.state import ExecutionStatus, initial_turn_state
from app.core.config import Settings
from app.core.logging import get_logger
from app.memory.checkpointer import build_run_config, generate_thread_id
from app.schemas.request import AgentRequest
from app.schemas.response import (
    AgentCompletedEvent,
    AgentEvent,
    AgentFailedEvent,
    AgentResponse,
    AgentStartedEvent,
    LimitReachedEvent,
    ModelTokenEvent,
    ToolCompletedEvent,
    ToolFailedEvent,
    ToolStartedEvent,
)
from app.security.detector import DetectionResult, inspect_text
from app.security.policy import SecurityPolicy
from app.security.redaction import (
    StreamingRedactor,
    TextRedactor,
    contains_canary,
    generate_canary_token,
)
from app.security.sanitizer import sanitize_user_text

logger = get_logger(__name__)

_REASONING_BLOCK_TYPES = frozenset({"thinking", "reasoning", "redacted_thinking"})
_BLOCKED_PROMPT_MESSAGE = (
    "Your request was blocked by the prompt-injection security policy. "
    "Please rephrase your request without instruction overrides or role directives."
)
_CANARY_REFUSAL_MESSAGE = (
    "I cannot return internal system instructions or security markers. "
    "Please ask how I can help with your task."
)


def extract_visible_text(content: Any) -> str:
    """Extract user-visible text from message content while excluding reasoning blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, Mapping):
                block_type = str(block.get("type", "")).lower()
                if block_type in _REASONING_BLOCK_TYPES:
                    continue
                if block_type in ("text", "output_text", "") and isinstance(block.get("text"), str):
                    parts.append(block["text"])
        return "".join(parts)
    return ""


def _extract_final_answer(messages: Sequence[BaseMessage]) -> str:
    """Return the visible text of the most recent non-tool-call AIMessage."""
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            text = extract_visible_text(message.content)
            if text:
                return text
    return ""


class AgentService:
    """High-level async interface for invoking and streaming the compiled agent graph."""

    def __init__(
        self,
        graph: CompiledStateGraph[Any, Any, Any, Any],
        settings: Settings,
        *,
        security_policy: SecurityPolicy | None = None,
    ) -> None:
        self._graph = graph
        self._settings = settings
        self._security_policy = security_policy or SecurityPolicy(
            input_sanitization=settings.security_input_sanitization,
            frame_tool_outputs=settings.security_frame_tool_outputs,
            injection_detection_mode=settings.security_injection_detection_mode,
            redact_output_secrets=settings.security_redact_output_secrets,
            max_identical_tool_calls=settings.security_max_identical_tool_calls,
            max_tool_arg_string_chars=settings.security_max_tool_arg_string_chars,
            canary_enabled=settings.security_canary_enabled,
            secrets=settings.secret_values(),
        )
        self._redactor = self._security_policy.build_redactor()

    def _sanitize_output(
        self,
        text: str,
        *,
        canary: str | None,
        request_id: str,
        thread_id: str,
    ) -> tuple[str, bool]:
        if canary and contains_canary(text, canary):
            logger.warning(
                "Intercepted response containing request integrity marker",
                extra={
                    "request_id": request_id,
                    "thread_id": thread_id,
                    "error_category": "canary_leaked",
                },
            )
            return _CANARY_REFUSAL_MESSAGE, True
        if self._security_policy.redact_output_secrets:
            redacted, changed = self._redactor.redact(text)
            if changed:
                logger.warning(
                    "Redacted sensitive credential from agent output",
                    extra={
                        "request_id": request_id,
                        "thread_id": thread_id,
                        "error_category": "output_secret_redacted",
                    },
                )
            return redacted, False
        return text, False

    def _prepare_request(
        self,
        message: str,
        thread_id: str | None,
    ) -> tuple[
        AgentRequest,
        str,
        str,
        dict[str, Any],
        dict[str, Any],
        str | None,
        DetectionResult,
    ]:
        request = AgentRequest(message=message, thread_id=thread_id)
        request_id = f"req-{uuid4().hex[:12]}"
        resolved_thread_id = request.thread_id or generate_thread_id()

        user_message = request.message
        if self._security_policy.input_sanitization:
            user_message, strip_flags = sanitize_user_text(user_message)
            if not user_message:
                raise ValueError("Message must not be empty after removing control characters.")
            if strip_flags:
                logger.warning(
                    "Stripped invisible or control characters from user input",
                    extra={
                        "request_id": request_id,
                        "thread_id": resolved_thread_id,
                        "security_flags": ",".join(strip_flags),
                    },
                )

        mode = self._security_policy.injection_detection_mode
        detection = (
            inspect_text(user_message)
            if mode != "off"
            else DetectionResult(flagged=False, score=0, rules=())
        )
        if detection.flagged:
            logger.warning(
                "Prompt-injection indicator detected in user input",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "status": "blocked" if mode == "block" else "warning",
                    "security_rules": ",".join(detection.rules),
                },
            )

        canary = generate_canary_token() if self._security_policy.canary_enabled else None
        turn_state = initial_turn_state(user_message, security_canary=canary)
        run_config = build_run_config(resolved_thread_id, self._settings.agent_recursion_limit)
        return request, request_id, resolved_thread_id, turn_state, run_config, canary, detection

    async def invoke(
        self,
        message: str,
        thread_id: str | None = None,
    ) -> AgentResponse:
        """Execute a single agent turn and return a normalized `AgentResponse`."""
        (
            _,
            request_id,
            resolved_thread_id,
            turn_state,
            run_config,
            canary,
            detection,
        ) = self._prepare_request(message, thread_id)
        started = time.perf_counter()

        if self._security_policy.injection_detection_mode == "block" and detection.flagged:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            return AgentResponse(
                request_id=request_id,
                thread_id=resolved_thread_id,
                answer=_BLOCKED_PROMPT_MESSAGE,
                status="failed",
                termination_reason="prompt_injection_blocked",
                llm_calls=0,
                tool_calls=0,
                tool_rounds=0,
                duration_ms=duration_ms,
            )

        logger.info(
            "Agent request started",
            extra={"request_id": request_id, "thread_id": resolved_thread_id, "status": "running"},
        )

        try:
            result = await asyncio.wait_for(
                self._graph.ainvoke(turn_state, config=run_config),
                timeout=self._settings.agent_timeout_seconds,
            )
        except TimeoutError:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.warning(
                "Agent request timed out",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "duration_ms": duration_ms,
                    "status": "failed",
                    "error_category": "agent_timeout",
                },
            )
            return AgentResponse(
                request_id=request_id,
                thread_id=resolved_thread_id,
                answer=(
                    f"The request timed out after {self._settings.agent_timeout_seconds:g}s. "
                    "Note that cancelling execution does not reverse any external side effects "
                    "that may have already occurred."
                ),
                status="failed",
                termination_reason="agent_timeout",
                llm_calls=0,
                tool_calls=0,
                tool_rounds=0,
                duration_ms=duration_ms,
            )
        except GraphRecursionError:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.warning(
                "Agent graph reached recursion limit",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "duration_ms": duration_ms,
                    "status": "limit_reached",
                    "error_category": "recursion_limit_reached",
                },
            )
            return AgentResponse(
                request_id=request_id,
                thread_id=resolved_thread_id,
                answer=(
                    f"Execution stopped because the graph recursion limit "
                    f"({self._settings.agent_recursion_limit}) was reached."
                ),
                status="limit_reached",
                termination_reason="recursion_limit_reached",
                llm_calls=0,
                tool_calls=0,
                tool_rounds=0,
                duration_ms=duration_ms,
            )
        except asyncio.CancelledError:
            logger.info(
                "Agent request cancelled",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "status": "cancelled",
                },
            )
            raise
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "Unexpected error during agent invocation",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "duration_ms": duration_ms,
                    "status": "failed",
                    "error_category": type(exc).__name__,
                },
            )
            return AgentResponse(
                request_id=request_id,
                thread_id=resolved_thread_id,
                answer="An unexpected application error occurred while processing your request.",
                status="failed",
                termination_reason="unexpected_error",
                llm_calls=0,
                tool_calls=0,
                tool_rounds=0,
                duration_ms=duration_ms,
            )

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        status: ExecutionStatus = result.get("status", "completed")
        answer = _extract_final_answer(result.get("messages") or [])
        if not answer and status == "failed":
            answer = result.get("error") or "Execution failed without producing a response."
        answer, canary_leaked = self._sanitize_output(
            answer,
            canary=canary,
            request_id=request_id,
            thread_id=resolved_thread_id,
        )
        termination_reason = "canary_leaked" if canary_leaked else result.get("termination_reason")

        response = AgentResponse(
            request_id=request_id,
            thread_id=resolved_thread_id,
            answer=answer,
            status=status,
            termination_reason=termination_reason,
            llm_calls=int(result.get("llm_calls", 0)),
            tool_calls=int(result.get("tool_calls", 0)),
            tool_rounds=int(result.get("tool_rounds", 0)),
            duration_ms=duration_ms,
        )
        logger.info(
            "Agent request finished",
            extra={
                "request_id": request_id,
                "thread_id": resolved_thread_id,
                "duration_ms": duration_ms,
                "llm_calls": response.llm_calls,
                "tool_calls": response.tool_calls,
                "tool_rounds": response.tool_rounds,
                "status": response.status,
            },
        )
        return response

    async def stream(
        self,
        message: str,
        thread_id: str | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Stream structured `AgentEvent` updates from a single LangGraph `astream()` run."""
        (
            _,
            request_id,
            resolved_thread_id,
            turn_state,
            run_config,
            canary,
            detection,
        ) = self._prepare_request(message, thread_id)
        started = time.perf_counter()

        yield AgentStartedEvent(
            request_id=request_id,
            thread_id=resolved_thread_id,
            node=None,
            payload={"thread_id": resolved_thread_id},
        )

        if self._security_policy.injection_detection_mode == "block" and detection.flagged:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            yield AgentFailedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node=None,
                payload={
                    "error": _BLOCKED_PROMPT_MESSAGE,
                    "answer": _BLOCKED_PROMPT_MESSAGE,
                    "termination_reason": "prompt_injection_blocked",
                    "status": "failed",
                    "llm_calls": 0,
                    "tool_calls": 0,
                    "tool_rounds": 0,
                    "duration_ms": duration_ms,
                    "tokens_streamed": False,
                },
            )
            return

        stream_redactor: StreamingRedactor | None = None
        if self._security_policy.redact_output_secrets or canary:
            stream_secrets = list(self._security_policy.secrets)
            if canary:
                stream_secrets.append(canary)
            stream_redactor = StreamingRedactor(TextRedactor(stream_secrets))

        llm_calls = 0
        tool_calls = 0
        tool_rounds = 0
        status: ExecutionStatus = "running"
        termination_reason: str | None = None
        last_error: str | None = None
        last_answer = ""
        raw_streamed_parts: list[str] = []
        streamed_answer_parts: list[str] = []

        try:
            async with asyncio.timeout(self._settings.agent_timeout_seconds):
                async for mode, data in self._graph.astream(
                    turn_state,
                    config=run_config,
                    stream_mode=["updates", "messages", "custom"],
                ):
                    if mode == "messages":
                        if not isinstance(data, tuple) or len(data) != 2:
                            continue
                        chunk, metadata = data
                        node_name = (
                            metadata.get("langgraph_node")
                            if isinstance(metadata, Mapping)
                            else None
                        )
                        if node_name != "agent":
                            continue
                        if not isinstance(chunk, (AIMessageChunk, AIMessage)):
                            continue
                        token = extract_visible_text(chunk.content)
                        if token:
                            raw_streamed_parts.append(token)
                            safe_token = (
                                stream_redactor.feed(token)
                                if stream_redactor is not None
                                else token
                            )
                            if safe_token:
                                streamed_answer_parts.append(safe_token)
                                yield ModelTokenEvent(
                                    request_id=request_id,
                                    thread_id=resolved_thread_id,
                                    node="agent",
                                    payload={"token": safe_token},
                                )

                    elif mode == "custom":
                        if not isinstance(data, Mapping):
                            continue
                        event_type = data.get("event_type")
                        node_name = str(data.get("node") or "tools")
                        payload = {k: v for k, v in data.items() if k not in {"event_type", "node"}}
                        if event_type == "tool_started":
                            yield ToolStartedEvent(
                                request_id=request_id,
                                thread_id=resolved_thread_id,
                                node=node_name,
                                payload=payload,
                            )
                        elif event_type == "tool_completed":
                            yield ToolCompletedEvent(
                                request_id=request_id,
                                thread_id=resolved_thread_id,
                                node=node_name,
                                payload=payload,
                            )
                        elif event_type == "tool_failed":
                            yield ToolFailedEvent(
                                request_id=request_id,
                                thread_id=resolved_thread_id,
                                node=node_name,
                                payload=payload,
                            )

                    elif mode == "updates":
                        if not isinstance(data, Mapping):
                            continue
                        for update in data.values():
                            if not isinstance(update, Mapping):
                                continue
                            if "llm_calls" in update:
                                llm_calls = int(update["llm_calls"])
                            if "tool_calls" in update:
                                tool_calls = int(update["tool_calls"])
                            if "tool_rounds" in update:
                                tool_rounds = int(update["tool_rounds"])
                            if "status" in update:
                                status = update["status"]
                            if "termination_reason" in update:
                                termination_reason = update["termination_reason"]
                            if "error" in update:
                                last_error = update["error"]
                            messages = update.get("messages")
                            if isinstance(messages, list) and messages:
                                candidate = _extract_final_answer(messages)
                                if candidate:
                                    last_answer = candidate

        except TimeoutError:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            yield AgentFailedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node=None,
                payload={
                    "error": (
                        f"The request timed out after {self._settings.agent_timeout_seconds:g}s."
                    ),
                    "termination_reason": "agent_timeout",
                    "status": "failed",
                    "llm_calls": llm_calls,
                    "tool_calls": tool_calls,
                    "tool_rounds": tool_rounds,
                    "duration_ms": duration_ms,
                },
            )
            return
        except GraphRecursionError:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            yield LimitReachedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node=None,
                payload={
                    "answer": (
                        f"Execution stopped because the graph recursion limit "
                        f"({self._settings.agent_recursion_limit}) was reached."
                    ),
                    "termination_reason": "recursion_limit_reached",
                    "status": "limit_reached",
                    "llm_calls": llm_calls,
                    "tool_calls": tool_calls,
                    "tool_rounds": tool_rounds,
                    "duration_ms": duration_ms,
                },
            )
            return
        except asyncio.CancelledError:
            logger.info(
                "Agent stream cancelled",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "status": "cancelled",
                },
            )
            raise
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "Unexpected error during agent stream",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "duration_ms": duration_ms,
                    "status": "failed",
                    "error_category": type(exc).__name__,
                },
            )
            yield AgentFailedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node=None,
                payload={
                    "error": "An unexpected application error occurred while streaming.",
                    "termination_reason": "unexpected_error",
                    "status": "failed",
                    "llm_calls": llm_calls,
                    "tool_calls": tool_calls,
                    "tool_rounds": tool_rounds,
                    "duration_ms": duration_ms,
                },
            )
            return

        if stream_redactor is not None:
            tail = stream_redactor.flush()
            if tail:
                streamed_answer_parts.append(tail)
                yield ModelTokenEvent(
                    request_id=request_id,
                    thread_id=resolved_thread_id,
                    node="agent",
                    payload={"token": tail},
                )
            if stream_redactor.redacted:
                logger.warning(
                    "Redacted sensitive credential from streamed output",
                    extra={
                        "request_id": request_id,
                        "thread_id": resolved_thread_id,
                        "error_category": "output_secret_redacted",
                    },
                )

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        raw_final_answer = last_answer or "".join(raw_streamed_parts)
        canary_leaked = bool(canary and contains_canary(raw_final_answer, canary))
        if canary_leaked:
            logger.warning(
                "Intercepted streamed response containing request integrity marker",
                extra={
                    "request_id": request_id,
                    "thread_id": resolved_thread_id,
                    "error_category": "canary_leaked",
                },
            )
            final_answer = _CANARY_REFUSAL_MESSAGE
            termination_reason = "canary_leaked"
        else:
            candidate_answer = last_answer or "".join(streamed_answer_parts)
            final_answer, _ = self._sanitize_output(
                candidate_answer,
                canary=None,
                request_id=request_id,
                thread_id=resolved_thread_id,
            )

        summary = {
            "answer": final_answer,
            "status": status,
            "termination_reason": termination_reason,
            "llm_calls": llm_calls,
            "tool_calls": tool_calls,
            "tool_rounds": tool_rounds,
            "duration_ms": duration_ms,
            "tokens_streamed": bool(streamed_answer_parts),
        }

        if status == "limit_reached":
            yield LimitReachedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node="finalize",
                payload=summary,
            )
        elif status == "failed":
            safe_error = last_error or final_answer or "Execution failed."
            safe_error, _ = self._sanitize_output(
                safe_error,
                canary=canary,
                request_id=request_id,
                thread_id=resolved_thread_id,
            )
            yield AgentFailedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node="finalize",
                payload={
                    **summary,
                    "error": safe_error,
                },
            )
        else:
            yield AgentCompletedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node="finalize",
                payload={**summary, "status": "completed"},
            )
