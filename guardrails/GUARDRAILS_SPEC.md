# Guardrails implementation specification
Status: proposed implementation brief | Scope: existing Python LangChain/LangGraph application

## 1. Mission and non-goals

Act as a senior Python maintainer. Add a regression prevention system around the existing application, not a replacement application. Preserve working functionality, public interfaces, model-provider configuration and the explicit StateGraph execution loop. The system combines coding-agent instructions, observable contracts, deterministic automated tests, static checks, dependency auditing, and protected review/merge workflows. No single check guarantees zero regressions.

This package is documentation only. Paths and API examples are illustrative until verified against the repository. Do not copy over the existing AGENTS.md, pyproject.toml, CI configuration, or lockfile wholesale. Do not introduce runtime LLM content moderation, migrate providers, add a web API, implement RAG, or redesign architecture merely to install guardrails. Do not create empty test suites to claim compliance.

## 2. Entry point and document map

Read this file first, then TASKS.md. Merge AGENTS_ADDENDUM.md into existing agent instructions after the audit. Use ARCHITECTURE_RULES.md to establish enforceable imports, CONTRACTS.md for public behavior, INVARIANTS.md for safety properties, TESTING_STRATEGY.md for tests, QUALITY_GATE.md for local enforcement, and CI_CD.md for remote enforcement. Where audited behavior conflicts with a proposal, record the discrepancy and obtain approval before changing public behavior. Do not silently redefine current behavior.

## 3. Preconditions and repository audit

Perform a read-only inventory before changing files. From the actual project root:

```sh
git status --short
git branch --show-current
git rev-parse HEAD
git ls-files
uv --version
uv run --locked python --version
```

Review Git status before any writes. Do not stash, reset, clean, overwrite user changes or commit/push without authorization. If there is no Git repository, record it and ask before initializing one. Check AGENTS.md in the root and scoped directories, README, pyproject.toml, uv.lock, existing CI, tests, scripts, environment example, Docker/Studio configuration, and application modules. Never read or print the contents of real .env files or credentials into reports; inspect names/defaults from safe sources.

Inventory:

| Area | Evidence to collect |
| --- | --- |
| Runtime | Python version, UV requirements, Python package paths, supported OS, exact locked dependency versions |
| Composition | startup entry points, graph factory, model injection, standalone vs Studio |
| Agent | state schema, transitions, termination, tool execution/error handling, budgets, retries |
| Providers | existing env names/defaults, auth behavior, base URL, model IDs, optional parameters, tracing |
| Interfaces | public classes/functions, CLI, request/response schema, event types, tools and serialization |
| Memory | checkpointer, thread IDs, reset/disabled mode, cancellation, same-thread concurrency |
| Tests | test commands, markers, unit/integration/live split, actual baseline pass/fail/skip and coverage |
| Governance | existing branch rules, CI jobs, code owners, security scans, dependency management |

Record findings in docs/guardrails-baseline.md (create during implementation). Use a table with observed behavior, file/symbol evidence, risk, proposed check, status. Classify each behavior as verified, inferred, missing, or intentionally unsupported. Map each contract and invariant to a test ID/path. Identify features that don't exist; never add product behavior under the guise of tests.

## 4. Baseline protocol

Run existing documented checks without modifying their parameters first. If installation is needed, use the existing lockfile and record any platform constraints.

```sh
uv sync --locked
uv run --locked pytest -ra
```

Run existing lint/type/architecture commands if already configured. Determine whether existing tests make real network calls before running them; keep paid/live tests disabled unless explicitly authorized. Record exact command, commit, environment, duration, exit code, counts, skipped reasons, and key failures. Capture coverage using the existing coverage setup, or after introducing pytest-cov as an isolated dev-only change. Preserve outputs without storing secrets.

If pre-existing failures exist, stop at an approval checkpoint: distinguish known baseline debt from regressions. Propose a separate baseline repair or explicitly scoped temporary exception with owner, rationale, expiry and tracking issue. Never mark an existing failure as passing or silently relax checks. An approved exception must not hide a new failure. Do not create a baseline tag or commit automatically. Ask maintainers to approve the baseline and target thresholds first.

## 5. Required architecture and compatibility

Keep the existing composition root; the graph uses an injected model and tools and deterministic routing. Prefer focused edits. Maintain explicit tool registry, optional checkpointer, bounded execution and application service boundaries where present. Protect env configuration: LLM_BASE_URL, LLM_API_KEY, LLM_MODEL and existing optional knobs (temperature, tokens, timeout, retries, streaming, provider headers), plus memory and tracing flags. A local endpoint must not be forced to use a cloud key; authenticated remote endpoints must not silently fall back to dummy credentials. Preserve actual documented defaults, including custom endpoints. Never send provider-specific metadata to an unintended endpoint. Do not perform real provider calls in default tests.

A breaking change includes removal/rename, new required fields or env variables, altered field types/statuses, changed CLI semantics, incompatible tool schemas, changes in graph state/checkpoint meaning, or stricter settings that invalidate previously supported configs. If needed, present impact, alternatives, migration, rollback, and test plan; stop for explicit approval before implementing. Prefer additive optional fields, shims, aliases or deprecation windows. Do not promise checkpoint migrations without inspecting storage and versioning.

## 6. Required engineering controls

- Instructions: preserve existing project rules; add the maintainer addendum with precedence and stop conditions.
- Tests: deterministic fake tool-calling LLM with real graph and tools; public contract tests; permanent reproduction tests; network-disabled offline suite; separate opt-in provider smoke and evaluation.
- Static analysis: Ruff lint + format check, Mypy with controlled adoption, Import Linter for dependency directions, no circular imports.
- Security: Bandit, dependency audit of locked runtime dependencies, secret review; report actionable findings; never suppress without explicit review.
- Coverage: measure branch coverage, establish floor after baseline; aim for 80% overall and stronger coverage of critical branches. Coverage is not a substitute for behavioral tests.
- Local gate: one cross-platform script returns nonzero for any mandatory failure; no auto-fixes; no silent skips; no real network calls except separately designated dependency audit.
- Git: voluntary local hooks, required CI checks, branch protection, protected guardrail changes with human review. CI is the enforcement boundary: agent must not have unrestricted bypass permissions.
- Documentation: examples, invariant-to-test map, baseline record, operating instructions and honest implementation report.

## 7. Safe incremental rollout

Phase 0 audit, phase 1 instructions/contracts, phase 2 tests and fixtures, phase 3 static/coverage/security gates, phase 4 CI/hooks, phase 5 verification and handover. Follow TASKS.md. Run relevant baseline tests before each phase, then focused tests and the full available gate. If a gate is not installed yet, name it as not available. Review diff after each phase. Separate dependency changes from functional fixes. Stop for approval where baseline behavior, public contracts, thresholds or architecture must change.

## 8. Definition of done

All applicable requirements in TASKS.md pass. Offline tests run reproducibly with no credentials or external provider. The original app and provider config remain usable. Existing tests/guardrails are not weakened. Every claimed invariant is linked to evidence; every unmet or unverified requirement is named. Local gate fails deliberately introduced errors in a temporary worktree or isolated fixture and passes clean baseline. CI uses read-only permissions, locked dependencies, required checks and no provider secrets on pull requests. Branch protection and review rules are verified by owner, not presumed.

Report exact changed files, old/new behavior, baseline vs final results, coverage and security findings, architecture dependencies, provider tests, CI results, unverified checks, risks, rollback steps. A task is not complete if mandatory checks fail or cannot run; state blocked/partial and why. Do not invent test results.

## References for implementers
Validate syntax against installed versions and official documentation:
- https://docs.langchain.com/oss/python/langgraph/overview
- https://docs.langchain.com/oss/python/langgraph/persistence
- https://docs.astral.sh/uv/concepts/projects/sync/
- https://docs.pytest.org/en/stable/
- https://import-linter.readthedocs.io/en/latest/contract_types/forbidden/
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets
