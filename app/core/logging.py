"""Structured standard-library logging with secret redaction."""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence

from app.security.redaction import SECRET_TOKEN_PATTERN

_STRUCTURED_FIELDS = (
    "request_id",
    "thread_id",
    "node",
    "tool",
    "duration_ms",
    "llm_calls",
    "tool_calls",
    "tool_rounds",
    "status",
    "error_category",
    "security_flags",
    "security_rules",
)

_TOKEN_PATTERN = SECRET_TOKEN_PATTERN


class SecretRedactingFilter(logging.Filter):
    """Logging filter that masks known secret values and credential-like tokens."""

    def __init__(self, secrets: Sequence[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(s for s in secrets if s and len(s) >= 6)

    def _redact(self, text: str) -> str:
        redacted = text
        for secret in self._secrets:
            if secret in redacted:
                redacted = redacted.replace(secret, "[REDACTED]")
        return _TOKEN_PATTERN.sub("[REDACTED]", redacted)

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact secrets from log messages and structured extra fields."""
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: self._redact(v) if isinstance(v, str) else v for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self._redact(arg) if isinstance(arg, str) else arg for arg in record.args
                )
        for field in _STRUCTURED_FIELDS:
            val = getattr(record, field, None)
            if isinstance(val, str):
                setattr(record, field, self._redact(val))
        return True


class StructuredFormatter(logging.Formatter):
    """Concise log formatter appending known execution metadata fields when present."""

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        extras: list[str] = []
        for field in _STRUCTURED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                extras.append(f"{field}={value}")
        if extras:
            return f"{base} | {' '.join(extras)}"
        return base


def configure_logging(level: str = "INFO", *, secrets: Sequence[str] = ()) -> None:
    """Configure root logging for the application in an idempotent way."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    app_logger = logging.getLogger("app")
    app_logger.setLevel(numeric_level)
    app_logger.propagate = False

    # Replace existing handlers cleanly so repeated calls never duplicate output.
    for handler in list(app_logger.handlers):
        app_logger.removeHandler(handler)

    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(numeric_level)
    handler.setFormatter(
        StructuredFormatter(
            fmt="%(asctime)s %(levelname)s %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    handler.addFilter(SecretRedactingFilter(secrets))
    app_logger.addHandler(handler)

    # Keep verbose HTTP/SDK internals quiet unless explicitly debugging.
    noisy_level = logging.INFO if numeric_level == logging.DEBUG else logging.WARNING
    for noisy_name in ("httpx", "httpcore", "openai", "urllib3"):
        logging.getLogger(noisy_name).setLevel(noisy_level)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger scoped under the `app` namespace."""
    if name == "app" or name.startswith("app."):
        return logging.getLogger(name)
    return logging.getLogger(f"app.{name}")
