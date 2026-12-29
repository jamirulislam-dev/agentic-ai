# Public compatibility contracts

These are candidate contracts from the original project brief, not assertions about the unseen implementation. The audit must confirm actual names, types and behavior. Establish a versioned contract inventory (ID, symbol, actual behavior, owner, test, evidence); freeze current supported behavior before implementing guardrails.

## Contract register

| ID | Surface | Expected protection |
|---|---|---|
| C01 | AgentService.invoke | input, async return, empty input validation, thread ID semantics |
| C02 | AgentResponse | request_id, thread_id, answer, status, termination_reason, llm_calls, tool_calls, tool_rounds, duration_ms (actual type/defaults from repo) |
| C03 | streaming | event names, payload types, ordering, terminal event, no double graph run |
| C04 | graph | StateGraph routing, normal completion, errors, bounds |
| C05 | config | environment names, defaults, precedence, validation and secret handling |
| C06 | provider adapter | base URL, model identifier, API key, optional request parameters/headers |
| C07 | tools | name, schema, argument validation, output/error form and call IDs |
| C08 | memory | per-thread continuity, counter reset, disabled mode and reset behavior |
| C09 | CLI | startup, help, new/thread/exit commands if implemented, exit code |
| C10 | logging/tracing | disabled tracing by default if current contract, no API secrets |
| C11 | Studio/Docker | supported export and startup paths; environment overrides |
| C12 | persisted state | existing state keys/reducers/checkpoint compatibility if supported |

## Provider contract matrix

| Endpoint example | Model example | Auth expectations |
|---|---|---|
| https://api.openai.com/v1 | gpt-4.1-mini | real key for hosted requests |
| https://openrouter.ai/api/v1 | openai/gpt-4.1-mini | real key; optional OpenRouter headers only here |
| http://localhost:11434/v1 | locally installed tool-capable model | local auth policy or placeholder |
| http://localhost:1234/v1 | loaded model ID | local auth policy |
| http://localhost:8000/v1 | served model name | local auth policy |
| http://localhost:8080/v1 | auto (example custom deployment) | deployment-specific auth |

Preserve LLM_BASE_URL, LLM_API_KEY, LLM_MODEL and existing settings. No mandatory cloud credentials for an explicitly configured unauthenticated local endpoint. No fallback of cloud key to arbitrary endpoint. No forced replacement of custom model identifiers. Validate or preserve existing URL handling; do not silently switch API path. Tool calling and streaming compatibility are model/server dependent; do not claim universal support. Use opt-in smoke tests for actual provider behavior.

Test .env vs environment precedence with temporary files and dummy keys, not real user .env. Spy on the adapter constructor or local mock transport; verify base URL, model, auth and headers without sending network traffic. Check temperature/token limit/streaming flags according to actual supported settings. Check failure when required keys are absent and that secret values do not appear in repr/logs.

## Contract test examples

Adapt imports and asserted properties to inspected code; this example alone is insufficient.

```python
from app.schemas.response import AgentResponse

def test_response_required_fields_remain_available():
    fields = AgentResponse.model_fields
    assert {"request_id", "thread_id", "answer", "status"} <= fields.keys()
    assert fields["answer"].annotation is str
```

Add tests using actual representative serialized response and request values, including error statuses and optional fields. Normalize generated IDs/timestamps for snapshots. Check required fields, optionality, JSON names, valid enum/status values and schema compatibility. An additive optional field may be compatible but verify strict consumers. Do not automatically regenerate snapshots when a test fails.

For tool schemas, record allowed tool names, required args, parameter types, return shape and errors. Assert existing tools retain their names and arguments; don't assert exact list length if registry is extensible. Verify actual ToolMessage results and matching IDs rather than simply testing tool function arithmetic.

For streaming, compare event objects and terminal status with invoke semantics in separate isolated runs against equivalent scripts; never call the graph twice to synthesize one streaming response.

## Change protocol

1. Identify contract ID and callers; describe old and new behavior.
2. Classify additive, compatible, ambiguous or breaking.
3. Add characterization and compatibility test. If breaking, stop and present migration, deprecation, versioning and rollback options.
4. Obtain explicit approval; update tests and docs with rationale. Retain old compatibility tests during deprecation where applicable.
5. Run full gate and report results.

Do not claim the examples are current repository facts. Report differences and unknowns in baseline document.
