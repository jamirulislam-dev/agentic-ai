# Architecture

`agentic-loop` follows clean modular layering with explicit dependency injection assembled in a single composition root (`app/bootstrap.py`).

## Component Responsibilities

| Layer | Module(s) | Responsibility |
|---|---|---|
| Entry points | `app/main.py`, `app/api/`, `langgraph.json` | Interactive CLI loop, FastAPI HTTP/SSE server, and LangGraph Studio export |
| Composition root | `app/bootstrap.py` | Loads settings, configures logging/LangSmith, creates LLM/tools/checkpointer/graph/service |
| Service | `app/agent/service.py` | Request validation, IDs, timeouts, `invoke()` and `stream()` normalization |
| Schemas | `app/schemas/` | Pydantic `AgentRequest`, `AgentResponse`, and discriminated `AgentEvent` union |
| Orchestration | `app/agent/graph.py`, `nodes.py`, `edges.py`, `state.py`, `prompts.py` | Explicit LangGraph `StateGraph` loop, budget checks, tool execution wrapper, finalization |
| Tools | `app/tools/` | Read-only `@tool` implementations and `ToolRegistry` |
| Memory | `app/memory/checkpointer.py` | Checkpointer factory (`InMemorySaver`) and thread config helpers |
| Core | `app/core/` | Settings, structured logging with secret redaction, error hierarchy, `ChatOpenAI` factory |
| Security | `app/security/` | Pure stdlib prompt-injection guardrails: input sanitization, untrusted-data framing, heuristic detector, secret/canary redaction, tool policy & HITL hook seam |
| Future RAG | `app/rag/` | Documented extension point for offline ingestion and online semantic retrieval |

## Dependency Direction

```mermaid
flowchart LR
    CLI[app/main.py] --> Bootstrap[app/bootstrap.py]
    API[app/api/] --> Bootstrap
    API --> Service
    Bootstrap --> Service[app/agent/service.py]
    Bootstrap --> Graph[app/agent/graph.py]
    Bootstrap --> LLM[app/core/llm.py]
    Bootstrap --> Registry[app/tools/registry.py]
    Bootstrap --> Memory[app/memory/checkpointer.py]
    Service --> Schemas[app/schemas/]
    Service --> Graph
    Graph --> Nodes[app/agent/nodes.py]
    Graph --> Edges[app/agent/edges.py]
    Nodes --> State[app/agent/state.py]
    Nodes --> Prompts[app/agent/prompts.py]
    Nodes --> Core[app/core/]
    Nodes --> Tools[app/tools/]
    Registry --> Tools
    LLM --> Config[app/core/config.py]
    Memory --> Config
```

Key invariants:

- Orchestration modules (`nodes.py`, `edges.py`, `graph.py`) never import a concrete provider SDK or read global config directly (except the dedicated `studio_graph()` entry point).
- `AgentService` never exposes raw internal graph state to callers—only `AgentResponse` or typed `AgentEvent` objects.
- `ToolRegistry` decouples the graph from concrete tool sets, enabling restricted tool subsets and future RAG/API tools without editing graph wiring.
- Tests inject fake `BaseChatModel` instances and custom `ToolRegistry` objects through `build_graph()` or `bootstrap_app()`.

## Future Extension Seams

- **Persistent memory**: Extend `create_checkpointer()` in `app/memory/checkpointer.py` to support SQLite or PostgreSQL backends via `MEMORY_BACKEND`.
- **Agentic RAG**: Register retrieval tools implemented under `app/rag/` into `ToolRegistry` with separate embedding/vector store settings.
- **Human-in-the-loop**: Introduce LangGraph interrupts in `tools_node` (or an approval node) before side-effecting tools.
- **Multi-agent orchestration**: Compose compiled subgraphs or specialized `ToolRegistry` subsets without changing core `agent` node logic.
