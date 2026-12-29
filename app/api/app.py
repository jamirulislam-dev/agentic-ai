"""FastAPI application factory wrapping the existing `ApplicationContainer`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.concurrency import ConcurrencyCoordinator
from app.api.errors import register_exception_handlers
from app.api.middleware import RequestContextMiddleware, configure_cors
from app.api.routes import chat, health, meta, threads
from app.api.static import mount_web_ui
from app.bootstrap import ApplicationContainer, bootstrap_app
from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    container: ApplicationContainer | None = None,
) -> FastAPI:
    """Construct the FastAPI application without initializing LLMs at import time.

    Passing an explicit `container` allows offline automated tests to inject a
    `bootstrap_app()` instance backed by a deterministic fake chat model.
    """
    resolved_settings = (
        container.settings if container is not None else (settings or get_settings())
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if getattr(app.state, "container", None) is None:
            resolved_settings.validate_api_security()
            if resolved_settings.app_env == "production" and not resolved_settings.api_auth_enabled:
                logger.warning("Starting API server in production with API_AUTH_ENABLED=false.")
            app_container = bootstrap_app(resolved_settings)
            app.state.container = app_container
            app.state.concurrency = ConcurrencyCoordinator(
                app_container.settings.api_max_concurrent_requests
            )
            logger.info(
                "API server ready",
                extra={"status": "ready"},
            )
        try:
            yield
        finally:
            if container is None:
                app.state.container = None

    docs_url = "/docs" if resolved_settings.api_docs_enabled else None
    redoc_url = "/redoc" if resolved_settings.api_docs_enabled else None
    openapi_url = "/openapi.json" if resolved_settings.api_docs_enabled else None

    app = FastAPI(
        title=f"{resolved_settings.app_name} API",
        version="0.1.0",
        description="HTTP/SSE API adapter over the explicit LangGraph AgentService.",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    # Pre-wire explicitly injected containers so ASGI test clients work with or without lifespan.
    if container is not None:
        container.settings.validate_api_security()
        app.state.container = container
        app.state.concurrency = ConcurrencyCoordinator(
            container.settings.api_max_concurrent_requests
        )
    else:
        app.state.container = None
        app.state.concurrency = None

    register_exception_handlers(app)
    configure_cors(app, resolved_settings)
    app.add_middleware(
        RequestContextMiddleware,
        max_request_bytes=resolved_settings.api_max_request_bytes,
    )

    app.include_router(health.router)
    app.include_router(threads.router)
    app.include_router(meta.router)
    app.include_router(chat.router)
    mount_web_ui(app, resolved_settings)

    return app
