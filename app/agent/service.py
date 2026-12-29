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

logger = get_logger(__name__)

_REASONING_BLOCK_TYPES = frozenset({"thinking", "reasoning", "redacted_thinking"})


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
    ) -> None:
        self._graph = graph
        self._settings = settings

    def _prepare_request(
        self,
        message: str,
        thread_id: str | None,
    ) -> tuple[AgentRequest, str, str, dict[str, Any], dict[str, Any]]:
        request = AgentRequest(message=message, thread_id=thread_id)
        request_id = f"req-{uuid4().hex[:12]}"
        resolved_thread_id = request.thread_id or generate_thread_id()
        turn_state = initial_turn_state(request.message)
        run_config = build_run_config(resolved_thread_id, self._settings.agent_recursion_limit)
        return request, request_id, resolved_thread_id, turn_state, run_config

    async def invoke(
        self,
        message: str,
        thread_id: str | None = None,
    ) -> AgentResponse:
        """Execute a single agent turn and return a normalized `AgentResponse`."""
        _, request_id, resolved_thread_id, turn_state, run_config = self._prepare_request(
            message, thread_id
        )
        started = time.perf_counter()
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

        response = AgentResponse(
            request_id=request_id,
            thread_id=resolved_thread_id,
            answer=answer,
            status=status,
            termination_reason=result.get("termination_reason"),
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
        _, request_id, resolved_thread_id, turn_state, run_config = self._prepare_request(
            message, thread_id
        )
        started = time.perf_counter()

        yield AgentStartedEvent(
            request_id=request_id,
            thread_id=resolved_thread_id,
            node=None,
            payload={"thread_id": resolved_thread_id},
        )

        llm_calls = 0
        tool_calls = 0
        tool_rounds = 0
        status: ExecutionStatus = "running"
        termination_reason: str | None = None
        last_error: str | None = None
        last_answer = ""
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
                            streamed_answer_parts.append(token)
                            yield ModelTokenEvent(
                                request_id=request_id,
                                thread_id=resolved_thread_id,
                                node="agent",
                                payload={"token": token},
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

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        final_answer = last_answer or "".join(streamed_answer_parts)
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
            yield AgentFailedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node="finalize",
                payload={
                    **summary,
                    "error": last_error or final_answer or "Execution failed.",
                },
            )
        else:
            yield AgentCompletedEvent(
                request_id=request_id,
                thread_id=resolved_thread_id,
                node="finalize",
                payload={**summary, "status": "completed"},
            )
