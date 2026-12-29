"""Synchronous JSON and Server-Sent Events (SSE) chat endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.agent.service import AgentService
from app.api.concurrency import ConcurrencyCoordinator
from app.api.deps import get_agent_service, get_concurrency, require_api_key
from app.api.schemas import ErrorResponse
from app.api.sse import SSE_HEADERS, stream_agent_sse
from app.memory.checkpointer import generate_thread_id
from app.schemas.request import AgentRequest
from app.schemas.response import AgentResponse

router = APIRouter(
    prefix="/v1/chat",
    tags=["chat"],
    dependencies=[Depends(require_api_key)],
    responses={
        401: {"model": ErrorResponse, "description": "Invalid or missing API key"},
        409: {"model": ErrorResponse, "description": "Thread already has an active request"},
        413: {"model": ErrorResponse, "description": "Request body exceeds configured limit"},
        422: {"model": ErrorResponse, "description": "Request validation failed"},
        503: {"model": ErrorResponse, "description": "Server at concurrent request capacity"},
    },
)


@router.post("", response_model=AgentResponse)
async def chat(
    body: AgentRequest,
    service: Annotated[AgentService, Depends(get_agent_service)],
    coordinator: Annotated[ConcurrencyCoordinator, Depends(get_concurrency)],
) -> AgentResponse:
    """Execute one agent turn and return the normalized `AgentResponse`.

    Agent-level terminal outcomes (`completed`, `limit_reached`, `failed`) are
    returned with HTTP 200 and reflected in `status` and `termination_reason`.
    """
    thread_id = body.thread_id or generate_thread_id()
    release = coordinator.acquire(thread_id)
    try:
        return await service.invoke(body.message, thread_id=thread_id)
    finally:
        release()


@router.post(
    "/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "Server-Sent Events stream emitting typed AgentEvent JSON frames "
                "from a single LangGraph execution."
            ),
        }
    },
)
async def chat_stream(
    body: AgentRequest,
    request: Request,
    service: Annotated[AgentService, Depends(get_agent_service)],
    coordinator: Annotated[ConcurrencyCoordinator, Depends(get_concurrency)],
) -> StreamingResponse:
    """Execute one agent turn and stream typed `AgentEvent` updates over SSE."""
    thread_id = body.thread_id or generate_thread_id()
    release = coordinator.acquire(thread_id)
    try:
        event_stream = stream_agent_sse(
            service,
            body.message,
            thread_id=thread_id,
            release=release,
            is_disconnected=request.is_disconnected,
        )
        return StreamingResponse(
            event_stream,
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )
    except Exception:
        release()
        raise
