"""Integration tests covering the full explicit StateGraph agentic loop."""

from __future__ import annotations

from langchain_core.messages import AIMessage, ToolMessage

from app.bootstrap import bootstrap_app
from app.core.config import Settings
from tests.conftest import ScriptedChatModel


async def test_no_tools_request(base_settings: Settings) -> None:
    llm = ScriptedChatModel(responses=[AIMessage(content="Hello without tools!")])
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Say hello")
    assert response.status == "completed"
    assert response.answer == "Hello without tools!"
    assert response.llm_calls == 1
    assert response.tool_calls == 0
    assert response.tool_rounds == 0


async def test_single_tool_request(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "call-1", "name": "add", "args": {"a": 17, "b": 25}}],
            ),
            lambda msgs: AIMessage(
                content=f"The sum is {[m.content for m in msgs if isinstance(m, ToolMessage)][-1]}."
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("What is 17 + 25?")
    assert response.status == "completed"
    assert "42" in response.answer
    assert response.llm_calls == 2
    assert response.tool_calls == 1
    assert response.tool_rounds == 1


async def test_multiple_tools_single_round(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "p1", "name": "search_product", "args": {"product_name": "laptop"}},
                    {"id": "p2", "name": "search_product", "args": {"product_name": "keyboard"}},
                ],
            ),
            lambda msgs: AIMessage(
                content=" | ".join(m.content for m in msgs if isinstance(m, ToolMessage))
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Compare laptop and keyboard prices")
    assert response.status == "completed"
    assert "55000" in response.answer
    assert "2500" in response.answer
    assert response.llm_calls == 2
    assert response.tool_calls == 2
    assert response.tool_rounds == 1


async def test_multiple_sequential_iterations(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "s1", "name": "search_product", "args": {"product_name": "monitor"}}
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[{"id": "s2", "name": "multiply", "args": {"a": 15000, "b": 2}}],
            ),
            AIMessage(content="Two monitors cost 30000."),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Cost of 2 monitors?")
    assert response.status == "completed"
    assert response.answer == "Two monitors cost 30000."
    assert response.llm_calls == 3
    assert response.tool_calls == 2
    assert response.tool_rounds == 2


async def test_tool_execution_failure_handled_gracefully(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "d1", "name": "divide", "args": {"a": 10, "b": 0}}],
            ),
            lambda msgs: AIMessage(
                content=f"Handled error: {[m.content for m in msgs if isinstance(m, ToolMessage)][-1]}"
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Divide 10 by 0")
    assert response.status == "completed"
    assert "Cannot divide by zero" in response.answer
    assert response.tool_calls == 1


async def test_unknown_tool_request_handled_gracefully(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "u1", "name": "hack_shell", "args": {"cmd": "ls"}}],
            ),
            lambda msgs: AIMessage(
                content=f"Observed: {[m.content for m in msgs if isinstance(m, ToolMessage)][-1]}"
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Run a shell command")
    assert response.status == "completed"
    assert "unknown tool" in response.answer.lower()
    assert response.tool_calls == 0


async def test_invalid_tool_arguments_handled_gracefully(base_settings: Settings) -> None:
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"id": "b1", "name": "add", "args": {"a": "not-a-number", "b": 2}}],
            ),
            lambda msgs: AIMessage(
                content=f"Arg error: {[m.content for m in msgs if isinstance(m, ToolMessage)][-1]}"
            ),
        ]
    )
    container = bootstrap_app(base_settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Add bad input")
    assert response.status == "completed"
    assert "failed" in response.answer.lower() or "error" in response.answer.lower()


async def test_max_llm_call_limit_stops_loop() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_max_llm_calls=2,
        agent_max_tool_calls=20,
        agent_max_tool_rounds=10,
    )
    looping_responses = [
        AIMessage(
            content="",
            tool_calls=[{"id": f"loop-{i}", "name": "add", "args": {"a": i, "b": 1}}],
        )
        for i in range(10)
    ]
    llm = ScriptedChatModel(responses=looping_responses)
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Loop forever", thread_id="limit-llm")
    assert response.status == "limit_reached"
    assert response.llm_calls == 2
    assert "max_llm_calls_reached" in (response.termination_reason or "")

    # Ensure conversation history has no unresolved tool_call_id.
    snapshot = await container.graph.aget_state({"configurable": {"thread_id": "limit-llm"}})
    msgs = snapshot.values["messages"]
    tool_msg_ids = {m.tool_call_id for m in msgs if isinstance(m, ToolMessage)}
    for msg in msgs:
        if isinstance(msg, AIMessage):
            for tc in msg.tool_calls:
                assert tc["id"] in tool_msg_ids


async def test_max_tool_call_limit_stops_batch() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_max_llm_calls=5,
        agent_max_tool_calls=2,
        agent_max_tool_rounds=5,
    )
    llm = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "m1", "name": "add", "args": {"a": 1, "b": 1}},
                    {"id": "m2", "name": "add", "args": {"a": 2, "b": 2}},
                    {"id": "m3", "name": "add", "args": {"a": 3, "b": 3}},
                ],
            )
        ]
    )
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Run three tools", thread_id="limit-tools")
    assert response.status == "limit_reached"
    assert response.tool_calls == 2
    assert response.tool_rounds == 1
    assert "max_tool_calls_reached" in (response.termination_reason or "")

    snapshot = await container.graph.aget_state({"configurable": {"thread_id": "limit-tools"}})
    msgs = snapshot.values["messages"]
    tool_msg_ids = {m.tool_call_id for m in msgs if isinstance(m, ToolMessage)}
    assert {"m1", "m2", "m3"}.issubset(tool_msg_ids)


async def test_graph_recursion_limit_enforced() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_recursion_limit=3,
        agent_max_llm_calls=50,
        agent_max_tool_calls=50,
        agent_max_tool_rounds=50,
    )
    looping_responses = [
        AIMessage(
            content="",
            tool_calls=[{"id": f"rec-{i}", "name": "add", "args": {"a": i, "b": 1}}],
        )
        for i in range(10)
    ]
    llm = ScriptedChatModel(responses=looping_responses)
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Hit recursion cap")
    assert response.status == "limit_reached"
    assert response.termination_reason == "recursion_limit_reached"


async def test_execution_timeout_enforced() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        agent_timeout_seconds=0.05,
    )
    llm = ScriptedChatModel(
        responses=[AIMessage(content="Too late")],
        delay_seconds=0.5,
    )
    container = bootstrap_app(settings, llm=llm, configure_observability=False)

    response = await container.service.invoke("Wait forever")
    assert response.status == "failed"
    assert response.termination_reason == "agent_timeout"
