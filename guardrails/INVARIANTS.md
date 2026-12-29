# Agent execution invariants

An invariant is a property that must hold over all applicable execution paths. Map each ID to actual tests and source locations after the audit. If currently absent, classify missing; changing runtime behavior requires approval where it affects a public contract.

| ID | Property | Minimum verification |
|---|---|---|
| I01 | Execution terminates or hits deterministic configured bound | fake model repeatedly requests tools; graph stops |
| I02 | LLM calls cannot exceed per-request budget | exact boundary and attempted additional invocation |
| I03 | Individual tool calls and tool rounds are counted separately | one batch of three calls, budget smaller than batch |
| I04 | Accepted tool call IDs receive exactly one matching result | success, error, denied and unknown tools |
| I05 | No unauthorized tool executes | spy on implementation with denied name/permission |
| I06 | No cross-thread conversation leakage | independent thread IDs, distinctive history |
| I07 | Counters reset per request; conversation preserved where enabled | two calls on same thread |
| I08 | Memory-disabled requests do not share history | repeat calls under disabled config |
| I09 | Tool/provider failure does not leave corrupt resumable state | injected exception and next request |
| I10 | Streaming executes one request only | spy on graph and tool calls, terminal event |
| I11 | Provider config is graph-independent | construct same graph with injected adapters |
| I12 | Secrets do not enter state/logs/events | dummy-key sentinel and captured logs/state |
| I13 | Request timeout/cancellation is bounded and reportable | controlled blocked async fake and cancellation |
| I14 | Tool outputs remain bounded by configured size | oversized result with explicit truncation marker if supported |
| I15 | Offline tests do not call external endpoints | pytest-socket default; fake model |
| I16 | Final status/reason is consistent with outcome | completed, failed, limit, timeout per actual schema |
| I17 | Retries are bounded; side-effecting tools not blindly retried | transient and permanent failure spies |
| I18 | Existing public schemas remain compatible | contract suite C01-C12 |

## Important boundary semantics
- Check budgets before execution, including all calls in a batch; document whether denied calls count toward attempted vs executed metrics.
- If the provider emits a tool call but application denies execution, preserve a valid tool-result pair if that assistant message is retained. Never invent successful tool output. Malformed calls without usable IDs must be handled with a documented failure/repair strategy.
- A normal no-tool final response at the last allowed LLM invocation is still a successful completion. Use separate tests for the model asking for a further action at a limit.
- Recursion limits count graph steps, not model calls. Test recursion independently of business counters.
- Cancellation or timeout may not undo external effects or stop arbitrary blocking synchronous code. Do not claim hard wall-clock enforcement if the implementation cannot guarantee it. Evaluate checkpoint durability and subsequent request recovery.
- Same-thread concurrent invocation semantics must be explicit (serialize, reject or support with proof); thread isolation alone does not guarantee safe concurrent writes.
- Truncation must preserve metadata/call IDs and clearly indicate incomplete content. Distinguish character budget from token budget. No accidental secret-bearing truncation logging.

## Enforcement example (adapt to actual message types)
```python
from langchain_core.messages import AIMessage, ToolMessage

def assert_resolved_calls(messages):
    pending = set()
    for msg in messages:
        if isinstance(msg, AIMessage):
            assert not pending, "unresolved tool calls before next assistant turn"
            for call in msg.tool_calls:
                assert call["id"] not in pending
                pending.add(call["id"])
        elif isinstance(msg, ToolMessage):
            assert msg.tool_call_id in pending
            pending.remove(msg.tool_call_id)
    assert not pending
```
This checks a completed conversation segment; interrupted/resumable workflows may legitimately contain pending calls, and require a separate explicitly documented state contract. Add tests for duplicate IDs within a batch and matching IDs across multiple rounds. Assert no tool actually ran beyond its budget, not merely that the counter was capped.

## Regression test mapping template
| Invariant | Test ID and path | Boundary / failure case | Baseline result | Final result |
|---|---|---|---|---|
| I02 | tests/integration/test_limits.py::test_llm_boundary | last allowed call and one more | pending audit | pending |
| I04 | tests/integration/test_tool_messages.py::test_denied_call | denied call receives error | pending audit | pending |

All rows above are proposals. Never claim verification until the test runs on the actual code.
