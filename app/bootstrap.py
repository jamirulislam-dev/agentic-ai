"""Application composition root assembling dependencies explicitly."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.state import CompiledStateGraph

from app.agent.graph import build_graph, build_security_policy
from app.agent.service import AgentService
from app.core.config import Settings, configure_langsmith, get_settings
from app.core.llm import create_llm
from app.core.logging import configure_logging
from app.memory.checkpointer import create_checkpointer
from app.security.policy import SecurityPolicy
from app.tools.registry import ToolRegistry, create_default_registry


@dataclass(frozen=True, slots=True)
class ApplicationContainer:
    """Wired application components created by `bootstrap_app()`."""

    settings: Settings
    llm: BaseChatModel
    tool_registry: ToolRegistry
    checkpointer: BaseCheckpointSaver[Any] | None
    graph: CompiledStateGraph[Any, Any, Any, Any]
    service: AgentService
    security_policy: SecurityPolicy | None = None


def bootstrap_app(
    settings: Settings | None = None,
    *,
    llm: BaseChatModel | None = None,
    tool_registry: ToolRegistry | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    use_default_checkpointer: bool = True,
    configure_observability: bool = True,
    allowed_tool_names: frozenset[str] | None = None,
    security_policy: SecurityPolicy | None = None,
) -> ApplicationContainer:
    """Initialize settings, logging, LLM, tools, checkpointer, graph, and service.

    Optional overrides allow automated tests to inject fake models and mock tools
    without making external network calls.
    """
    resolved_settings = settings or get_settings()
    configure_logging(
        resolved_settings.log_level,
        secrets=resolved_settings.secret_values(),
    )
    if configure_observability:
        configure_langsmith(resolved_settings)

    resolved_llm = llm if llm is not None else create_llm(resolved_settings)
    resolved_registry = tool_registry if tool_registry is not None else create_default_registry()
    resolved_tools = resolved_registry.list_tools()
    resolved_policy = security_policy or build_security_policy(
        resolved_settings,
        registered_tool_names=[tool.name for tool in resolved_tools],
        explicit_allowed_tool_names=allowed_tool_names,
    )
    resolved_checkpointer = (
        checkpointer
        if checkpointer is not None
        else (create_checkpointer(resolved_settings) if use_default_checkpointer else None)
    )
    graph = build_graph(
        resolved_llm,
        resolved_tools,
        resolved_settings,
        checkpointer=resolved_checkpointer,
        allowed_tool_names=allowed_tool_names,
        security_policy=resolved_policy,
    )
    service = AgentService(graph, resolved_settings, security_policy=resolved_policy)

    return ApplicationContainer(
        settings=resolved_settings,
        llm=resolved_llm,
        tool_registry=resolved_registry,
        checkpointer=resolved_checkpointer,
        graph=graph,
        service=service,
        security_policy=resolved_policy,
    )
