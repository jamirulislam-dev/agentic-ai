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
from app.core.exceptions import ConfigurationError
from app.core.llm import create_llm
from app.security.policy import SecurityPolicy, resolve_effective_allowed_tools
from app.tools.registry import create_default_registry


def build_security_policy(
    settings: Settings,
    *,
    registered_tool_names: Sequence[str] = (),
    explicit_allowed_tool_names: frozenset[str] | None = None,
) -> SecurityPolicy:
    """Build an immutable `SecurityPolicy` from validated application settings.

    Raises:
        ConfigurationError: If `SECURITY_ALLOWED_TOOLS` references unknown tool names.
    """
    configured_allowed = (
        frozenset(settings.security_allowed_tools)
        if settings.security_allowed_tools is not None
        else None
    )
    effective_allowed, unknown = resolve_effective_allowed_tools(
        registered_tool_names,
        configured_allowed,
        explicit_allowed_tool_names,
    )
    if unknown and registered_tool_names:
        raise ConfigurationError(
            f"SECURITY_ALLOWED_TOOLS contains unknown tool names: {', '.join(unknown)}.",
            user_message=(
                f"Invalid SECURITY_ALLOWED_TOOLS configuration: unknown tool(s) "
                f"{', '.join(unknown)}."
            ),
        )
    return SecurityPolicy(
        input_sanitization=settings.security_input_sanitization,
        frame_tool_outputs=settings.security_frame_tool_outputs,
        injection_detection_mode=settings.security_injection_detection_mode,
        redact_output_secrets=settings.security_redact_output_secrets,
        max_identical_tool_calls=settings.security_max_identical_tool_calls,
        max_tool_arg_string_chars=settings.security_max_tool_arg_string_chars,
        allowed_tools=effective_allowed,
        canary_enabled=settings.security_canary_enabled,
        secrets=settings.secret_values(),
    )


def build_graph(
    llm: BaseChatModel,
    tools: Sequence[BaseTool],
    settings: Settings,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    *,
    allowed_tool_names: frozenset[str] | None = None,
    system_prompt: str = SYSTEM_PROMPT,
    security_policy: SecurityPolicy | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Build and compile the explicit agentic loop using LangGraph's StateGraph.

    Lifecycle:
        START -> agent -> (tools | finalize)
        tools -> (agent | finalize)
        finalize -> END
    """
    tool_list = list(tools)
    resolved_policy = security_policy or build_security_policy(
        settings,
        registered_tool_names=[tool.name for tool in tool_list],
        explicit_allowed_tool_names=allowed_tool_names,
    )
    effective_allowed = (
        resolved_policy.allowed_tools
        if allowed_tool_names is None
        else (
            allowed_tool_names
            if resolved_policy.allowed_tools is None
            else resolved_policy.allowed_tools & allowed_tool_names
        )
    )

    graph = StateGraph(AgentState)

    graph.add_node(
        "agent",
        create_agent_node(
            llm,
            tool_list,
            settings,
            system_prompt=system_prompt,
            security_policy=resolved_policy,
        ),
    )
    graph.add_node(
        "tools",
        create_tools_node(
            tool_list,
            settings,
            allowed_tool_names=effective_allowed,
            security_policy=resolved_policy,
        ),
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
    tools = registry.list_tools()
    policy = build_security_policy(
        settings,
        registered_tool_names=[tool.name for tool in tools],
    )
    return build_graph(
        llm,
        tools,
        settings,
        checkpointer=None,
        security_policy=policy,
    )
