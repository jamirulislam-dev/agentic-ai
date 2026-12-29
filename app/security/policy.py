"""Typed security policy, tool-argument guards, and HITL extension seam."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.security.redaction import TextRedactor

InjectionDetectionMode = Literal["off", "warn", "block"]


class ToolApprovalHook(Protocol):
    """Extension seam for future human-in-the-loop approval before side-effecting tools.

    Return `(True, None)` to allow execution or `(False, reason)` to deny.
    """

    def __call__(self, tool_name: str, args: dict[str, Any]) -> tuple[bool, str | None]: ...


@dataclass(frozen=True, slots=True)
class SecurityPolicy:
    """Immutable security configuration injected explicitly from the composition root."""

    input_sanitization: bool = True
    frame_tool_outputs: bool = True
    injection_detection_mode: InjectionDetectionMode = "warn"
    redact_output_secrets: bool = True
    max_identical_tool_calls: int = 3
    max_tool_arg_string_chars: int = 10_000
    allowed_tools: frozenset[str] | None = None
    canary_enabled: bool = False
    secrets: tuple[str, ...] = ()
    approval_hook: ToolApprovalHook | None = None

    def build_redactor(self) -> TextRedactor:
        """Create a `TextRedactor` configured with this policy's known secrets."""
        return TextRedactor(self.secrets)


def canonical_tool_call_signature(tool_name: str, args: dict[str, Any]) -> str:
    """Compute a deterministic digest for `(tool_name, args)` without exposing raw args."""
    payload = json.dumps(
        {"tool": tool_name, "args": args},
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_tool_arg_strings(args: dict[str, Any], *, max_string_chars: int) -> str | None:
    """Return an error reason if any nested string in `args` exceeds `max_string_chars`."""
    stack: list[Any] = [args]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            if len(current) > max_string_chars:
                return f"tool string argument exceeds maximum allowed length ({max_string_chars})"
        elif isinstance(current, dict):
            stack.extend(current.keys())
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    return None


def resolve_effective_allowed_tools(
    registered_names: Iterable[str],
    configured: frozenset[str] | None,
    explicit: frozenset[str] | None,
) -> tuple[frozenset[str] | None, tuple[str, ...]]:
    """Intersect configured and explicit tool allowlists and report unknown configured names.

    Returns:
        `(effective_allowlist, unknown_configured_names)`
    """
    registered = frozenset(registered_names)
    unknown: tuple[str, ...] = ()
    if configured is not None:
        unknown = tuple(sorted(configured - registered))

    if configured is None and explicit is None:
        return None, unknown
    if configured is None:
        return explicit, unknown
    if explicit is None:
        return configured, unknown
    return configured & explicit, unknown
