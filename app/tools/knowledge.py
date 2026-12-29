"""Simulated read-only product lookup tool.

NOTE: `PRODUCTS` contains static demonstration data only and does not connect
to a real inventory or product database.
"""

from __future__ import annotations

from typing import Any

from langchain_core.tools import BaseTool, tool

from app.security.sanitizer import sanitize_untrusted_label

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
            "query": sanitize_untrusted_label(product_name, max_chars=80, fallback=""),
            "error": "product_name must be a non-empty string.",
            "available_products": sorted(PRODUCTS.keys()),
        }

    normalized = sanitize_untrusted_label(product_name, max_chars=80, fallback="").lower()
    if not normalized:
        return {
            "found": False,
            "query": "",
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
