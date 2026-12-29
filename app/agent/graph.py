"""LangGraph StateGraph factory defining the explicit agentic execution loop."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.edges import make_route_after_agent, make_route_after_tools
from app.agent.nodes import create_agent_node, create_finalize_node, create_tools_node
from app.agent.prompts import SYSTEM_PROMPT
from app.agent.state import AgentState
from app.core.config import Settings, configure_langsmith, get_settings
from app.core.llm import create_llm
from app.tools.registry import create_default_registry


def build_graph(
    llm: BaseChatModel,
    tools: Sequence[BaseTool],
    settings: Settings,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    *,
    allowed_tool_names: frozenset[str] | None = None,
    system_prompt: str = SYSTEM_PROMPT,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build and compile the explicit agentic loop using LangGraph's StateGraph.

    Lifecycle:
        START -> agent -> (tools | finalize)
        tools -> (agent | finalize)
        finalize -> END
    """
    graph = StateGraph(AgentState)

    graph.add_node(
        "agent",
        create_agent_node(llm, tools, settings, system_prompt=system_prompt),
    )
    graph.add_node(
        "tools",
        create_tools_node(tools, settings, allowed_tool_names=allowed_tool_names),
    )
    graph.add_node("finalize", create_finalize_node(settings))

    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        make_route_after_agent(settings),
        {
            "tools": "tools",
            "finalize": "finalize",
        },
    )
    graph.add_conditional_edges(
        "tools",
        make_route_after_tools(settings),
        {
            "agent": "agent",
            "finalize": "finalize",
        },
    )
    graph.add_edge("finalize", END)

    return graph.compile(checkpointer=checkpointer)


def studio_graph() -> CompiledStateGraph[Any, Any, Any, Any]:
    """Factory entry point for LangGraph Studio (`langgraph dev`).

    Intentionally compiles without a custom in-memory checkpointer because the
    LangGraph runtime manages persistence itself.
    """
    settings = get_settings()
    configure_langsmith(settings)
    llm = create_llm(settings)
    registry = create_default_registry()
    return build_graph(llm, registry.list_tools(), settings, checkpointer=None)
