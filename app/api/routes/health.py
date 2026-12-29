"""Health and readiness probe endpoints (always unauthenticated)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from app.api.schemas import HealthLiveResponse, HealthReadyResponse
from app.bootstrap import ApplicationContainer

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=HealthLiveResponse)
async def health_live() -> HealthLiveResponse:
    """Confirm the API server process is alive."""
    return HealthLiveResponse(status="ok")


@router.get("/ready", response_model=HealthReadyResponse)
async def health_ready(request: Request) -> HealthReadyResponse:
    """Confirm the application container and compiled graph are initialized."""
    container: ApplicationContainer | None = getattr(request.app.state, "container", None)
    if container is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Application is not ready.",
        )

    settings = container.settings
    return HealthReadyResponse(
        status="ready",
        model=settings.llm_model,
        memory_enabled=settings.memory_enabled,
        memory_backend=settings.memory_backend,
        tool_count=len(container.tool_registry),
    )
