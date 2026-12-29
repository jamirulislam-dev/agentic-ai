"""Opt-in provider connectivity and structured tool-calling smoke test.

WARNING: Running this script against a hosted LLM provider may consume paid API tokens.
Never prints API keys or raw authorization headers.

Usage:
    uv run python scripts/smoke_test.py
"""

from __future__ import annotations

import asyncio
import sys

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.core.config import configure_langsmith, get_settings
from app.core.exceptions import AgenticLoopError, classify_llm_error
from app.core.llm import create_llm
from app.core.logging import configure_logging
from app.tools.calculator import add


async def run_smoke_test() -> int:
    """Verify endpoint connectivity, basic invocation, and structured tool calling."""
    try:
        settings = get_settings()
        configure_logging(settings.log_level, secrets=settings.secret_values())
        configure_langsmith(settings)
        llm = create_llm(settings)
    except AgenticLoopError as exc:
        print(f"[FAIL] Configuration: {exc.user_message}", file=sys.stderr)
        return 1

    print("=== Agentic Loop Provider Smoke Test ===")
    print(f"Base URL : {settings.llm_base_url}")
    print(f"Model    : {settings.llm_model}")
    print(f"Local    : {settings.is_local_llm_endpoint()}")
    print(f"API Key  : {'configured' if settings.has_api_key() else 'not set (local placeholder)'}")
    print()

    # Step 1: Simple connectivity & authentication check.
    try:
        basic_reply = await llm.ainvoke([HumanMessage(content="Reply with the single word: OK")])
        basic_text = str(basic_reply.content).strip()
        print(f"[PASS] Basic invocation: {basic_text[:80]!r}")
    except Exception as exc:
        classified = classify_llm_error(exc)
        print(f"[FAIL] Basic invocation ({classified.category}): {classified.user_message}")
        return 1

    # Step 2: Structured tool-calling round trip using harmless calculator tool.
    bound_llm = llm.bind_tools([add])
    prompt = [
        HumanMessage(
            content="Use the `add` tool to compute 17 + 25. Do not calculate it without calling the tool."
        )
    ]

    try:
        tool_decision = await bound_llm.ainvoke(prompt)
    except Exception as exc:
        classified = classify_llm_error(exc)
        print(f"[FAIL] Tool-call request ({classified.category}): {classified.user_message}")
        return 1

    if not isinstance(tool_decision, AIMessage) or not tool_decision.tool_calls:
        print("[FAIL] Structured tool calling: model did not return any structured tool_calls.")
        return 1

    tc = tool_decision.tool_calls[0]
    if tc.get("name") != "add":
        print(f"[FAIL] Structured tool calling: expected tool 'add', got '{tc.get('name')}'.")
        return 1

    try:
        tool_result = add.invoke(tc["args"])
    except Exception as exc:
        print(f"[FAIL] Local tool execution failed: {type(exc).__name__}: {exc}")
        return 1

    print(f"[PASS] Tool call emitted: name=add args={tc['args']} -> result={tool_result}")

    # Step 3: Return tool result and verify final response generation.
    follow_up = [
        *prompt,
        tool_decision,
        ToolMessage(
            content=str(tool_result),
            tool_call_id=tc["id"],
            name="add",
        ),
    ]
    try:
        final_reply = await bound_llm.ainvoke(follow_up)
        final_text = str(final_reply.content).strip()
    except Exception as exc:
        classified = classify_llm_error(exc)
        print(f"[FAIL] Final response ({classified.category}): {classified.user_message}")
        return 1

    contains_42 = "42" in final_text
    status = "PASS" if contains_42 else "WARN"
    print(f"[{status}] Final response: {final_text[:160]!r}")
    if not contains_42:
        print("       Expected final answer to mention '42'.")
        return 1

    print("\nSmoke test PASSED: endpoint supports authentication and structured tool calling.")
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(run_smoke_test()))


if __name__ == "__main__":
    main()
