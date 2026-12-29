"""Unit tests for deterministic conditional routing edges."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from app.agent.edges import route_after_agent, route_after_tools
from app.core.config import Settings


def test_route_after_agent_final_answer(base_settings: Settings) -> None:
    state = {
        "messages": [AIMessage(content="Done.")],
        "llm_calls": 1,
        "tool_calls": 0,
        "tool_rounds": 0,
        "status": "running",
        "termination_reason": None,
        "error": None,
    }
    assert route_after_agent(state, base_settings) == "finalize"


def test_route_after_agent_to_tools(base_settings: Settings) -> None:
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"id": "t1", "name": "add", "args": {"a": 1, "b": 2}}],
            )
        ],
        "llm_calls": 1,
        "tool_calls": 0,
        "tool_rounds": 0,
        "status": "running",
        "termination_reason": None,
        "error": None,
    }
    assert route_after_agent(state, base_settings) == "tools"


def test_route_after_agent_budget_exhausted_routes_to_finalize() -> None:
    settings = Settings(_env_file=None, agent_max_llm_calls=2)  # type: ignore[call-arg]
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[{"id": "t1", "name": "add", "args": {"a": 1, "b": 2}}],
            )
        ],
        "llm_calls": 2,
        "tool_calls": 0,
        "tool_rounds": 0,
        "status": "running",
        "termination_reason": None,
        "error": None,
    }
    assert route_after_agent(state, settings) == "finalize"


def test_route_after_agent_fatal_error_routes_to_finalize(base_settings: Settings) -> None:
    state = {
        "messages": [HumanMessage(content="hi")],
        "llm_calls": 1,
        "tool_calls": 0,
        "tool_rounds": 0,
        "status": "failed",
        "termination_reason": "llm_timeout",
        "error": "Timed out",
    }
    assert route_after_agent(state, base_settings) == "finalize"


def test_route_after_tools_respects_status_and_llm_budget() -> None:
    settings = Settings(_env_file=None, agent_max_llm_calls=3)  # type: ignore[call-arg]
    assert (
        route_after_tools(
            {
                "messages": [],
                "llm_calls": 1,
                "tool_calls": 1,
                "tool_rounds": 1,
                "status": "running",
                "termination_reason": None,
                "error": None,
            },
            settings,
        )
        == "agent"
    )
    assert (
        route_after_tools(
            {
                "messages": [],
                "llm_calls": 3,
                "tool_calls": 1,
                "tool_rounds": 1,
                "status": "running",
                "termination_reason": None,
                "error": None,
            },
            settings,
        )
        == "finalize"
    )
    assert (
        route_after_tools(
            {
                "messages": [],
                "llm_calls": 1,
                "tool_calls": 2,
                "tool_rounds": 1,
                "status": "limit_reached",
                "termination_reason": "max_tool_calls_reached",
                "error": None,
            },
            settings,
        )
        == "finalize"
    )
