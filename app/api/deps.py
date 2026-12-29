"""FastAPI dependencies wired against application state."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.agent.service import AgentService
from app.api.concurrency import ConcurrencyCoordinator
from app.bootstrap import ApplicationContainer
from app.core.config import Settings

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_container(request: Request) -> ApplicationContainer:
    """Return the initialized ApplicationContainer from FastAPI app state."""
    container: ApplicationContainer | None = getattr(request.app.state, "container", None)
    if container is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Application container is not initialized.",
        )
    return container


def get_settings(
    container: Annotated[ApplicationContainer, Depends(get_container)],
) -> Settings:
    """Return resolved application settings."""
    return container.settings


def get_agent_service(
    container: Annotated[ApplicationContainer, Depends(get_container)],
) -> AgentService:
    """Return the shared AgentService instance."""
    return container.service


def get_concurrency(request: Request) -> ConcurrencyCoordinator:
    """Return the process-local ConcurrencyCoordinator."""
    coordinator: ConcurrencyCoordinator | None = getattr(request.app.state, "concurrency", None)
    if coordinator is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Concurrency coordinator is not initialized.",
        )
    return coordinator


def require_api_key(
    provided_key: Annotated[str | None, Security(_api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Enforce constant-time X-API-Key verification when API authentication is enabled."""
    if not settings.api_auth_enabled:
        return

    expected = settings.api_key.get_secret_value().strip() if settings.api_key else ""
    if not expected or not provided_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )
    if not hmac.compare_digest(provided_key.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )
