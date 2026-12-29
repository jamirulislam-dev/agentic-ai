"""HTTP-specific Pydantic schemas for the FastAPI entry point.

Core transport-agnostic schemas remain in `app/schemas/`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Standardized, secret-safe JSON error payload returned by the API."""

    error_code: str
    message: str
    request_id: str | None = None
    details: list[dict[str, Any]] | None = None


class HealthLiveResponse(BaseModel):
    """Liveness probe response confirming the server process is responsive."""

    status: Literal["ok"] = "ok"


class HealthReadyResponse(BaseModel):
    """Readiness probe response confirming dependencies are initialized."""

    status: Literal["ready"] = "ready"
    model: str
    memory_enabled: bool
    memory_backend: str
    tool_count: int = Field(ge=0)


class ThreadCreateResponse(BaseModel):
    """Response returned when provisioning a new conversation thread ID."""

    thread_id: str


class ToolInfoResponse(BaseModel):
    """Read-only public metadata describing a registered tool."""

    name: str
    description: str


class ToolListResponse(BaseModel):
    """List of available tools registered in the application container."""

    tools: list[ToolInfoResponse]
