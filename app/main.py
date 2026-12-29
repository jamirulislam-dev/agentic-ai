"""Interactive asynchronous CLI entry point for Agentic Loop."""

from __future__ import annotations

import asyncio
import sys

from app.agent.service import AgentService
from app.bootstrap import bootstrap_app
from app.core.exceptions import AgenticLoopError
from app.memory.checkpointer import generate_thread_id

_HELP_TEXT = """Available commands:
  /help    Show this help message
  /new     Start a new conversation thread (resets memory context)
  /thread  Display the active conversation thread ID
  /exit    Exit the CLI cleanly"""


def _print_stats(payload: dict[str, object]) -> None:
    status = payload.get("status", "unknown")
    reason = payload.get("termination_reason")
    llm_calls = payload.get("llm_calls", 0)
    tool_calls = payload.get("tool_calls", 0)
    tool_rounds = payload.get("tool_rounds", 0)
    duration_ms = payload.get("duration_ms", 0.0)
    reason_part = f" reason={reason}" if reason else ""
    print(
        f"\n[{status}{reason_part} | llm={llm_calls} tools={tool_calls} "
        f"rounds={tool_rounds} | {duration_ms} ms]"
    )


async def _handle_turn(service: AgentService, user_input: str, thread_id: str) -> None:
    """Stream one user turn to stdout without duplicating the final answer."""
    streamed_any_token = False
    need_leading_newline = False

    async for event in service.stream(user_input, thread_id=thread_id):
        if event.event_type == "model_token":
            token = str(event.payload.get("token", ""))
            if token:
                if not streamed_any_token:
                    print("Assistant: ", end="", flush=True)
                print(token, end="", flush=True)
                streamed_any_token = True
                need_leading_newline = True

        elif event.event_type == "tool_started":
            tool_name = event.payload.get("tool", "tool")
            if need_leading_newline:
                print()
                need_leading_newline = False
            print(f"  [tool:start] {tool_name}", flush=True)

        elif event.event_type == "tool_completed":
            tool_name = event.payload.get("tool", "tool")
            duration = event.payload.get("duration_ms", 0.0)
            truncated = " (truncated)" if event.payload.get("truncated") else ""
            print(f"  [tool:done]  {tool_name} ({duration} ms){truncated}", flush=True)

        elif event.event_type == "tool_failed":
            tool_name = event.payload.get("tool", "tool")
            error = event.payload.get("error", "error")
            print(f"  [tool:error] {tool_name} ({error})", flush=True)

        elif event.event_type == "agent_completed":
            answer = str(event.payload.get("answer", ""))
            if not streamed_any_token and answer:
                print(f"Assistant: {answer}")
            elif need_leading_newline:
                print()
            _print_stats(event.payload)

        elif event.event_type == "limit_reached":
            answer = str(event.payload.get("answer", ""))
            if answer:
                prefix = "\n" if need_leading_newline else ""
                print(f"{prefix}Assistant: {answer}")
            _print_stats(event.payload)

        elif event.event_type == "agent_failed":
            error = str(event.payload.get("error", "Execution failed."))
            prefix = "\n" if need_leading_newline else ""
            print(f"{prefix}Error: {error}")
            _print_stats(event.payload)


async def run_cli() -> int:
    """Bootstrap the application and run the interactive REPL."""
    try:
        container = bootstrap_app()
    except AgenticLoopError as exc:
        print(f"Startup error: {exc.user_message}", file=sys.stderr)
        return 1

    settings = container.settings
    thread_id = generate_thread_id()

    print(f"{settings.app_name} ready | model={settings.llm_model} | thread={thread_id}")
    print(f"Endpoint: {settings.llm_base_url}")
    print(
        f"Memory: {'enabled (' + settings.memory_backend + ')' if settings.memory_enabled else 'disabled'}"
    )
    print("Type /help for commands or /exit to quit.\n")

    try:
        while True:
            try:
                user_input = await asyncio.to_thread(input, "You> ")
            except (EOFError, KeyboardInterrupt):
                print("\nExiting.")
                return 0

            stripped = user_input.strip()
            if not stripped:
                continue

            if stripped == "/exit":
                print("Goodbye.")
                return 0

            if stripped == "/help":
                print(_HELP_TEXT)
                continue

            if stripped == "/thread":
                print(f"Active thread: {thread_id}")
                continue

            if stripped == "/new":
                thread_id = generate_thread_id()
                print(f"Started new thread: {thread_id}")
                continue

            try:
                await _handle_turn(container.service, stripped, thread_id)
            except asyncio.CancelledError:
                print("\nRequest cancelled.")
                raise
            except ValueError as exc:
                print(f"Invalid input: {exc}")
            print()
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nInterrupted. Exiting.")
        return 0


def main() -> None:
    """Synchronous console entry point delegating to `asyncio.run`."""
    raise SystemExit(asyncio.run(run_cli()))


if __name__ == "__main__":
    main()
