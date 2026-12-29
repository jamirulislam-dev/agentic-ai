"""Deterministic conditional routing functions for the agent execution graph."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from langchain_core.messages import AIMessage

from app.agent.state import AgentState
from app.core.config import Settings

AgentRoute = Literal["tools", "finalize"]
ToolsRoute = Literal["agent", "finalize"]


def get_pending_tool_calls(message: AIMessage) -> tuple[list[dict], list[dict]]:
    """Return `(valid_tool_calls, invalid_tool_calls)` declared on an AIMessage."""
    tool_calls = list(getattr(message, "tool_calls", None) or [])
    invalid_tool_calls = list(getattr(message, "invalid_tool_calls", None) or [])
    return tool_calls, invalid_tool_calls


def check_budget_limit(state: AgentState, settings: Settings) -> str | None:
    """Return a termination reason string if an execution budget is exhausted, else None."""
    if state.get("llm_calls", 0) >= settings.agent_max_llm_calls:
        return f"max_llm_calls_reached ({settings.agent_max_llm_calls})"
    if state.get("tool_rounds", 0) >= settings.agent_max_tool_rounds:
        return f"max_tool_rounds_reached ({settings.agent_max_tool_rounds})"
    if state.get("tool_calls", 0) >= settings.agent_max_tool_calls:
        return f"max_tool_calls_reached ({settings.agent_max_tool_calls})"
    return None


def route_after_agent(state: AgentState, settings: Settings) -> AgentRoute:
    """Decide whether to execute tools or finalize after the agent LLM node."""
    if state.get("status") in {"failed", "limit_reached"} or state.get("error"):
        return "finalize"

    messages = state.get("messages") or []
    if not messages:
        return "finalize"

    last = messages[-1]
    if not isinstance(last, AIMessage):
        return "finalize"

    tool_calls, invalid_tool_calls = get_pending_tool_calls(last)
    if not tool_calls and not invalid_tool_calls:
        return "finalize"

    if check_budget_limit(state, settings) is not None:
        return "finalize"

    return "tools"


def route_after_tools(state: AgentState, settings: Settings) -> ToolsRoute:
    """Decide whether to return to the agent node or finalize after tool execution."""
    if state.get("status") in {"failed", "limit_reached"} or state.get("error"):
        return "finalize"

    if state.get("llm_calls", 0) >= settings.agent_max_llm_calls:
        return "finalize"

    return "agent"


def make_route_after_agent(settings: Settings) -> Callable[[AgentState], AgentRoute]:
    """Bind application settings into the post-agent conditional edge function."""

    def _route(state: AgentState) -> AgentRoute:
        return route_after_agent(state, settings)

    return _route


def make_route_after_tools(settings: Settings) -> Callable[[AgentState], ToolsRoute]:
    """Bind application settings into the post-tools conditional edge function."""

    def _route(state: AgentState) -> ToolsRoute:
        return route_after_tools(state, settings)

    return _route
