"""Application-specific exception hierarchy and error classification helpers."""

from __future__ import annotations

import re

_SECRET_LIKE_PATTERN = re.compile(
    r"(?i)(sk-[a-z0-9_-]{12,}|bearer\s+[a-z0-9._~+/-]{12,}|api[_-]?key['\"]?\s*[:=]\s*['\"]?[^\s'\"]{8,})"
)


def _sanitize_message(message: str) -> str:
    """Remove credential-like substrings from error messages."""
    return _SECRET_LIKE_PATTERN.sub("[REDACTED]", message)


class AgenticLoopError(Exception):
    """Base exception for all application errors."""

    category: str = "application_error"

    def __init__(
        self,
        message: str,
        *,
        user_message: str | None = None,
        category: str | None = None,
    ) -> None:
        sanitized = _sanitize_message(message)
        super().__init__(sanitized)
        self.message = sanitized
        self.user_message = _sanitize_message(user_message or sanitized)
        if category is not None:
            self.category = category


class ConfigurationError(AgenticLoopError):
    """Raised when application or provider configuration is invalid."""

    category = "configuration_error"


class LLMError(AgenticLoopError):
    """Base exception for language model provider failures."""

    category = "llm_error"


class LLMAuthenticationError(LLMError):
    """Raised when authentication or authorization against the LLM provider fails."""

    category = "llm_authentication_error"


class LLMConnectionError(LLMError):
    """Raised when the LLM endpoint cannot be reached."""

    category = "llm_connection_error"


class LLMRateLimitError(LLMError):
    """Raised when the LLM provider enforces a rate or quota limit."""

    category = "llm_rate_limit_error"


class LLMTimeoutError(LLMError):
    """Raised when an LLM request times out."""

    category = "llm_timeout_error"


class LLMCapabilityError(LLMError):
    """Raised when the configured model or server lacks a required capability."""

    category = "llm_capability_error"


class ToolError(AgenticLoopError):
    """Base exception for tool registration, validation, and execution errors."""

    category = "tool_error"


class ToolRegistrationError(ToolError):
    """Raised when registering a tool fails (e.g., duplicate or invalid name)."""

    category = "tool_registration_error"


class InvalidToolCallError(ToolError):
    """Raised when the model emits an unknown tool name or malformed arguments."""

    category = "invalid_tool_call_error"


class ToolExecutionError(ToolError):
    """Raised when executing a tool fails unexpectedly."""

    category = "tool_execution_error"


class ToolPermissionError(ToolError):
    """Raised when a requested tool is not permitted for execution."""

    category = "tool_permission_error"


class AgentExecutionError(AgenticLoopError):
    """Base exception for agent graph execution errors."""

    category = "agent_execution_error"


class AgentTimeoutError(AgentExecutionError):
    """Raised when overall agent execution exceeds the configured timeout."""

    category = "agent_timeout_error"


class AgentRecursionError(AgentExecutionError):
    """Raised when LangGraph exceeds its configured recursion limit."""

    category = "agent_recursion_error"


def classify_llm_error(exc: Exception) -> LLMError:
    """Map provider/network exceptions into structured LLMError instances.

    Raw provider payloads and credentials are never included in user-facing messages.
    """
    if isinstance(exc, LLMError):
        return exc

    cls_name = type(exc).__name__.lower()
    raw_msg = str(exc)
    lower_msg = raw_msg.lower()
    status_code = getattr(exc, "status_code", None)

    if status_code in (401, 403) or "authentication" in cls_name or "permissiondenied" in cls_name:
        return LLMAuthenticationError(
            "LLM provider rejected the API credentials (HTTP 401/403).",
            user_message=(
                "Authentication with the language model provider failed. "
                "Verify LLM_API_KEY and LLM_BASE_URL."
            ),
        )

    if status_code == 429 or "ratelimit" in cls_name or "rate limit" in lower_msg:
        return LLMRateLimitError(
            "LLM provider rate limit exceeded (HTTP 429).",
            user_message=(
                "The language model provider rate limit was reached. "
                "Please wait briefly and try again."
            ),
        )

    if "timeout" in cls_name or isinstance(exc, TimeoutError):
        return LLMTimeoutError(
            f"LLM request timed out ({type(exc).__name__}).",
            user_message=(
                "The language model provider did not respond in time. "
                "Check provider availability or increase LLM_TIMEOUT."
            ),
        )

    if (
        "connection" in cls_name
        or "connecterror" in cls_name
        or "apiconnection" in cls_name
        or isinstance(exc, ConnectionError)
    ):
        return LLMConnectionError(
            f"Failed to connect to LLM endpoint ({type(exc).__name__}).",
            user_message=(
                "Unable to connect to the language model endpoint. "
                "Verify LLM_BASE_URL and ensure the model server is running."
            ),
        )

    capability_markers = (
        "unsupported parameter",
        "does not support tools",
        "tool calling is not supported",
        "parallel_tool_calls",
        "max_tokens",
        "max_completion_tokens",
        "temperature",
        "streaming",
        "invalid_request_error",
    )
    if status_code in (400, 422) or any(marker in lower_msg for marker in capability_markers):
        return LLMCapabilityError(
            f"LLM provider rejected request parameters ({type(exc).__name__}).",
            user_message=(
                "The configured model or endpoint does not support one of the requested "
                "parameters or tool-calling features. Review LLM_MODEL, LLM_TEMPERATURE, "
                "LLM_MAX_TOKENS, and LLM_STREAMING."
            ),
        )

    return LLMError(
        f"Unexpected LLM provider failure ({type(exc).__name__}).",
        user_message=(
            "The language model provider encountered an unexpected error. "
            "Check application logs for details."
        ),
    )
