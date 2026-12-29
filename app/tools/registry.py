"""Central tool registry supporting explicit injection and restricted subsets."""

from __future__ import annotations

from collections.abc import Iterable

from langchain_core.tools import BaseTool

from app.core.exceptions import ToolRegistrationError
from app.tools.calculator import CALCULATOR_TOOLS
from app.tools.knowledge import KNOWLEDGE_TOOLS


class ToolRegistry:
    """In-memory registry for LangChain tools keyed by unique tool name."""

    def __init__(self, tools: Iterable[BaseTool] = ()) -> None:
        self._tools: dict[str, BaseTool] = {}
        self.register_many(tools)

    def register(self, tool: BaseTool) -> None:
        """Register a single tool, rejecting empty or duplicate names."""
        name = getattr(tool, "name", None)
        if not isinstance(name, str) or not name.strip():
            raise ToolRegistrationError("Tool must define a non-empty string name.")
        normalized = name.strip()
        if normalized in self._tools:
            raise ToolRegistrationError(f"Tool '{normalized}' is already registered.")
        self._tools[normalized] = tool

    def register_many(self, tools: Iterable[BaseTool]) -> None:
        """Register multiple tools in order."""
        for tool in tools:
            self.register(tool)

    def has(self, name: str) -> bool:
        """Return True when a tool with the given name is registered."""
        return name in self._tools

    def get(self, name: str) -> BaseTool:
        """Return a registered tool by exact name or raise KeyError."""
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' is not registered.")
        return self._tools[name]

    def list_tools(self) -> list[BaseTool]:
        """Return all registered tools in registration order."""
        return list(self._tools.values())

    def names(self) -> tuple[str, ...]:
        """Return the names of all registered tools in registration order."""
        return tuple(self._tools.keys())

    def subset(self, names: Iterable[str]) -> ToolRegistry:
        """Return a new ToolRegistry containing only the requested registered tools.

        Raises:
            KeyError: If any requested tool name is not present in this registry.
        """
        selected = [self.get(name) for name in names]
        return ToolRegistry(selected)

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self._tools


def create_default_registry() -> ToolRegistry:
    """Create a ToolRegistry populated with the default demonstration tools."""
    return ToolRegistry((*CALCULATOR_TOOLS, *KNOWLEDGE_TOOLS))
