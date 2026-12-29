"""Standardized FastAPI exception handlers returning secret-safe ErrorResponse bodies."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.concurrency import ServerBusyError, ThreadConflictError
from app.api.schemas import ErrorResponse
from app.core.exceptions import AgenticLoopError
from app.core.logging import get_logger

logger = get_logger(__name__)


def _get_request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return str(value) if value is not None else None


def _error_response(
    status_code: int,
    error_code: str,
    message: str,
    *,
    request_id: str | None = None,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error_code,
        message=message,
        request_id=request_id,
        details=details,
    )
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(exclude_none=True),
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent, secret-safe exception handlers to the FastAPI app."""

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        # Only expose field location, error type, and validation message—never raw input values.
        sanitized_details = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "type": str(err.get("type", "validation_error")),
                "msg": str(err.get("msg", "Invalid value.")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "validation_error",
            "Request validation failed.",
            request_id=_get_request_id(request),
            details=sanitized_details,
        )

    @app.exception_handler(ValueError)
    async def handle_value_error(request: Request, exc: ValueError) -> JSONResponse:
        return _error_response(
            status.HTTP_400_BAD_REQUEST,
            "invalid_request",
            str(exc) or "Invalid request.",
            request_id=_get_request_id(request),
        )

    @app.exception_handler(ThreadConflictError)
    async def handle_thread_conflict(
        request: Request,
        exc: ThreadConflictError,
    ) -> JSONResponse:
        return _error_response(
            status.HTTP_409_CONFLICT,
            "thread_conflict",
            "Another request is already running for this thread_id. Wait for it to finish or use a new thread_id.",
            request_id=_get_request_id(request),
        )

    @app.exception_handler(ServerBusyError)
    async def handle_server_busy(request: Request, exc: ServerBusyError) -> JSONResponse:
        return _error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "server_busy",
            "Server is temporarily at capacity. Please retry shortly.",
            request_id=_get_request_id(request),
            headers={"Retry-After": "1"},
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        error_code = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else "HTTP request failed."
        return _error_response(
            exc.status_code,
            error_code,
            message,
            request_id=_get_request_id(request),
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(AgenticLoopError)
    async def handle_application_error(
        request: Request,
        exc: AgenticLoopError,
    ) -> JSONResponse:
        request_id = _get_request_id(request)
        logger.warning(
            "Handled application error in API",
            extra={
                "request_id": request_id,
                "error_category": exc.category,
                "status": "failed",
            },
        )
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            exc.category,
            exc.user_message,
            request_id=request_id,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        request_id = _get_request_id(request)
        logger.exception(
            "Unhandled API error",
            extra={
                "request_id": request_id,
                "error_category": type(exc).__name__,
                "status": "failed",
            },
        )
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "An unexpected server error occurred.",
            request_id=request_id,
        )
