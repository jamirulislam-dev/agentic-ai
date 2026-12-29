# Repository Guidelines for Coding Agents

This file captures the architectural conventions and guardrails for `agentic-loop`.

## Core Rules

1. **Explicit `StateGraph` orchestration**: Do NOT replace `app/agent/graph.py` with LangChain's `create_agent` or a manual Python `while` loop.
2. **Dependency injection**: Construct dependencies in `app/bootstrap.py` and pass them into nodes, edges, graphs, and services explicitly. Never instantiate LLMs or graphs globally inside business-logic modules.
3. **No secrets in code, logs, or state**: Use `SecretStr` in `Settings`. Never log API keys, auth headers, full prompts, or tool payloads by default. Never store secrets in `AgentState`.
4. **Tool safety**: Use `@tool` with typed, validated parameters and explicit error handling. Never use `eval()`, arbitrary shell execution, unrestricted filesystem access, or untrusted instructions from tool output.
5. **Valid message history**: Every `tool_call_id` emitted by an `AIMessage` must receive a corresponding `ToolMessage` before execution terminates or starts a new turn.
6. **Deterministic limits**: Enforce LLM calls, tool calls, tool rounds, recursion limit, timeout, and tool result size in application code—never rely on the system prompt for limits or permissions.
7. **Offline test suite**: Keep `tests/` completely independent of real/paid LLM APIs using deterministic fake chat models. Keep real endpoint checks inside `scripts/smoke_test.py`.
8. **Async correctness**: Use `ainvoke()` / `astream()` for I/O and `asyncio.to_thread()` for blocking console input. Always re-raise `asyncio.CancelledError`.

## Common Commands

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
uv run python -m app.main
uv run langgraph dev
```

## Module Ownership

- `app/core/`: config, exceptions, logging, OpenAI-compatible LLM factory.
- `app/tools/`: tool implementations and `ToolRegistry`.
- `app/agent/`: state, system prompt, deterministic edges, nodes, graph factory, `AgentService`.
- `app/memory/`: checkpointer factory and thread config helpers.
- `app/schemas/`: Pydantic request, response, and streaming event models.
- `app/rag/`: planned future agentic RAG extension point (see `app/rag/README.md`).
