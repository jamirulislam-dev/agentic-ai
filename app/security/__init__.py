"""Defense-in-depth prompt-injection prevention primitives."""

from app.security.detector import DetectionResult, inspect_text
from app.security.framing import (
    UNTRUSTED_TAG,
    build_canary_instruction,
    escape_untrusted_delimiters,
    frame_untrusted_content,
    generate_nonce,
)
from app.security.policy import (
    InjectionDetectionMode,
    SecurityPolicy,
    ToolApprovalHook,
    canonical_tool_call_signature,
    resolve_effective_allowed_tools,
    validate_tool_arg_strings,
)
from app.security.redaction import (
    SECRET_TOKEN_PATTERN,
    StreamingRedactor,
    TextRedactor,
    contains_canary,
    generate_canary_token,
)
from app.security.sanitizer import (
    sanitize_tool_error_text,
    sanitize_untrusted_label,
    sanitize_user_text,
    strip_invisible_and_control_chars,
)

__all__ = [
    "SECRET_TOKEN_PATTERN",
    "UNTRUSTED_TAG",
    "DetectionResult",
    "InjectionDetectionMode",
    "SecurityPolicy",
    "StreamingRedactor",
    "TextRedactor",
    "ToolApprovalHook",
    "build_canary_instruction",
    "canonical_tool_call_signature",
    "contains_canary",
    "escape_untrusted_delimiters",
    "frame_untrusted_content",
    "generate_canary_token",
    "generate_nonce",
    "inspect_text",
    "resolve_effective_allowed_tools",
    "sanitize_tool_error_text",
    "sanitize_untrusted_label",
    "sanitize_user_text",
    "strip_invisible_and_control_chars",
    "validate_tool_arg_strings",
]
