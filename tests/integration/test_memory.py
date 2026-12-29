"""Integration tests for conversation memory, counter reset, and thread isolation."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from app.bootstrap import bootstrap_app
from app.core.config import Settings
from tests.conftest import ScriptedChatModel


async def test_conversation_memory_persists_within_thread(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "add", "args": {"a": 10, "b": 5}}],
            ),
            AIMessage(content="It is 15."),
            lambda msgs: AIMessage(
                content=f"Saw {sum(isinstance(m, HumanMessage) for m in msgs)} user messages."
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    r1 = await container.service.invoke("What is 10 + 5?", thread_id="alpha")
    assert r1.llm_calls == 2
    assert r1.tool_calls == 1
    assert r1.tool_rounds == 1

    r2 = await container.service.invoke("How many messages did I send?", thread_id="alpha")
    assert r2.answer == "Saw 2 user messages."
    # Counters reset for the new turn!
    assert r2.llm_calls == 1
    assert r2.tool_calls == 0
    assert r2.tool_rounds == 0


async def test_different_threads_are_isolated(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(content="Remembered secret on thread A."),
            lambda msgs: AIMessage(
                content=f"Thread B user count={sum(isinstance(m, HumanMessage) for m in msgs)}."
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    await container.service.invoke("My favorite color is blue.", thread_id="thread-a")
    r_b = await container.service.invoke("What is my favorite color?", thread_id="thread-b")
    assert r_b.answer == "Thread B user count=1."


async def test_memory_disabled_does_not_persist_history() -> None:
    settings = Settings(_env_file=None, memory_enabled=False)  # type: ignore[call-arg]
    llm = ScriptedChatModel(
        responses=[
            AIMessage(content="First turn."),
            lambda msgs: AIMessage(
                content=f"User count={sum(isinstance(m, HumanMessage) for m in msgs)}."
            ),
        ]
    )
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    await container.service.invoke("Hello once", thread_id="same-thread")
    r2 = await container.service.invoke("Hello twice", thread_id="same-thread")
    assert r2.answer == "User count=1."
