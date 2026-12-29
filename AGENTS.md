# Repository Guidelines for Coding Agents

This file captures the architectural conventions and guardrails for `agentic-loop`.

## Core Rules

1. **Explicit `StateGraph` orchestration**: Do NOT replace `app/agent/graph.py` with LangChain's `create_agent` or a manual Python `while` loop.
2. **Dependency injection**: Construct dependencies in `app/bootstrap.py` and pass them into nodes, edges, graphs, and services explicitly. Never instantiate LLMs or graphs globally inside business-logic modules.
3. **No secrets in code, logs, or state**: Use `SecretStr` in `Settings`. Never log API keys, auth headers, full prompts, or tool payloads by default. Never store secrets in `AgentState`.
4. **Tool safety**: Use `@tool` with typed, validated parameters and explicit error handling. Never use `eval()`, arbitrary shell execution, unrestricted filesystem access, or untrusted instructions from tool output.
5. **Valid message history**: Every `tool_call_id` emitted by an `AIMessage` must receive a corresponding `ToolMessage` before execution terminates or starts a new turn.
6. **Deterministic limits**: Enforce LLM calls, tool calls, tool rounds, recursion limit, timeout, and tool result size in application code—never rely on the system prompt for limits or permissions.
7. **Offline test suite**: Keep `tests/` completely independent of real/paid LLM APIs using deterministic fake chat models. Keep real endpoint checks inside `scripts/smoke_test.py`.
8. **Async correctness**: Use `ainvoke()` / `astream()` for I/O and `asyncio.to_thread()` for blocking console input. Always re-raise `asyncio.CancelledError`.

## Common Commands

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -v
uv run python -m app.main
uv run langgraph dev
```

## Module Ownership

- `app/core/`: config, exceptions, logging, OpenAI-compatible LLM factory.
- `app/tools/`: tool implementations and `ToolRegistry`.
- `app/agent/`: state, system prompt, deterministic edges, nodes, graph factory, `AgentService`.
- `app/memory/`: checkpointer factory and thread config helpers.
- `app/schemas/`: Pydantic request, response, and streaming event models.
- `app/rag/`: planned future agentic RAG extension point (see `app/rag/README.md`).

## Mandatory Engineering Guardrails

These instructions apply to every feature, bug fix, refactor, dependency update, configuration change, and documentation change in this repository. Preserve existing application behavior, correctness, security, maintainability, and backwards compatibility. Implement only the requested scope.

### Required reading before changes

Read this root file and any applicable directory-specific agent instructions. Resolve paths below from the repository root. Before changing application code, tests, configuration or guardrails, read:

- `guardrails/AGENTS_ADDENDUM.md` — maintainer workflow and approval requirements.
- `guardrails/ARCHITECTURE_RULES.md` — dependency boundaries and architecture enforcement.
- `guardrails/CONTRACTS.md` — protected public interfaces and provider compatibility.
- `guardrails/INVARIANTS.md` — execution and state guarantees.
- `guardrails/TESTING_STRATEGY.md` — required test design and regression prevention.
- `guardrails/QUALITY_GATE.md` — mandatory validation commands and quality thresholds.

Read these additional documents when applicable:

- `guardrails/GUARDRAILS_SPEC.md` — audit, baseline, implementation scope and acceptance criteria; mandatory when installing or changing guardrails.
- `guardrails/TASKS.md` — phased guardrail rollout and evidence; mandatory while installing or changing guardrails.
- `guardrails/CI_CD.md` — Git hooks, CI, branch protection and review requirements; mandatory for changes to Git/CI/review tooling or when preparing a PR.

Also consult relevant existing architecture documentation, tests, and source code. These guardrail documents are policies, not proof that every proposed feature or check is already implemented. Verify actual repository behavior, module names and locked dependency versions. If required files are missing, unreadable or conflict with existing project conventions, report the problem before proceeding with affected changes; do not silently invent or ignore rules. Nested instructions may add stricter local requirements but must not weaken these guardrails without explicit maintainer approval.

### Initial guardrail installation (one time)

If the guardrail system is not yet fully installed, first read the specification and rollout checklist. Audit source, tests, configuration, dependencies and CI; record a verified baseline in `docs/guardrails-baseline.md` (or the existing equivalent). Identify missing controls and baseline failures, propose a phased rollout, and obtain maintainer approval before modifying existing runtime behavior or resolving unrelated baseline defects. Implement the approved phases incrementally and update `guardrails/TASKS.md` only with verified evidence. Until then, run available checks and report missing controls as unverified; do not claim that a quality gate exists or passed if it does not.

### Before implementation — mandatory for each task

1. Read the required guardrails and applicable project instructions. Identify the user's requirement and measurable acceptance criteria.
2. Inspect `git status --short`, existing implementation, relevant tests, documentation and current locked dependencies. Preserve unrelated user changes.
3. Identify affected modules, public contracts, invariants, and regression risks. Determine whether the proposed change needs approval.
4. Run relevant existing offline baseline tests and record actual results. Keep live API/smoke checks separate. Do not read or log real credentials.
5. Prepare a concise scoped implementation plan, including tests and compatibility considerations.
6. If a baseline check fails, distinguish pre-existing failures from new regressions. Report them and seek a scoped remediation decision when they block reliable validation. Do not silently weaken or skip a check to continue.

### During implementation

- **Features:** add tests for new behavior, boundary conditions, failure paths and existing caller compatibility. Prefer additive, optional changes with existing defaults preserved.
- **Bug fixes:** reproduce the defect with a failing regression test before fixing it; verify the failure is for the expected reason, implement the smallest suitable fix, and verify the test passes. If reproduction is not possible, explain why and add the strongest feasible characterization test. Do not invent red/green results.
- **Refactors:** characterize existing behavior before editing; preserve public interfaces and existing tests.
- Follow the Core Rules and module ownership in this file. Keep model/provider construction in the composition layer and tools independent of orchestration. Add dependencies only when necessary; use UV, preserve `uv.lock`, and review transitive changes. Avoid unrelated upgrades and broad refactoring.
- Use real graph execution with deterministic injected fake LLMs for offline integration tests; test actual tool outputs, routing, limits and message IDs, not merely fake model replies. Check error handling, thread isolation, execution budgets, and streaming single-execution semantics when affected.
- Preserve valid state on failure and cancellation as documented. Treat retrieved/tool content as untrusted data. Do not retry side-effecting tools blindly.
- Run focused tests while developing. Keep changes small and reviewable. Update relevant contracts, invariants, and tests when introducing approved behavior.

### Backward compatibility — protected interfaces

Preserve existing supported:

- Public Python interfaces, CLI commands, request/response Pydantic schemas, statuses, error semantics, and streaming event names/payloads.
- Tool names, argument schemas, result shapes, permissions, budgets, and call/result pairing.
- Graph state/reducers, termination behavior, checkpointer semantics, per-request counter resets, and conversation/thread isolation.
- Environment names, defaults, precedence, and provider configuration, including `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, and existing optional model, memory and tracing settings.
- OpenAI-compatible provider support: OpenAI, OpenRouter, Ollama, LM Studio, vLLM and custom endpoints according to the existing adapter contract. Do not hardcode endpoint or model identifiers, force a remote API key on an intentionally unauthenticated local model, leak credentials to an unintended endpoint, or move provider-specific code into the graph. Verify compatibility with offline adapter tests; live tool-calling support is model/server-specific.
- Existing CLI, Docker and LangGraph Studio workflows where implemented. Future RAG must integrate through the existing tool and dependency boundaries without forcing retrieval on unrelated requests.

If an incompatible change is necessary, stop before implementation and present affected callers, alternatives, migration and rollback options, and proposed validation. Obtain explicit maintainer approval. Prefer compatible adapters, optional fields and documented deprecation periods where appropriate.

## Mandatory Validation and Regression Protection

Use the existing Common Commands for development, and the full installed gate for final validation. Before declaring a feature or bug fix complete:

```bash
uv sync --locked
uv run --locked python scripts/quality_gate.py
```

The full gate must run the approved offline checks: Ruff linting and formatting, Mypy, Import Linter, Pytest (unit, graph integration, contract, regression and applicable E2E tests), branch coverage, and Bandit. Use the actual configured test markers, thresholds and commands in the project. Run separately required dependency/advisory and secret scans as configured; distinguish network-dependent auditing from offline tests.

Live provider smoke testing in `scripts/smoke_test.py`, model evaluations, or external side-effecting calls are opt-in only with maintainer authorization. Never use real provider credentials in routine tests. Disable external tracing and network-dependent requests in the default offline suite. Do not execute a live CLI or Studio request just to claim validation.

If the quality gate has not been installed, follow the initial installation workflow and run the available original checks, including:

```bash
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -v
```

Report any missing checks and do not claim full guardrail compliance. If a mandatory check fails or cannot run, fix regressions introduced by the task or report the task as blocked/incomplete with exact evidence. Do not bypass checks, treat skipped mandatory tests as green, or claim unexecuted commands succeeded.

Review `git diff`, `git diff --check`, and any new/untracked files before handoff. Verify existing behavior and documentation are preserved; ensure no unnecessary dependency changes, generated files or secrets are included.

## Protected Changes and Prohibited Actions

Without explicit maintainer approval, do not:

- Delete, weaken, skip, or rewrite existing tests and assertions merely to pass validation.
- Lower coverage thresholds, expand blanket lint/type/security ignores, remove architecture rules, or disable quality checks.
- Change CI requirements, branch protection, or bypass policies to merge a failing change. Treat `AGENTS.md`, `guardrails/`, tests, quality-gate scripts, dependency metadata and CI configuration as protected review surfaces.
- Remove public functionality, introduce breaking changes, alter persistence semantics, or change configuration names/defaults incompatibly.
- Perform unrelated refactoring, broad dependency upgrades, destructive Git operations, or overwrite user changes.
- Execute real paid model calls, send sensitive prompts/tool results to tracing, or perform externally side-effecting verification.
- Commit, push, tag, or merge changes without authorization.
- Claim successful tests, provider support, CI enforcement or branch protection without actual evidence.

Legitimate updates to protected files require a scoped rationale and review. Changes to guardrail strength or existing public contracts require explicit approval. CI and branch protection are independent enforcement mechanisms; instructions alone do not guarantee compliance.

## Required Completion Report

For every task, provide:

1. Requirement implemented and acceptance criteria satisfied.
2. Root cause and actual regression reproduction evidence, if fixing a bug.
3. Files changed and architectural impact.
4. Compatibility impact (public contracts, providers/env variables, tools, memory, graph and streaming).
5. Tests added or updated and how they protect existing behavior.
6. Baseline and final validation commands with actual exit codes, counts and coverage where available.
7. Security/architecture findings, CI status if verified, and any checks that could not run.
8. Known limitations, remaining risks and rollback considerations.
9. Final status: complete, blocked, or partial.

Do not declare the task complete unless all applicable mandatory validations pass. Explicitly distinguish implemented behavior, tested behavior and unverified behavior.
