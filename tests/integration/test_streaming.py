"""Integration tests for asynchronous structured streaming events."""

from __future__ import annotations

import asyncio

import pytest
from langchain_core.messages import AIMessage

from app.bootstrap import bootstrap_app
from app.core.config import Settings
from tests.conftest import ScriptedChatModel


async def test_stream_emits_typed_events_without_duplicate_tokens(
    base_settings: Settings,
) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "s1", "name": "add", "args": {"a": 2, "b": 3}}],
            ),
            AIMessage(content="Result is 5."),
        ],
        stream_chunk_size=4,
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    events = [event async for event in container.service.stream("Add 2 and 3", thread_id="st-1")]
    event_types = [e.event_type for e in events]

    assert event_types[0] == "agent_started"
    assert "tool_started" in event_types
    assert "tool_completed" in event_types
    assert "model_token" in event_types
    assert event_types[-1] == "agent_completed"

    streamed_text = "".join(
        str(e.payload.get("token", "")) for e in events if e.event_type == "model_token"
    )
    assert streamed_text == "Result is 5."
    final = events[-1]
    assert final.payload["answer"] == "Result is 5."
    assert final.payload["llm_calls"] == 2
    assert final.payload["tool_calls"] == 1
    assert final.payload["tool_rounds"] == 1


async def test_stream_limit_reached_event() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_max_llm_calls=1,
    )
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "l1", "name": "add", "args": {"a": 1, "b": 2}}],
            )
        ]
    )
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    events = [event async for event in container.service.stream("Loop once")]
    assert events[0].event_type == "agent_started"
    assert events[-1].event_type == "limit_reached"


async def test_stream_timeout_emits_failed_event() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_timeout_seconds=0.05,
    )
    llm = ScriptedChatModel(responses=[AIMessage(content="Slow")], delay_seconds=0.5)
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    events = [event async for event in container.service.stream("Slow turn")]
    assert events[-1].event_type == "agent_failed"
    assert events[-1].payload["termination_reason"] == "agent_timeout"


async def test_stream_cancellation_propagates(base_settings: Settings) -> None:
    llm = ScriptedChatModel(responses=[AIMessage(content="Delayed")], delay_seconds=5.0)
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    async def consume() -> None:
        async for _ in container.service.stream("Cancel me"):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
