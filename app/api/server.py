"""Uvicorn entry point for running the Agentic Loop HTTP/SSE API server."""

from __future__ import annotations

import sys

import uvicorn

from app.core.config import get_settings
from app.core.exceptions import AgenticLoopError


def main() -> None:
    """Validate configuration and start Uvicorn with a single worker.

    `InMemorySaver` and `ConcurrencyCoordinator` are process-local, so this
    launcher intentionally runs with `workers=1`.
    """
    try:
        settings = get_settings()
        settings.validate_api_security()
    except AgenticLoopError as exc:
        print(f"Startup error: {exc.user_message}", file=sys.stderr)
        raise SystemExit(1) from exc

    if settings.api_host not in {"127.0.0.1", "localhost", "::1"} and not settings.api_auth_enabled:
        print(
            "WARNING: API server is binding to a non-loopback address "
            f"('{settings.api_host}') with API_AUTH_ENABLED=false.",
            file=sys.stderr,
        )

    uvicorn.run(
        "app.api.app:create_app",
        factory=True,
        host=settings.api_host,
        port=settings.api_port,
        workers=1,
        log_level=settings.log_level.lower(),
        access_log=False,
    )


if __name__ == "__main__":
    main()
