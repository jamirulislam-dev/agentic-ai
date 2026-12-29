"""Simulated read-only product lookup tool.

NOTE: `PRODUCTS` contains static demonstration data only and does not connect
to a real inventory or product database.
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import BaseTool, tool

PRODUCTS: dict[str, dict[str, int]] = {
    "laptop": {
        "price": 55000,
        "stock": 12,
    },
    "monitor": {
        "price": 15000,
        "stock": 8,
    },
    "keyboard": {
        "price": 2500,
        "stock": 30,
    },
}


@tool
def search_product(product_name: str) -> dict[str, Any]:
    """Look up a product by name in the demonstration catalog and return its price and stock.

    This tool searches static demonstration data only. Matches are case-insensitive.
    """
    if not isinstance(product_name, str):
        return {
            "found": False,
            "query": str(product_name),
            "error": "product_name must be a non-empty string.",
            "available_products": sorted(PRODUCTS.keys()),
        }

    normalized = product_name.strip().lower()
    if not normalized:
        return {
            "found": False,
            "query": product_name,
            "error": "product_name must not be empty.",
            "available_products": sorted(PRODUCTS.keys()),
        }

    record = PRODUCTS.get(normalized)
    if record is None:
        return {
            "found": False,
            "query": normalized,
            "message": f"Product '{normalized}' was not found in the demonstration catalog.",
            "available_products": sorted(PRODUCTS.keys()),
        }

    return {
        "found": True,
        "product": normalized,
        "price": record["price"],
        "stock": record["stock"],
        "data_source": "demonstration_catalog",
    }


KNOWLEDGE_TOOLS: tuple[BaseTool, ...] = (search_product,)
