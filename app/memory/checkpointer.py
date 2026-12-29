"""Checkpointer factory and thread configuration helpers.

NOTE: `InMemorySaver` stores conversation state in process memory only. All
conversation history is lost when the application process restarts. The factory
boundary allows SQLite or PostgreSQL checkpointers to be added later without
modifying agent nodes or graph wiring.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import Settings
from app.core.exceptions import ConfigurationError


def generate_thread_id() -> str:
    """Generate a unique conversation thread identifier."""
    return f"thread-{uuid4().hex[:12]}"


def build_run_config(thread_id: str, recursion_limit: int) -> dict[str, Any]:
    """Construct the LangGraph runnable config for a thread invocation."""
    return {
        "configurable": {
            "thread_id": thread_id,
        },
        "recursion_limit": recursion_limit,
    }


def create_checkpointer(settings: Settings) -> BaseCheckpointSaver[Any] | None:
    """Create the configured LangGraph checkpointer, or None when memory is disabled.

    Raises:
        ConfigurationError: If an unsupported memory backend is configured.
    """
    if not settings.memory_enabled:
        return None

    if settings.memory_backend == "inmemory":
        return InMemorySaver()

    raise ConfigurationError(
        f"Unsupported MEMORY_BACKEND '{settings.memory_backend}'. Supported backends: 'inmemory'.",
    )
