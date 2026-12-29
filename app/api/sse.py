"""Server-Sent Events (SSE) formatting and disconnect-aware streaming helpers."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable

from app.agent.service import AgentService
from app.core.logging import get_logger
from app.schemas.response import AgentEvent

logger = get_logger(__name__)

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def format_sse_event(event: AgentEvent, *, event_id: int | None = None) -> str:
    """Serialize a typed `AgentEvent` into an SSE wire frame."""
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event.event_type}")
    lines.append(f"data: {event.model_dump_json()}")
    return "\n".join(lines) + "\n\n"


async def stream_agent_sse(
    service: AgentService,
    message: str,
    *,
    thread_id: str,
    release: Callable[[], None],
    is_disconnected: Callable[[], Awaitable[bool]],
) -> AsyncIterator[str]:
    """Stream SSE frames from a single `AgentService.stream()` execution.

    Always calls `release()` in `finally` (including on disconnect, error, or cancellation).
    """
    event_id = 0
    try:
        async for event in service.stream(message, thread_id=thread_id):
            if await is_disconnected():
                logger.info(
                    "SSE client disconnected; stopping stream",
                    extra={"thread_id": thread_id, "status": "cancelled"},
                )
                break
            event_id += 1
            yield format_sse_event(event, event_id=event_id)
    except asyncio.CancelledError:
        logger.info(
            "SSE stream cancelled",
            extra={"thread_id": thread_id, "status": "cancelled"},
        )
        raise
    finally:
        release()
