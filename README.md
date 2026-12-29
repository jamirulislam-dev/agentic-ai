# Agentic Loop

A modular, extensible, production-oriented AI agent framework built with **Python 3.12**, **LangChain**, and **LangGraph**.

The core execution loop is implemented **explicitly** with LangGraph's `StateGraph` (not `create_agent` and not a manual `while` loop), giving full deterministic control over tool execution, budgets, permissions, error handling, memory, and streaming.

## Architecture Overview

```mermaid
flowchart TD
    START([START]) --> Agent
    Agent --> Decision{Routing decision}
    Decision -->|Tool calls allowed| Tools
    Decision -->|Final response| Finalize
    Decision -->|Limit or failure| Finalize
    Tools --> Check{Can continue?}
    Check -->|Yes| Agent
    Check -->|No| Finalize
    Finalize --> END([END])
```

- **Explicit graph orchestration**: `app/agent/graph.py` wires `agent`, `tools`, and `finalize` nodes with typed conditional edges.
- **Provider-independent LLM adapter**: Any OpenAI-compatible endpoint (OpenAI, OpenRouter, Ollama, LM Studio, vLLM) works via `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL` without changing orchestration code.
- **Deterministic safeguards**: Independent budgets for LLM calls, individual tool calls, tool rounds, recursion limit, request timeout, and tool result size.
- **Strict DI composition root**: `app/bootstrap.py` constructs and wires every component explicitly so tests can swap in fake LLMs and mock tools cleanly.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Application runtime |
| UV | Package, virtualenv, and lockfile management |
| LangChain / LangChain Core | LLM and `@tool` abstractions |
| LangChain OpenAI | OpenAI-compatible `ChatOpenAI` adapter |
| LangGraph | Explicit `StateGraph` orchestration and `InMemorySaver` checkpointing |
| FastAPI / Uvicorn | Optional HTTP and SSE API server entry point |
| Pydantic / Pydantic Settings | Request/response validation and environment configuration |
| Python Dotenv | `.env` support |
| LangSmith | Optional tracing/observability |
| Pytest / Pytest Asyncio | Offline unit and integration tests |
| Ruff | Linting and formatting |
| Docker | Non-root runtime containerization |

## Directory Structure

```text
agentic-loop/
├── app/
│   ├── core/          # config, exceptions, logging, llm adapter factory
│   ├── agent/         # state, prompts, nodes, edges, graph, service
│   ├── tools/         # calculator, knowledge (demo), registry
│   ├── memory/        # checkpointer factory & thread config helpers
│   ├── rag/           # documented future agentic RAG extension point
│   ├── schemas/       # Pydantic request, response, discriminated event schemas
│   ├── bootstrap.py   # composition root / dependency injection
│   ├── api/           # FastAPI HTTP/SSE server adapter
│   └── main.py        # async interactive CLI
├── tests/
│   ├── unit/          # config, tools, nodes, edges
│   └── integration/   # graph loop, memory/thread isolation, streaming
├── scripts/
│   └── smoke_test.py  # opt-in real provider & tool-calling check
├── docs/              # architecture, providers, lifecycle, extending tools
├── .env.example
├── langgraph.json
├── Dockerfile
├── pyproject.toml
├── uv.lock
└── AGENTS.md
```

## Installation

Prerequisites: Python 3.12+ and [UV](https://docs.astral.sh/uv/).

```bash
uv sync --locked
```

Copy the environment template and configure your provider:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

> Never commit `.env` or API keys to version control.

## Environment Configuration

Key environment variables (see [.env.example](.env.example) for the complete list):

| Variable | Default | Description |
|---|---|---|
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `LLM_API_KEY` | *(empty)* | Required for remote providers; optional for local servers |
| `LLM_MODEL` | `gpt-4.1-mini` | Model identifier served by the endpoint |
| `LLM_TEMPERATURE` | `0` | Sampling temperature (`0.0`–`2.0`) |
| `LLM_MAX_TOKENS` | `4096` | Optional maximum completion tokens |
| `LLM_TIMEOUT` | `60` | Per-request LLM timeout in seconds |
| `LLM_MAX_RETRIES` | `2` | Bounded retries for transient errors |
| `LLM_STREAMING` | `true` | Enable token streaming from the LLM |
| `AGENT_RECURSION_LIMIT` | `30` | LangGraph safety recursion cap |
| `AGENT_MAX_LLM_CALLS` | `10` | Max LLM invocations per turn |
| `AGENT_MAX_TOOL_CALLS` | `20` | Max individual tool executions per turn |
| `AGENT_MAX_TOOL_ROUNDS` | `8` | Max tool-execution batches per turn |
| `AGENT_TIMEOUT_SECONDS` | `120` | Overall async turn timeout |
| `AGENT_MAX_TOOL_RESULT_CHARS` | `12000` | Tool output truncation ceiling |
| `MEMORY_ENABLED` | `true` | Enable LangGraph checkpointing |
| `MEMORY_BACKEND` | `inmemory` | Currently supported backend (`inmemory`) |
| `LANGSMITH_TRACING` | `false` | Enable optional LangSmith tracing |

OS environment variables always override values defined in `.env`.

### Switching Providers

Switch providers by changing only `.env` variables—no code changes required. See [docs/providers.md](docs/providers.md) for OpenAI, OpenRouter, Ollama, LM Studio, and vLLM recipes plus compatibility troubleshooting.

## HTTP/SSE API Server

Start the FastAPI server (exposes `/health/*`, `/v1/threads`, `/v1/tools`, `/v1/chat`, and `/v1/chat/stream`):

```bash
uv run python -m app.api.server
```

See [docs/api.md](docs/api.md) for endpoint details, SSE streaming examples, optional `X-API-Key` authentication, CORS configuration, and Docker usage.

## Browser Web UI

A React + Vite + TypeScript Web UI lives in `web/` and connects to the FastAPI HTTP/SSE server with live token streaming, metadata-only collapsible tool trace cards, sanitized Markdown rendering, browser-local thread history, light/dark themes, and optional `sessionStorage` `X-API-Key` auth.

```bash
cd web && npm ci && npm run build
uv run python -m app.api.server
```

Open `http://127.0.0.1:8000/`. See [docs/web-ui.md](docs/web-ui.md) for dev mode (Vite proxy), settings, security notes, and Docker usage.

## CLI Usage

Start the interactive assistant:

```bash
uv run python -m app.main
```

Built-in commands:

| Command | Action |
|---|---|
| `/help` | Show available commands |
| `/new` | Start a new thread ID (fresh conversation memory) |
| `/thread` | Print the active thread ID |
| `/exit` | Exit cleanly |

### Example Interactions

- **No tools**: *"Explain what an agentic loop is in two sentences."* -> single LLM call, direct final answer.
- **Single tool**: *"What is 145 * 24?"* -> `multiply(145, 24)` -> final answer.
- **Multi-tool / multi-step**: *"Look up laptop and keyboard prices, add them together, and multiply by 2."* -> `search_product` calls -> `add` -> `multiply` -> concise answer.
- **Graceful error handling**: *"Divide 10 by 0"* -> tool returns explicit error message -> model reports division by zero cleanly.

> **Note:** `search_product` queries a static demonstration dictionary (`laptop`, `monitor`, `keyboard`) and is not connected to a real database.

## Memory & Streaming Behaviour

- **Memory**: Powered by LangGraph's `InMemorySaver`. Conversation history persists across turns within the same `thread_id` and is strictly isolated across different threads. Per-request counters (`llm_calls`, `tool_calls`, `tool_rounds`, `status`) reset on every new user message. **In-memory history is lost on process restart.**
- **Streaming**: `AgentService.stream()` executes a single `graph.astream(..., stream_mode=["updates", "messages", "custom"])` call and emits typed Pydantic `AgentEvent` objects (`agent_started`, `model_token`, `tool_started`, `tool_completed`, `tool_failed`, `agent_completed`, `limit_reached`, `agent_failed`). Reasoning/thinking blocks are excluded, and final answers are never printed twice.
- **Cancellation**: Cancelling an in-flight turn propagates `CancelledError` cleanly. Note that cancelling a request **does not reverse external side effects** that a tool may have already performed.

## Execution Safeguards

- Budgets checked deterministically **before** executing additional LLM or tool calls.
- Individual tool calls are counted separately from tool rounds (e.g., 3 parallel tool calls in one assistant turn = 3 tool calls, 1 tool round).
- Denied, unknown, or malformed tool calls produce error `ToolMessage`s with matching `tool_call_id`s so conversation history stays valid.
- Oversized tool results are truncated to `AGENT_MAX_TOOL_RESULT_CHARS`.
- Overall turn execution is wrapped with `asyncio` timeouts and LangGraph's `recursion_limit`.

## Testing

All automated tests run offline with deterministic fake models (no paid API calls):

```bash
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

### Opt-in Real Provider Smoke Test

Verify connectivity, authentication, and structured tool calling against your configured endpoint:

```bash
uv run python scripts/smoke_test.py
```

> Running `smoke_test.py` against a hosted provider may consume paid API tokens.

## LangGraph Studio

`langgraph.json` exports `./app/agent/graph.py:studio_graph` (compiled without a custom checkpointer because the LangGraph runtime manages persistence).

```bash
uv run langgraph dev
```

## LangSmith Observability

Set these variables in `.env` to enable optional tracing:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your-langsmith-api-key
LANGSMITH_PROJECT=agentic-loop
```

> **Privacy notice:** Enabling LangSmith tracing transmits prompts, model outputs, and tool results to the configured LangSmith service. The application runs normally with tracing disabled.

## Docker

Build and run the non-root container:

```bash
docker build -t agentic-loop .
docker run --rm -it --env-file .env agentic-loop
```

### Connecting to Local Models from Docker

Inside a container, `localhost` refers to **the container itself**, not the host machine. On Docker Desktop (macOS/Windows), use `host.docker.internal`:

```env
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3:8b
```

On Linux, add `--add-host=host.docker.internal:host-gateway` to `docker run`.

## Troubleshooting

- **Missing `LLM_API_KEY`**: Remote endpoints require a non-empty key; local endpoints (`localhost`, `127.0.0.1`, `host.docker.internal`) allow omitting it.
- **Tool calls not working**: Verify the selected model and inference server support OpenAI-compatible structured tool calling using `scripts/smoke_test.py`.
- **Unsupported parameters** (`temperature`, `max_tokens`, `streaming`): Adjust `.env` values to match your model's capabilities. See [docs/providers.md](docs/providers.md).

## Known Limitations

- Memory is process-local (`InMemorySaver`) and resets on restart.
- `search_product` uses static demonstration data.
- RAG ingestion and vector retrieval are documented extension points (`app/rag/README.md`), not yet implemented.
- HTTP/SSE API authentication is currently a single shared `X-API-Key` header (no per-user/tenant thread ownership yet).

## Documentation

- [docs/api.md](docs/api.md) — FastAPI HTTP/SSE endpoints, auth, CORS, and streaming consumer guide.
- [docs/web-ui.md](docs/web-ui.md) — React + Vite browser Web UI setup, security notes, and Docker usage.
- [docs/architecture.md](docs/architecture.md) — component responsibilities, dependency direction, and composition root.
- [docs/providers.md](docs/providers.md) — OpenAI-compatible provider setup and compatibility guide.
- [docs/agent-lifecycle.md](docs/agent-lifecycle.md) — graph state transitions, routing, and termination guarantees.
- [docs/extending-tools.md](docs/extending-tools.md) — adding, validating, and registering new tools.
- [app/rag/README.md](app/rag/README.md) — planned agentic RAG architecture.

## Future Roadmap

- Persistent checkpointers (`sqlite` / `postgres`) in `app/memory/checkpointer.py`.
- Agentic RAG package (`app/rag/`) with separate embedding/vector store settings.
- Per-user/tenant auth and distributed rate limiting/locking for multi-worker API deployments.
- Human-in-the-loop approval interrupts for future side-effecting tools.
- Multi-agent supervisor/sub-agent orchestration built on the same `StateGraph` conventions.
