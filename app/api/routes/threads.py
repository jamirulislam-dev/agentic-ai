"""Conversation thread provisioning endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.deps import require_api_key
from app.api.schemas import ThreadCreateResponse
from app.memory.checkpointer import generate_thread_id

router = APIRouter(
    prefix="/v1/threads",
    tags=["threads"],
    dependencies=[Depends(require_api_key)],
)


@router.post("", response_model=ThreadCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_thread() -> ThreadCreateResponse:
    """Generate a new unique conversation thread ID."""
    return ThreadCreateResponse(thread_id=generate_thread_id())
