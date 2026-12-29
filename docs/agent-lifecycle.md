# Agent Lifecycle

The agentic loop is implemented explicitly with LangGraph's `StateGraph` across three nodes (`agent`, `tools`, `finalize`) and two deterministic conditional edge functions.

## Graph Topology

```mermaid
flowchart TD
    START([START]) --> Agent
    Agent --> Decision{route_after_agent}
    Decision -->|Valid tool calls & budget left| Tools
    Decision -->|No tool calls| Finalize
    Decision -->|Fatal error or budget hit| Finalize
    Tools --> Check{route_after_tools}
    Check -->|Can continue| Agent
    Check -->|Limit reached or failed| Finalize
    Finalize --> END([END])
```

## State Model

`AgentState` extends `MessagesState`:

- `messages`: conversation history accumulated via LangGraph's `add_messages` reducer.
- `llm_calls`: number of LLM invocations in the **current** user turn.
- `tool_calls`: number of individual tool executions in the **current** user turn.
- `tool_rounds`: number of tool-execution batches in the **current** user turn.
- `status`: `"running" | "completed" | "limit_reached" | "failed"`.
- `termination_reason`: machine-readable reason (e.g., `final_answer`, `max_llm_calls_reached (10)`).
- `error`: sanitized user-facing error text on failure.

Per-request counters reset on every new user turn while `messages` persists within the same `thread_id`.

## Node Execution

1. **`agent` node** (`app/agent/nodes.py`):
   - Pre-checks `llm_calls < AGENT_MAX_LLM_CALLS`.
   - Prepends `SYSTEM_PROMPT` without mutating persisted message history.
   - Calls `bound_llm.ainvoke(...)` asynchronously (tools are bound once at node creation).
   - Classifies provider errors via `classify_llm_error()` without leaking secrets.
   - Increments `llm_calls` and appends the `AIMessage`.
2. **`tools` node** (`app/agent/nodes.py`):
   - Validates tool existence, permissions (`allowed_tool_names`), argument shape (`dict`), and per-call/per-round budgets.
   - Emits error `ToolMessage`s for invalid, unknown, denied, or over-budget calls (preserving every `tool_call_id`).
   - Executes approved calls through LangGraph's `ToolNode` (allowing independent calls in the batch to run concurrently).
   - Truncates oversized outputs to `AGENT_MAX_TOOL_RESULT_CHARS`.
   - Counts individual executed calls separately from tool rounds.
   - Emits custom stream events (`tool_started`, `tool_completed`, `tool_failed`).
3. **`finalize` node** (`app/agent/nodes.py`):
   - Detects any unresolved `tool_calls` on the latest `AIMessage` and appends denial `ToolMessage`s so thread history stays valid for future turns.
   - Records final `status` and `termination_reason`.
   - Appends a clear user-facing fallback `AIMessage` on failures or budget limits without duplicating an already-present final answer.

## Conditional Routing

- **`route_after_agent`**:
  1. `failed` / `limit_reached` / `error` -> `finalize`
  2. No `tool_calls` and no `invalid_tool_calls` -> `finalize`
  3. Any budget exhausted (`llm_calls`, `tool_rounds`, or `tool_calls`) -> `finalize`
  4. Otherwise -> `tools`
- **`route_after_tools`**:
  1. `failed` / `limit_reached` / `error` -> `finalize`
  2. `llm_calls >= AGENT_MAX_LLM_CALLS` -> `finalize`
  3. Otherwise -> `agent`

## Safeguards and Cancellation

- `AGENT_MAX_LLM_CALLS`, `AGENT_MAX_TOOL_CALLS`, and `AGENT_MAX_TOOL_ROUNDS` stop runaway loops deterministically.
- `AGENT_RECURSION_LIMIT` acts as a final LangGraph safety net.
- `AGENT_TIMEOUT_SECONDS` bounds wall-clock turn duration via `asyncio.wait_for` / `asyncio.timeout`.
- Cancelling a turn stops further graph steps cleanly and re-raises `CancelledError`. Note: **cancellation does not reverse external side effects** already completed by a tool.
