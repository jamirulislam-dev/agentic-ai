"""Arithmetic tools with explicit input validation and finite-number guarantees.

No dynamic evaluation (`eval`) is ever used.
"""

from __future__ import annotations

import math

from langchain_core.tools import BaseTool, tool


def _validate_finite(value: float, name: str) -> float:
    """Validate that an arithmetic operand is a real, finite number (not bool/NaN/Inf)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Parameter '{name}' must be a finite numeric value.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Parameter '{name}' must be finite (got {value!r}).")
    return number


def _ensure_finite_result(result: float, operation: str) -> float:
    """Reject overflowing calculations that yield NaN or infinity."""
    if not math.isfinite(result):
        raise ValueError(f"Result of {operation} is not finite.")
    return result


@tool
def add(a: float, b: float) -> float:
    """Add two finite numbers and return their sum."""
    x = _validate_finite(a, "a")
    y = _validate_finite(b, "b")
    return _ensure_finite_result(x + y, "addition")


@tool
def subtract(a: float, b: float) -> float:
    """Subtract finite number b from finite number a and return the difference."""
    x = _validate_finite(a, "a")
    y = _validate_finite(b, "b")
    return _ensure_finite_result(x - y, "subtraction")


@tool
def multiply(a: float, b: float) -> float:
    """Multiply two finite numbers and return their product."""
    x = _validate_finite(a, "a")
    y = _validate_finite(b, "b")
    return _ensure_finite_result(x * y, "multiplication")


@tool
def divide(a: float, b: float) -> float:
    """Divide finite number a by non-zero finite number b and return the quotient."""
    x = _validate_finite(a, "a")
    y = _validate_finite(b, "b")
    if y == 0.0:
        raise ValueError("Cannot divide by zero.")
    return _ensure_finite_result(x / y, "division")


CALCULATOR_TOOLS: tuple[BaseTool, ...] = (add, subtract, multiply, divide)
