"""Pure, stdlib-only input/label/error sanitization utilities."""

from __future__ import annotations

import re
from typing import Any

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_BIDI_CHARS_RE = re.compile(r"[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
# Remove C0/C1 control characters while preserving tab (\x09), LF (\x0a), and CR (\x0d).
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_WHITESPACE_RUN_RE = re.compile(r"\s+")
_UNSAFE_LABEL_CHARS_RE = re.compile(r'[<>"\'\\\r\n\t]+')
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")


def strip_invisible_and_control_chars(text: str) -> tuple[str, tuple[str, ...]]:
    """Strip ANSI escapes, control chars, bidi overrides, and zero-width obfuscation chars.

    Returns:
        A tuple of `(cleaned_text, flags)` where `flags` contains only safe category names.
    """
    flags: list[str] = []
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")

    cleaned, count = _ANSI_ESCAPE_RE.subn("", cleaned)
    if count:
        flags.append("ansi_escape")

    cleaned, count = _BIDI_CHARS_RE.subn("", cleaned)
    if count:
        flags.append("bidi_char")

    cleaned, count = _ZERO_WIDTH_RE.subn("", cleaned)
    if count:
        flags.append("zero_width_char")

    cleaned, count = _CONTROL_CHARS_RE.subn("", cleaned)
    if count:
        flags.append("control_char")

    return cleaned, tuple(flags)


def sanitize_user_text(text: str) -> tuple[str, tuple[str, ...]]:
    """Normalize untrusted user text without altering benign Unicode content."""
    cleaned, flags = strip_invisible_and_control_chars(text)
    return cleaned.strip(), flags


def sanitize_untrusted_label(
    value: Any,
    *,
    max_chars: int = 80,
    fallback: str = "unknown",
) -> str:
    """Sanitize short metadata labels (e.g. tool names, call IDs) before embedding in messages."""
    raw = str(value) if value is not None else ""
    cleaned, _ = strip_invisible_and_control_chars(raw)
    cleaned = _UNSAFE_LABEL_CHARS_RE.sub(" ", cleaned)
    cleaned = _WHITESPACE_RUN_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return fallback
    if len(cleaned) > max_chars:
        return cleaned[: max(1, max_chars - 3)] + "..."
    return cleaned


def sanitize_tool_error_text(text: str, *, max_chars: int = 300) -> str:
    """Sanitize and bound tool error or denial text before returning it to the LLM."""
    cleaned, _ = strip_invisible_and_control_chars(text)
    cleaned = _EXCESS_NEWLINES_RE.sub("\n\n", cleaned).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    suffix = "...[truncated]"
    keep = max(0, max_chars - len(suffix))
    return cleaned[:keep] + suffix
