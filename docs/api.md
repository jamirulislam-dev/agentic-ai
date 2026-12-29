# HTTP & SSE API Guide

`app/api/` exposes the existing async `AgentService` over FastAPI and Uvicorn while keeping the CLI (`python -m app.main`), LangGraph Studio (`langgraph dev`), and core orchestration graph unchanged.

## Running the Server

```bash
uv run python -m app.api.server
```

Defaults:

- Host: `127.0.0.1` (`API_HOST`)
- Port: `8000` (`API_PORT`)
- Workers: `1` (required while using `InMemorySaver` and process-local concurrency guards)
- Interactive OpenAPI docs: `http://127.0.0.1:8000/docs` (disable with `API_DOCS_ENABLED=false`)

### Docker

The container image keeps the CLI as its default command for backwards compatibility. Override the command to start the API server:

```bash
docker build -t agentic-loop .
docker run --rm -p 8000:8000 -e API_HOST=0.0.0.0 --env-file .env agentic-loop python -m app.api.server
```

> When calling a local Ollama/LM Studio/vLLM server from inside Docker, set `LLM_BASE_URL=http://host.docker.internal:<port>/v1`.

## Configuration (`API_*`)

All API variables are optional and preserve existing defaults when unset:

| Variable | Default | Description |
|---|---|---|
| `API_HOST` | `127.0.0.1` | Bind host (`0.0.0.0` inside containers) |
| `API_PORT` | `8000` | Listen port (`1`–`65535`) |
| `API_CORS_ORIGINS` | *(empty)* | Allowed web origins (comma-separated URLs or JSON list) |
| `API_AUTH_ENABLED` | `false` | Require `X-API-Key` header on `/v1/*` endpoints |
| `API_KEY` | *(empty)* | Required secret when `API_AUTH_ENABLED=true` |
| `API_DOCS_ENABLED` | `true` | Serve `/docs`, `/redoc`, and `/openapi.json` |
| `API_MAX_CONCURRENT_REQUESTS` | `20` | Max simultaneous in-flight API turns |
| `API_MAX_REQUEST_BYTES` | `512000` | Max request body size in bytes |
| `API_WEB_UI_ENABLED` | `true` | Serve built Web UI from `API_WEB_UI_DIR` when `index.html` exists |
| `API_WEB_UI_DIR` | `web/dist` | Path to built static SPA directory |

When `API_CORS_ORIGINS` contains explicit origins (for example `http://localhost:3000,https://app.example.com`), `allow_credentials` is enabled. If `*` is configured, `allow_credentials` is automatically disabled.

## Endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/health/live` | Public | Process liveness check |
| `GET` | `/health/ready` | Public | Container readiness (`model`, `memory_backend`, `tool_count`) |
| `POST` | `/v1/threads` | Protected* | Provision a new unique `thread_id` (`201 Created`) |
| `GET` | `/v1/tools` | Protected* | List registered tool names and descriptions |
| `POST` | `/v1/chat` | Protected* | Run one turn and return `AgentResponse` JSON |
| `POST` | `/v1/chat/stream` | Protected* | Run one turn and stream typed `AgentEvent` SSE frames |

\* Protected by `X-API-Key` when `API_AUTH_ENABLED=true`.

## Request & Response Examples

### Create a thread

```bash
curl -s -X POST http://127.0.0.1:8000/v1/threads \
  -H "X-API-Key: $API_KEY"
```

```json
{"thread_id": "thread-a1b2c3d4e5f6"}
```

### Non-streaming chat (`POST /v1/chat`)

```bash
curl -s -X POST http://127.0.0.1:8000/v1/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"message": "What is 12 * 5?", "thread_id": "thread-a1b2c3d4e5f6"}'
```

```json
{
  "request_id": "req-0123456789ab",
  "thread_id": "thread-a1b2c3d4e5f6",
  "answer": "60",
  "status": "completed",
  "termination_reason": null,
  "llm_calls": 2,
  "tool_calls": 1,
  "tool_rounds": 1,
  "duration_ms": 42.15
}
```

Agent-level terminal states (`completed`, `limit_reached`, `failed`, including `agent_timeout` and `prompt_injection_blocked` when `SECURITY_INJECTION_DETECTION_MODE=block`) return HTTP `200 OK` with the outcome carried in `status` and `termination_reason`.

### Streaming chat (`POST /v1/chat/stream`)

```bash
curl -N -X POST http://127.0.0.1:8000/v1/chat/stream \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{"message": "What is 12 * 5?", "thread_id": "thread-a1b2c3d4e5f6"}'
```

Each Server-Sent Event frame contains a monotonic `id`, an `event` matching `event_type`, and a JSON `data` object conforming to `AgentEvent`:

- `agent_started`
- `model_token`
- `tool_started`
- `tool_completed`
- `tool_failed`
- Terminal event (exactly one): `agent_completed`, `limit_reached`, or `agent_failed`

### JavaScript / Browser Consumer Example

Because native `EventSource` only supports `GET` requests, consume `POST /v1/chat/stream` with `fetch()` and a `ReadableStream` reader:

```javascript
const response = await fetch("http://127.0.0.1:8000/v1/chat/stream", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    // Include when API_AUTH_ENABLED=true:
    // "X-API-Key": apiKey,
  },
  body: JSON.stringify({ message: "What is 12 * 5?", thread_id: threadId }),
});

const reader = response.body.getReader();
const decoder = new TextDecoder();
let buffer = "";

while (true) {
  const { value, done } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });
  const frames = buffer.split("\n\n");
  buffer = frames.pop() ?? "";
  for (const frame of frames) {
    const dataLine = frame.split("\n").find((line) => line.startsWith("data:"));
    if (!dataLine) continue;
    const event = JSON.parse(dataLine.slice(5).trim());
    if (event.event_type === "model_token") {
      process.stdout.write(event.payload.token ?? "");
    }
  }
}
```

## Error Codes

All HTTP-level errors return a consistent JSON envelope (`ErrorResponse`) with `X-Request-ID`:

```json
{
  "error_code": "thread_conflict",
  "message": "Another request is already running for this thread_id. Wait for it to finish or use a new thread_id.",
  "request_id": "req-0123456789ab"
}
```

| HTTP Status | `error_code` | Meaning |
|---|---|---|
| `401` | `unauthorized` | Missing or invalid `X-API-Key` |
| `409` | `thread_conflict` | Overlapping request for an already-active `thread_id` |
| `413` | `request_too_large` | Body exceeds `API_MAX_REQUEST_BYTES` |
| `422` | `validation_error` | Invalid request JSON or blank/oversized `message` |
| `500` | `internal_error` | Unhandled server error (sanitized) |
| `503` | `server_busy` | Server hit `API_MAX_CONCURRENT_REQUESTS` (`Retry-After: 1`) |

## Current Limitations

- Conversation memory (`InMemorySaver`) and concurrency locks are **process-local** and lost on restart; run with a single worker (`workers=1`).
- TLS termination, distributed rate limiting, and per-user/tenant `thread_id` ownership belong in a reverse proxy / follow-up milestone with persistent storage (SQLite/PostgreSQL).
