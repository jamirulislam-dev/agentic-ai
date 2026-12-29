"""Secret/credential redaction, split-chunk streaming redaction, and canary checks."""

from __future__ import annotations

import re
import secrets
from collections.abc import Sequence
from typing import Any

# Shared single source of truth used by both logging and runtime redaction.
SECRET_TOKEN_PATTERN = re.compile(
    r"(?i)(sk-[a-z0-9_-]{12,}|bearer\s+[a-z0-9._~+/-]{12,}|"
    r"api[_-]?key['\"]?\s*[:=]\s*['\"]?[^\s'\"]{8,})"
)

_MIN_SECRET_LENGTH = 6
_MAX_STREAM_HOLD_CHARS = 256
_DEFAULT_TOKEN_HOLD_CHARS = 64


class TextRedactor:
    """Redacts configured secret values and credential-like token patterns."""

    def __init__(
        self,
        secret_values: Sequence[str] = (),
        *,
        placeholder: str = "[REDACTED]",
    ) -> None:
        cleaned = sorted(
            {s for s in secret_values if isinstance(s, str) and len(s) >= _MIN_SECRET_LENGTH},
            key=len,
            reverse=True,
        )
        self._secrets: tuple[str, ...] = tuple(cleaned)
        self._placeholder = placeholder

    @property
    def max_secret_length(self) -> int:
        """Return the length of the longest registered literal secret."""
        return len(self._secrets[0]) if self._secrets else 0

    def redact(self, text: str) -> tuple[str, bool]:
        """Return `(redacted_text, was_redacted)` for the supplied string."""
        if not text:
            return text, False
        redacted = text
        changed = False
        for secret in self._secrets:
            if secret in redacted:
                redacted = redacted.replace(secret, self._placeholder)
                changed = True
        new_text, count = SECRET_TOKEN_PATTERN.subn(self._placeholder, redacted)
        if count:
            redacted = new_text
            changed = True
        return redacted, changed

    def redact_text(self, text: str) -> str:
        """Convenience helper returning only the redacted string."""
        redacted, _ = self.redact(text)
        return redacted

    def contains_secret(self, text: str) -> bool:
        """Return True if `text` contains any known secret or credential-like token."""
        if not text:
            return False
        for secret in self._secrets:
            if secret in text:
                return True
        return SECRET_TOKEN_PATTERN.search(text) is not None

    def contains_secret_in_value(self, value: Any) -> bool:
        """Recursively check structured JSON-like values for secrets."""
        if isinstance(value, str):
            return self.contains_secret(value)
        if isinstance(value, dict):
            return any(
                self.contains_secret_in_value(k) or self.contains_secret_in_value(v)
                for k, v in value.items()
            )
        if isinstance(value, (list, tuple, set)):
            return any(self.contains_secret_in_value(item) for item in value)
        return False


class StreamingRedactor:
    """Overlap-safe incremental redactor catching secrets split across SSE token chunks."""

    def __init__(
        self, redactor: TextRedactor, *, min_hold_chars: int = _DEFAULT_TOKEN_HOLD_CHARS
    ) -> None:
        self._redactor = redactor
        raw_hold = max(min_hold_chars, redactor.max_secret_length)
        self._hold_chars = min(_MAX_STREAM_HOLD_CHARS, raw_hold)
        self._buffer = ""
        self.redacted = False

    def feed(self, chunk: str) -> str:
        """Buffer an incoming token chunk and emit only the safe prefix."""
        if not chunk:
            return ""
        self._buffer += chunk
        self._buffer, changed = self._redactor.redact(self._buffer)
        if changed:
            self.redacted = True

        if len(self._buffer) <= self._hold_chars:
            return ""

        emit_len = len(self._buffer) - self._hold_chars
        emit = self._buffer[:emit_len]
        self._buffer = self._buffer[emit_len:]
        return emit

    def flush(self) -> str:
        """Redact and emit any remaining buffered text at stream completion."""
        if not self._buffer:
            return ""
        final, changed = self._redactor.redact(self._buffer)
        if changed:
            self.redacted = True
        self._buffer = ""
        return final


def generate_canary_token() -> str:
    """Generate an unpredictable per-request canary marker."""
    return f"CNRY-{secrets.token_hex(8)}"


def contains_canary(text: str, canary: str | None) -> bool:
    """Return True when the ephemeral canary marker appears in model output."""
    if not canary or not text:
        return False
    return canary in text
