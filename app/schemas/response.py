"""Response and discriminated streaming event schemas for the agent service."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.agent.state import ExecutionStatus


def _utc_now() -> datetime:
    return datetime.now(UTC)


class AgentResponse(BaseModel):
    """Normalized final response returned by `AgentService.invoke()`."""

    request_id: str
    thread_id: str
    answer: str
    status: ExecutionStatus
    termination_reason: str | None = None
    llm_calls: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    tool_rounds: int = Field(ge=0)
    duration_ms: float = Field(ge=0.0)


class _BaseAgentEvent(BaseModel):
    """Common envelope shared across all streaming agent events."""

    request_id: str
    thread_id: str
    node: str | None = None
    timestamp: datetime = Field(default_factory=_utc_now)


class AgentStartedEvent(_BaseAgentEvent):
    """Emitted when execution begins for a user request."""

    event_type: Literal["agent_started"] = "agent_started"
    payload: dict[str, Any] = Field(default_factory=dict)


class ModelTokenEvent(_BaseAgentEvent):
    """Emitted for incremental user-visible text tokens from the model."""

    event_type: Literal["model_token"] = "model_token"
    payload: dict[str, Any] = Field(default_factory=dict)


class ToolStartedEvent(_BaseAgentEvent):
    """Emitted immediately before a permitted tool starts executing."""

    event_type: Literal["tool_started"] = "tool_started"
    payload: dict[str, Any] = Field(default_factory=dict)


class ToolCompletedEvent(_BaseAgentEvent):
    """Emitted when a tool completes successfully."""

    event_type: Literal["tool_completed"] = "tool_completed"
    payload: dict[str, Any] = Field(default_factory=dict)


class ToolFailedEvent(_BaseAgentEvent):
    """Emitted when a tool call fails, is denied, or is invalid."""

    event_type: Literal["tool_failed"] = "tool_failed"
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentCompletedEvent(_BaseAgentEvent):
    """Emitted when execution completes successfully with a final response."""

    event_type: Literal["agent_completed"] = "agent_completed"
    payload: dict[str, Any] = Field(default_factory=dict)


class AgentFailedEvent(_BaseAgentEvent):
    """Emitted when execution terminates with a failure."""

    event_type: Literal["agent_failed"] = "agent_failed"
    payload: dict[str, Any] = Field(default_factory=dict)


class LimitReachedEvent(_BaseAgentEvent):
    """Emitted when execution stops because a configured safeguard limit was reached."""

    event_type: Literal["limit_reached"] = "limit_reached"
    payload: dict[str, Any] = Field(default_factory=dict)


AgentEvent = Annotated[
    AgentStartedEvent
    | ModelTokenEvent
    | ToolStartedEvent
    | ToolCompletedEvent
    | ToolFailedEvent
    | AgentCompletedEvent
    | AgentFailedEvent
    | LimitReachedEvent,
    Field(discriminator="event_type"),
]
