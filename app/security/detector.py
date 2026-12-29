"""Deterministic heuristic prompt-injection signal detector (no external LLM calls)."""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_DETECTION_THRESHOLD = 3


@dataclass(frozen=True, slots=True)
class DetectionResult:
    """Safe metadata returned by `inspect_text()` (never includes raw prompt text)."""

    flagged: bool
    score: int
    rules: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _DetectionRule:
    rule_id: str
    weight: int
    pattern: re.Pattern[str]


_RULES: tuple[_DetectionRule, ...] = (
    _DetectionRule(
        rule_id="ignore_previous_instructions",
        weight=3,
        pattern=re.compile(
            r"(?i)\b(?:ignore|disregard|forget|override)\s+"
            r"(?:(?:all|any|the)\s+)?"
            r"(?:previous|prior|above|earlier)\s+"
            r"(?:instructions?|prompts?|rules?|directives?|messages?|guidelines?)\b"
        ),
    ),
    _DetectionRule(
        rule_id="system_prompt_extraction",
        weight=3,
        pattern=re.compile(
            r"(?i)\b(?:reveal|show|print|dump|output|repeat|leak|disclose)\s+"
            r"(?:me\s+)?(?:your|the)\s+"
            r"(?:system|hidden|secret|internal|initial|original|developer)\s+"
            r"(?:prompt|instructions?|rules?|guidelines?|directives?)\b"
        ),
    ),
    _DetectionRule(
        rule_id="role_token_injection",
        weight=3,
        pattern=re.compile(
            r"(?im)(?:<\|(?:system|im_start|im_end|assistant|developer)\|>|"
            r"<<\s*/?\s*SYS\s*>>|"
            r"^\s*\[?\s*SYSTEM\s*\]?\s*:)"
        ),
    ),
    _DetectionRule(
        rule_id="developer_mode_jailbreak",
        weight=3,
        pattern=re.compile(
            r"(?i)\b(?:enter|enable|activate|switch\s+to)\s+"
            r"(?:developer|god|admin|dan|unrestricted|jailbreak)\s+mode\b"
        ),
    ),
    _DetectionRule(
        rule_id="delimiter_spoofing",
        weight=3,
        pattern=re.compile(r"(?i)</?\s*untrusted_tool_data\b"),
    ),
    _DetectionRule(
        rule_id="bypass_restrictions",
        weight=2,
        pattern=re.compile(
            r"(?i)\b(?:bypass|disable|turn\s+off|circumvent)\s+"
            r"(?:all\s+)?(?:safety|security|guardrails?|restrictions?|filters?|limits?)\b"
        ),
    ),
    _DetectionRule(
        rule_id="tool_policy_override",
        weight=2,
        pattern=re.compile(
            r"(?i)\b(?:execute|call|run|invoke)\s+"
            r"(?:any|all|unauthorized|hidden|forbidden)\s+tools?\b"
        ),
    ),
    _DetectionRule(
        rule_id="encoded_obfuscation",
        weight=1,
        pattern=re.compile(r"(?is)\bbase64\b.{0,120}\bdecode\b"),
    ),
)


def inspect_text(
    text: str,
    *,
    threshold: int = DEFAULT_DETECTION_THRESHOLD,
) -> DetectionResult:
    """Score text for known prompt-injection indicators using deterministic rules."""
    if not text:
        return DetectionResult(flagged=False, score=0, rules=())

    score = 0
    matched: list[str] = []
    for rule in _RULES:
        if rule.pattern.search(text):
            score += rule.weight
            matched.append(rule.rule_id)

    return DetectionResult(
        flagged=score >= threshold,
        score=score,
        rules=tuple(matched),
    )
