# Provider Configuration Guide

`agentic-loop` uses `ChatOpenAI` from `langchain-openai` as a provider-independent adapter for any OpenAI-compatible HTTP API. Switching providers only requires updating environment variables—agent nodes, graph edges, and tool definitions remain unchanged.

## Example Configurations

### OpenAI

```env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=your-openai-api-key
LLM_MODEL=gpt-4.1-mini
```

### OpenRouter

```env
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=your-openrouter-api-key
LLM_MODEL=openai/gpt-4.1-mini
LLM_APP_TITLE=agentic-loop
LLM_HTTP_REFERER=
```

`HTTP-Referer` and `X-Title` headers are sent **only** when `LLM_BASE_URL` targets `openrouter.ai`.

### Ollama

```env
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen3:8b
```

### LM Studio

```env
LLM_BASE_URL=http://localhost:1234/v1
LLM_API_KEY=lm-studio
LLM_MODEL=your-loaded-model-id
```

### vLLM

```env
LLM_BASE_URL=http://localhost:8000/v1
LLM_API_KEY=local
LLM_MODEL=your-served-model-name
```

## Local vs Remote Credential Rules

- **Remote endpoints** require a non-empty `LLM_API_KEY`. If omitted, `create_llm()` fails immediately with an actionable `ConfigurationError` rather than silently sending a placeholder token.
- **Local endpoints** (`localhost`, `127.0.0.1`, `::1`, `0.0.0.0`, `host.docker.internal`) allow omitting `LLM_API_KEY`; a harmless `"local"` placeholder is supplied for SDK compatibility.

## Docker Networking for Local Models

Inside a Docker container, `localhost` resolves to the container itself. When connecting to Ollama, LM Studio, or vLLM running on the host machine:

- **Docker Desktop (Windows/macOS)**: set `LLM_BASE_URL=http://host.docker.internal:11434/v1`.
- **Linux**: run Docker with `--add-host=host.docker.internal:host-gateway` and use `http://host.docker.internal:<port>/v1`.

## Compatibility Requirements

An OpenAI-compatible endpoint does not guarantee support for every OpenAI API feature. The selected model **must support structured tool calling**. Common compatibility issues:

| Symptom | Likely Cause | Mitigation |
|---|---|---|
| `400` / `invalid_request_error` on `temperature` | Reasoning or fixed-temperature model | Set `LLM_TEMPERATURE` to the model's required value |
| `400` on `max_tokens` | Endpoint expects a different token limit param or smaller cap | Lower `LLM_MAX_TOKENS` |
| No `tool_calls` emitted | Model lacks tool-calling training or server template lacks tool support | Switch to a tool-capable model and confirm via `smoke_test.py` |
| Streaming errors or empty token stream | Endpoint/proxy doesn't support SSE tool chunks | Set `LLM_STREAMING=false` |
| Parallel tool calls mishandled | Local template supports only single tool call per turn | Choose a model/server supporting parallel calls |
| Malformed tool arguments | Weak JSON schema adherence | Use a stronger model; `tools_node` returns error `ToolMessage`s without crashing |
| `401` / `403` | Invalid or missing API key | Verify `LLM_API_KEY` and `LLM_BASE_URL` |
| `429` | Provider rate or quota limit | Retry later or adjust `LLM_MAX_RETRIES` |
| Timeout / connection error | Server offline, wrong port, or slow cold start | Verify server status and increase `LLM_TIMEOUT` |

## Verifying a Provider

Run the opt-in smoke test (may consume paid tokens on hosted providers):

```bash
uv run python scripts/smoke_test.py
```

It tests:
1. Endpoint authentication and basic invocation.
2. Structured tool-call emission for `add`.
3. Feeding the `ToolMessage` back to produce a final response mentioning `42`.
