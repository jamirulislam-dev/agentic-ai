# Regression and agent testing strategy

## 1. Test tiers

| Tier | Scope | Network | When |
|---|---|---|---|
| Unit | config, calculator, registry, routing, validation | blocked | each change |
| Integration | real graph, service, checkpointer, actual tools + scripted fake model | blocked | full gate |
| Contract | public schemas, tools, provider options, event layouts | blocked | full gate |
| Regression | previously reproduced bugs at appropriate tier | blocked | full gate |
| E2E | CLI/service through actual graph with fake adapter | blocked | full gate |
| Live smoke | configured endpoint and tool support | explicitly allowed | manual |
| Evaluations | real LLM quality/tool choice, future RAG | opt-in | separate scheduled/manual |

Reuse existing tests and fixtures; do not move them unless necessary. Suggested folders tests/{unit,integration,contract,regression,e2e}, fixtures and conftest.py. Keep live tests in a separate directory or marked live with explicit selection. Standard gate never requires API keys.

## 2. Deterministic fake model (illustrative)

Use the actual compiled graph, real tool registry and actual service. Inject a scripted model, not a mocked graph. Verify from repository whether model binding requires BaseChatModel, Runnable, or a protocol. Example for an injected async duck-typed model; if real nodes depend on LangChain callbacks/streaming, implement a version-compatible BaseChatModel fake or use a suitable existing test model with explicit tool binding. This basic fake does not simulate token streaming.

```python
from collections import deque
from typing import Any

from langchain_core.messages import AIMessage

class ScriptedModel:
    def __init__(self, replies: list[AIMessage]):
        self.replies = deque(replies)
        self.inputs: list[list[Any]] = []

    def bind_tools(self, tools, **kwargs):
        self.tools = list(tools)
        return self

    async def ainvoke(self, messages, **kwargs):
        self.inputs.append(list(messages))
        if not self.replies:
            raise AssertionError("Unexpected extra model invocation")
        return self.replies.popleft()
```

Construct a scripted tool call and a reply:

```python
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

model = ScriptedModel([
    AIMessage(content="", tool_calls=[
        {"name": "multiply", "args": {"a": 10, "b": 5},
         "id": "call-1", "type": "tool_call"}
    ]),
    AIMessage(content="50"),
])

# Adapt these three fixture-dependent lines to actual repository signature.
graph = build_graph(model=model, tools=registered_tools, settings=test_settings)
result = await graph.ainvoke(
    {"messages": [HumanMessage(content="Multiply 10 by 5")],
     "llm_calls": 0, "tool_calls": 0, "tool_rounds": 0},
    config={"recursion_limit": 30},
)

assert len(model.inputs) == 2
assert result["llm_calls"] == 2
assert result["tool_calls"] == 1
tools = [m for m in result["messages"] if isinstance(m, ToolMessage)]
assert len(tools) == 1
assert tools[0].tool_call_id == "call-1"
assert float(tools[0].content) == 50
assert any(isinstance(m, ToolMessage) for m in model.inputs[1])
assert result["messages"][-1].content == "50"
```

Use pytest async test functions and fixtures; import build_graph from actual module. The example is a test pattern, not a standalone runnable test. Adapt state fields and normalized result representation to existing contract. For multi-step tests use successive AIMessage calls and assert intermediate results reached the next model call. Make scripted replies fresh for each test. Do not falsely use a static "50" final answer as proof of arithmetic: inspect the actual tool output and counters. For streaming use a callback-capable fake emitting chunks and tool-call deltas appropriate to the installed LangChain version, plus instrumentation that asserts actual execution count.

## 3. Minimum test matrix

| Test | Scenario | Evidence |
|---|---|---|
| T01 | direct final reply | one model call; zero tools |
| T02 | one calculator tool | call ID, actual result, second model call |
| T03 | multiple parallel independent calls | every ID/result, count vs rounds |
| T04 | sequential tool chain | second action consumes previous result |
| T05 | divide by zero / unknown product | documented error and recoverability |
| T06 | unknown tool / malformed args | no unauthorized side effect; valid history |
| T07 | LLM cap | no invocation beyond limit; success at exact boundary |
| T08 | tool budget | batch at and above cap; no excess execution |
| T09 | tool round cap | no excess rounds |
| T10 | recursion bound | catches actual graph error with approved mapping |
| T11 | timeout/cancel | controlled async wait, terminal state, cleanup |
| T12 | memory continuity | earlier distinct message observed by model |
| T13 | thread isolation | other thread never sees sentinel |
| T14 | reset/disabled memory | fresh conversation and reset counters |
| T15 | streaming | event contract, one graph run, one terminal event |
| T16 | early termination | call/result consistency and next request validity |
| T17 | credentials | dummy secret absent from state/log/events |
| T18 | provider settings | exact adapter arguments for each endpoint |
| T19 | result size | actual bounded output and metadata |
| T20 | denied permissions | execution spy stays at zero |
| T21 | config precedence | env over temporary .env; defaults preserved |
| T22 | CLI startup/reset/exit | scripted input with fake adapter |
| T23 | provider errors | sanitized authentication/rate/connection errors; bounded retry |
| T24 | public contracts | fields, types, requiredness, events, tool schemas |
| T25 | unauthorized network | socket denial demonstrated |

## 4. Test hygiene and offline isolation

Use pytest fixtures with fresh checkpointers, model instances, thread IDs, settings and temporary directories; monkeypatch env vars with dummy values and clear cached settings between cases. Disable LangSmith tracing in offline tests, including environment inherited from developer machines. Do not read real .env. No nondeterministic sleeps for timeouts: use asyncio.Event with a controlled timeout and reasonable margin. Prefer monkeypatch/spy on transport construction, not graph execution. Tests should assert observable behavior rather than private implementation details.

Install pytest-socket and use --disable-socket --allow-unix-socket for offline tests (the latter allows local asyncio event loop socket pairs on supported platforms). Validate on supported OS; any required localhost transport integration belongs in a narrowly authorized dedicated suite. A plugin cannot prevent all subprocess traffic; do not spawn network processes. Use CI network controls if feasible.

## 5. Red/green bug workflow

1. Capture reproducible user input and expected behavior; remove sensitive data.
2. Add smallest regression test; record actual failing command/output and reason.
3. Implement narrow fix, rerun focused test.
4. Run related suite, then complete gate; keep regression test indefinitely.
5. If failure cannot be reproduced, record that and write a characterization test instead. Do not modify assertions just to match new output.

## 6. Coverage and live evaluations

Measure branch coverage, not merely line coverage. Proposed floor 80% overall once the baseline supports it; critical graph routing, budgets and tools aim at 90–95% with meaningful assertions. Start no lower than approved measured floor; if below target, create explicit staged ratchet. No broad excludes, unreachable-code tricks or coverage token tests. Report change coverage and weak critical branches separately.

Run live smoke separately under explicit authorization with dummy non-sensitive prompts; verify connectivity, structured tool call, execute harmless calculator, send tool result, final response. Do not write API keys or raw provider payloads to logs. Tests marked live must be excluded by default. A smoke result is model+endpoint+version specific, not proof of every provider.

Example evaluation dataset JSONL (future, separate from unit suite):
```json
{"id":"calc-001","input":"What is the cost of 3 laptops?","expected_numeric_answer":165000,"allowed_tools":["search_product","multiply"],"max_tool_calls":5}
{"id":"unknown-001","input":"What is the price of an unknown product?","expected_behavior":"acknowledge missing data","max_tool_calls":4}
```

Use semantic/numeric checks, tool arguments, permissible sequences and budget thresholds, not exact prose. Record model/provider, parameters, dataset version, latency/cost and pass criteria. Avoid mandatory paid CI. For future RAG add source correctness, retrieval relevance, unsupported claims and injection-resistance evals.

## 7. Acceptance
All applicable T01–T25 mapped to actual tests, no credential requirement, no unexplained skipped mandatory tests, verified red/green for any repaired defects, and full offline gate passing. Report unverified live provider capabilities separately.
