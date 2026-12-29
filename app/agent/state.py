"""LangGraph state schema separating conversation messages from per-request metadata."""

from __future__ import annotations

from typing import Any, Literal, NotRequired

from langchain_core.messages import HumanMessage
from langgraph.graph import MessagesState

ExecutionStatus = Literal["running", "completed", "limit_reached", "failed"]


class AgentState(MessagesState):
    """State passed through the agent execution graph.

    Conversation messages are inherited from `MessagesState` and accumulated via
    LangGraph's `add_messages` reducer. Execution counters and terminal status
    are reset at the start of every new user request.
    """

    llm_calls: int
    tool_calls: int
    tool_rounds: int
    status: ExecutionStatus
    termination_reason: str | None
    error: str | None
    tool_call_counts: NotRequired[dict[str, int]]
    security_canary: NotRequired[str | None]


def initial_turn_state(
    user_message: str,
    *,
    security_canary: str | None = None,
) -> dict[str, Any]:
    """Create the initial partial state update for a new user turn."""
    return {
        "messages": [HumanMessage(content=user_message)],
        "llm_calls": 0,
        "tool_calls": 0,
        "tool_rounds": 0,
        "status": "running",
        "termination_reason": None,
        "error": None,
        "tool_call_counts": {},
        "security_canary": security_canary,
    }
