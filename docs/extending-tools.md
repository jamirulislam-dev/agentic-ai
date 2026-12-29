# Extending Tools

The graph never hardcodes tool names or implementations. Adding a new tool requires implementing a LangChain `@tool` function and registering it in `ToolRegistry`.

## 1. Implement the Tool

Follow these design rules:

- Decorate with `@tool` from `langchain_core.tools`.
- Provide a clear docstring—models rely on it to decide when and how to call the tool.
- Type-annotate all parameters and return values.
- Validate inputs explicitly (never trust model-generated arguments).
- Return concise, structured data (dict/str/float) rather than giant raw dumps.
- Handle expected domain errors cleanly so `ToolNode` reports useful feedback.
- Keep tools read-only or idempotent when possible; avoid `eval()`, arbitrary shell commands, or unrestricted filesystem access.

Example (`app/tools/example.py`):

```python
from langchain_core.tools import tool


@tool
def get_order_status(order_id: str) -> dict[str, str | bool]:
    """Return the shipping status for a normalized order ID (e.g., ORD-1001)."""
    normalized = order_id.strip().upper()
    if not normalized.startswith("ORD-"):
        return {"found": False, "error": "order_id must start with 'ORD-'."}
    return {"found": True, "order_id": normalized, "status": "shipped"}
```

## 2. Register the Tool

Register new tools inside `create_default_registry()` in `app/tools/registry.py`, or inject a custom `ToolRegistry` via `bootstrap_app()`:

```python
from app.bootstrap import bootstrap_app
from app.tools.registry import create_default_registry

registry = create_default_registry()
registry.register(get_order_status)

container = bootstrap_app(tool_registry=registry)
```

`ToolRegistry.register()` rejects empty or duplicate tool names with `ToolRegistrationError`.

## 3. Restricting Available Tools

To expose only a subset of registered tools to a specific workflow or agent:

```python
subset = registry.subset(["add", "multiply"])
container = bootstrap_app(tool_registry=subset)
```

You can also pass `allowed_tool_names=frozenset({"add"})` to `build_graph()` or `bootstrap_app()` (or set `SECURITY_ALLOWED_TOOLS=add,multiply` in the environment) to enforce runtime permissions even if additional tools are bound.

All tool outputs are projected to the LLM inside nonce-delimited `<untrusted_tool_data>` envelopes with embedded delimiter tags escaped, while raw `ToolMessage.content` remains unmodified in `AgentState`. Tool arguments are automatically checked against `SECURITY_MAX_TOOL_ARG_STRING_CHARS`, scanned for leaked secrets, and capped against repeated identical calls via `SECURITY_MAX_IDENTICAL_TOOL_CALLS`.

## 4. Testing New Tools

Add unit tests in `tests/unit/test_tools.py` covering:

- Valid inputs and expected outputs.
- Invalid, empty, or boundary inputs.
- Error behavior when underlying data is missing.
- Registry registration and duplicate-name rejection.

For future side-effecting or external API tools, design explicit authorization, idempotency keys, bounded timeouts, and attach a `ToolApprovalHook` via `SecurityPolicy` for human-in-the-loop approval before execution.
