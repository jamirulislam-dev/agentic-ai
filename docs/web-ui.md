# Browser Web UI (`web/`)

`web/` is a **React + Vite + TypeScript** single-page application that talks to the existing FastAPI HTTP/SSE API server (`app/api/`). The CLI (`python -m app.main`), LangGraph Studio (`langgraph dev`), and core `StateGraph` orchestration remain unchanged.

## Features

- **Live SSE token streaming** over `POST /v1/chat/stream` with a **Stop** button (`AbortController`) to cancel an in-flight turn.
- **Browser-local thread history** (`localStorage`, key `agentic-loop.threads.v1`) using existing `POST /v1/threads` and `POST /v1/chat/stream` endpoints (no backend history API required).
- **Collapsible tool-call trace cards** showing **metadata only** (`tool`, `tool_call_id`, status, `duration_ms`, `truncated`, and safe `error` category) — raw tool arguments and payloads are **not** streamed over SSE.
- **XSS-safe Markdown & code blocks** rendered with `react-markdown`, `remark-gfm`, `rehype-sanitize`, and `rehype-highlight` (no `rehype-raw`, safe URL schemes only, `rel="noopener noreferrer"`, copy-code button).
- **Status header & tools viewer** displaying readiness (`/health/ready`), model name, memory backend, registered tools (`/v1/tools`), and per-turn metrics (`llm_calls`, `tool_calls`, `tool_rounds`, `duration_ms`, and `termination_reason`).
- **Light / dark theme toggle** respecting `prefers-color-scheme` and persisting preference locally.
- **Optional `X-API-Key` modal** triggered on HTTP `401` when `API_AUTH_ENABLED=true`. The key is stored only in **`sessionStorage`** for the current browser tab (never bundled, hardcoded, logged, or placed in URLs or `localStorage`).

## Persistence Notice

- Conversation lists and transcripts are stored **locally in your browser** (`localStorage`).
- Backend LangGraph memory uses `InMemorySaver` and **resets whenever the server restarts**. Clearing browser storage or switching devices will not restore server-side transcripts.

## Local Development (Two Terminals)

Terminal 1 — start the FastAPI server:

```bash
uv run python -m app.api.server
```

Terminal 2 — start the Vite dev server (proxies `/v1` and `/health` to `http://127.0.0.1:8000`):

```bash
cd web
npm install
npm run dev
```

Open `http://localhost:5173`. To proxy to another backend URL, set `VITE_API_PROXY_TARGET`.

## Single-Server Production Build (FastAPI serves `web/dist`)

Build the frontend once:

```bash
cd web
npm ci
npm run build
```

Then start the FastAPI server normally:

```bash
uv run python -m app.api.server
```

Open `http://127.0.0.1:8000/`. FastAPI automatically serves `web/dist` when `API_WEB_UI_ENABLED=true` (the default) and `web/dist/index.html` exists. Reserved API/health/OpenAPI routes (`/v1/*`, `/health/*`, `/docs`, `/redoc`, `/openapi.json`) always take precedence and continue returning JSON errors.

### Optional Backend Settings

| Variable | Default | Description |
|---|---|---|
| `API_WEB_UI_ENABLED` | `true` | Serve built SPA static assets when `index.html` exists |
| `API_WEB_UI_DIR` | `web/dist` | Directory containing the built Vite bundle |

Set `API_WEB_UI_ENABLED=false` to run strictly API-only even when `web/dist` is present.

## Docker

The multi-stage `Dockerfile` builds `web/dist` with Node and copies it into the non-root Python runtime image. The default container command remains the CLI (`python -m app.main`) for backward compatibility.

To run the API server **and** Web UI in Docker:

```bash
docker build -t agentic-loop .
docker run --rm -p 8000:8000 -e API_HOST=0.0.0.0 --env-file .env agentic-loop python -m app.api.server
```

Then open `http://localhost:8000/`.

## Testing & Verification

```bash
cd web
npm run typecheck
npm test
npm run build
```

All frontend tests run offline with Vitest + Testing Library and do not call real LLM APIs.
