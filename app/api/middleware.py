"""Pure ASGI middleware for request IDs, body-size limits, safe logging, and CORS."""

from __future__ import annotations

import json
import re
import time
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})


def _resolve_request_id(headers: list[tuple[bytes, bytes]]) -> str:
    for key, value in headers:
        if key.lower() == b"x-request-id":
            decoded = value.decode("ascii", errors="ignore").strip()
            if _SAFE_REQUEST_ID.match(decoded):
                return decoded
    return f"req-{uuid4().hex[:12]}"


def _get_content_length(headers: list[tuple[bytes, bytes]]) -> int | None:
    for key, value in headers:
        if key.lower() == b"content-length":
            try:
                length = int(value.decode("ascii", errors="strict").strip())
                return length if length >= 0 else None
            except (UnicodeDecodeError, ValueError):
                return None
    return None


async def _send_json_error(
    send: Any,
    status_code: int,
    error_code: str,
    message: str,
    request_id: str,
) -> None:
    body = json.dumps(
        {
            "error_code": error_code,
            "message": message,
            "request_id": request_id,
        }
    ).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"x-request-id", request_id.encode("ascii")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body, "more_body": False})


class RequestContextMiddleware:
    """ASGI middleware attaching X-Request-ID, bounding body size, and logging metadata.

    Implemented as pure ASGI middleware (rather than BaseHTTPMiddleware) so SSE
    streaming responses and client disconnect cancellation pass through directly.
    """

    def __init__(self, app: Any, *, max_request_bytes: int) -> None:
        self.app = app
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers: list[tuple[bytes, bytes]] = list(scope.get("headers") or [])
        request_id = _resolve_request_id(headers)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id

        method = str(scope.get("method", ""))
        path = str(scope.get("path", ""))
        started = time.perf_counter()
        status_code = 500

        # Enforce request body size limit before passing control to FastAPI/Pydantic.
        app_receive = receive
        if method in _BODY_METHODS:
            declared_length = _get_content_length(headers)
            if declared_length is not None and declared_length > self.max_request_bytes:
                await _send_json_error(
                    send,
                    413,
                    "request_too_large",
                    f"Request body exceeds maximum allowed size ({self.max_request_bytes} bytes).",
                    request_id,
                )
                duration_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.warning(
                    "Rejected oversized HTTP request",
                    extra={
                        "request_id": request_id,
                        "status": "413",
                        "duration_ms": duration_ms,
                    },
                )
                return

            chunks: list[bytes] = []
            total_bytes = 0
            body_complete = False
            while not body_complete:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                if message["type"] != "http.request":
                    continue
                chunk = message.get("body", b"") or b""
                total_bytes += len(chunk)
                if total_bytes > self.max_request_bytes:
                    await _send_json_error(
                        send,
                        413,
                        "request_too_large",
                        (
                            "Request body exceeds maximum allowed size "
                            f"({self.max_request_bytes} bytes)."
                        ),
                        request_id,
                    )
                    duration_ms = round((time.perf_counter() - started) * 1000, 2)
                    logger.warning(
                        "Rejected oversized streamed HTTP request body",
                        extra={
                            "request_id": request_id,
                            "status": "413",
                            "duration_ms": duration_ms,
                        },
                    )
                    return
                chunks.append(chunk)
                body_complete = not message.get("more_body", False)

            buffered_body = b"".join(chunks)
            body_replayed = False

            async def replay_receive() -> dict[str, Any]:
                nonlocal body_replayed
                if not body_replayed:
                    body_replayed = True
                    return {
                        "type": "http.request",
                        "body": buffered_body,
                        "more_body": False,
                    }
                # Pass through subsequent messages so `request.is_disconnected()` keeps working.
                return await receive()

            app_receive = replay_receive

        async def send_with_request_id(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                resp_headers = list(message.get("headers") or [])
                has_req_id = any(k.lower() == b"x-request-id" for k, _ in resp_headers)
                if not has_req_id:
                    resp_headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": resp_headers}
            await send(message)

        try:
            await self.app(scope, app_receive, send_with_request_id)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            # Log safe request metadata only—never headers, query strings, prompts, or payloads.
            logger.info(
                "HTTP %s %s",
                method,
                path,
                extra={
                    "request_id": request_id,
                    "status": str(status_code),
                    "duration_ms": duration_ms,
                },
            )


def configure_cors(app: FastAPI, settings: Settings) -> None:
    """Install CORSMiddleware when explicit origins are configured."""
    if not settings.api_cors_origins:
        return

    has_wildcard = "*" in settings.api_cors_origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.api_cors_origins),
        allow_credentials=not has_wildcard,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
