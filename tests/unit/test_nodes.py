"""Unit tests for agent nodes, truncation, budget enforcement, and finalization."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from app.agent.nodes import (
    create_agent_node,
    create_finalize_node,
    create_tools_node,
    truncate_tool_content,
)
from app.core.config import Settings
from app.tools.calculator import add
from tests.conftest import ScriptedChatModel


def test_truncate_tool_content_bounds_output() -> None:
    short, truncated_short = truncate_tool_content("hello", 50)
    assert short == "hello"
    assert truncated_short is False

    long_text = "x" * 200
    bounded, truncated_long = truncate_tool_content(long_text, 100)
    assert truncated_long is True
    assert len(bounded) <= 100
    assert "truncated" in bounded


async def test_agent_node_increments_llm_calls_and_binds_tools(
    base_settings: Settings,
) -> None:
    llm = ScriptedChatModel(responses=[AIMessage(content="Hi there!")])
    node = create_agent_node(llm, [add], base_settings)

    update = await node(
        {
            "messages": [HumanMessage(content="Hello")],
            "llm_calls": 0,
            "tool_calls": 0,
            "tool_rounds": 0,
            "status": "running",
            "termination_reason": None,
            "error": None,
        }
    )
    assert update["llm_calls"] == 1
    assert update["messages"][0].content == "Hi there!"
    assert [t.name for t in llm.bound_tools] == ["add"]


async def test_tools_node_counts_calls_and_rounds_separately(
    base_settings: Settings,
) -> None:
    node = create_tools_node([add], base_settings)
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "c1", "name": "add", "args": {"a": 1, "b": 2}},
                    {"id": "c2", "name": "add", "args": {"a": 3, "b": 4}},
                    {"id": "c3", "name": "add", "args": {"a": 5, "b": 6}},
                ],
            )
        ],
        "llm_calls": 1,
        "tool_calls": 0,
        "tool_rounds": 0,
        "status": "running",
        "termination_reason": None,
        "error": None,
    }
    update = await node(state)
    assert update["tool_calls"] == 3
    assert update["tool_rounds"] == 1
    assert update["status"] == "running"
    assert len(update["messages"]) == 3
    contents_by_id = {m.tool_call_id: m.content for m in update["messages"]}
    assert contents_by_id == {"c1": "3.0", "c2": "7.0", "c3": "11.0"}


async def test_tools_node_truncates_oversized_result() -> None:
    @tool
    def big_output() -> str:
        """Return oversized output."""
        return "A" * 500

    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_max_tool_result_chars=120,
    )
    node = create_tools_node([big_output], settings)
    update = await node(
        {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "big1", "name": "big_output", "args": {}}],
                )
            ],
            "llm_calls": 1,
            "tool_calls": 0,
            "tool_rounds": 0,
            "status": "running",
            "termination_reason": None,
            "error": None,
        }
    )
    msg = update["messages"][0]
    assert isinstance(msg, ToolMessage)
    assert len(msg.content) <= 120
    assert "truncated" in msg.content


async def test_tools_node_enforces_budget_and_permissions() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_max_tool_calls=1,
    )
    node = create_tools_node([add], settings, allowed_tool_names=frozenset())
    update = await node(
        {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "p1", "name": "add", "args": {"a": 1, "b": 1}}],
                )
            ],
            "llm_calls": 1,
            "tool_calls": 0,
            "tool_rounds": 0,
            "status": "running",
            "termination_reason": None,
            "error": None,
        }
    )
    assert update["tool_calls"] == 0
    msg = update["messages"][0]
    assert msg.tool_call_id == "p1"
    assert "not permitted" in msg.content


async def test_finalize_node_resolves_dangling_tool_calls() -> None:
    settings = Settings(_env_file=None, agent_max_llm_calls=1)  # type: ignore[call-arg]
    node = create_finalize_node(settings)
    update = await node(
        {
            "messages": [
                HumanMessage(content="Calculate"),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "orphan-1", "name": "add", "args": {"a": 1, "b": 2}}],
                ),
            ],
            "llm_calls": 1,
            "tool_calls": 0,
            "tool_rounds": 0,
            "status": "running",
            "termination_reason": None,
            "error": None,
        }
    )
    assert update["status"] == "limit_reached"
    assert any(
        isinstance(m, ToolMessage) and m.tool_call_id == "orphan-1" for m in update["messages"]
    )
    assert isinstance(update["messages"][-1], AIMessage)
