"""Unit tests for calculator tools, product lookup, and ToolRegistry."""

from __future__ import annotations

import math

import pytest
from langchain_core.tools import tool

from app.core.exceptions import ToolRegistrationError
from app.tools.calculator import add, divide, multiply, subtract
from app.tools.knowledge import PRODUCTS, search_product
from app.tools.registry import ToolRegistry, create_default_registry


def test_calculator_operations() -> None:
    assert add.invoke({"a": 12, "b": 30}) == 42.0
    assert subtract.invoke({"a": 10, "b": 4.5}) == 5.5
    assert multiply.invoke({"a": 6, "b": 7}) == 42.0
    assert divide.invoke({"a": 21, "b": 3}) == 7.0


def test_divide_by_zero_raises() -> None:
    with pytest.raises(ValueError, match="Cannot divide by zero"):
        divide.invoke({"a": 10, "b": 0})


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf])
def test_non_finite_calculator_inputs_rejected(bad_value: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        add.invoke({"a": bad_value, "b": 1})
    with pytest.raises(ValueError, match="finite"):
        multiply.invoke({"a": 2, "b": bad_value})


def test_search_product_found_case_insensitive() -> None:
    result = search_product.invoke({"product_name": "  LaPtOp  "})
    assert result["found"] is True
    assert result["product"] == "laptop"
    assert result["price"] == PRODUCTS["laptop"]["price"]
    assert result["stock"] == PRODUCTS["laptop"]["stock"]


def test_search_product_unknown() -> None:
    result = search_product.invoke({"product_name": "tablet"})
    assert result["found"] is False
    assert "laptop" in result["available_products"]


def test_search_product_empty() -> None:
    result = search_product.invoke({"product_name": "   "})
    assert result["found"] is False
    assert "error" in result


def test_tool_registry_operations() -> None:
    registry = create_default_registry()
    assert len(registry) == 5
    assert "add" in registry
    assert registry.has("search_product")
    assert registry.get("add").name == "add"

    subset = registry.subset(["add", "multiply"])
    assert subset.names() == ("add", "multiply")

    with pytest.raises(KeyError):
        registry.get("nonexistent")


def test_tool_registry_rejects_duplicates() -> None:
    @tool
    def sample_tool(x: int) -> int:
        """Sample tool."""
        return x

    registry = ToolRegistry([sample_tool])
    with pytest.raises(ToolRegistrationError, match="already registered"):
        registry.register(sample_tool)
