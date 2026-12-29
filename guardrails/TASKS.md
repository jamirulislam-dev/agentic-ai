# Guardrails rollout — implementation checklist

Use this as the coding agent task tracker. Check off only after actual evidence. Keep runtime changes minimal. Do not execute all phases blindly: confirm baseline and compatibility decisions at checkpoints. No commit/push, remote settings changes or live API calls without explicit approval.

## Phase 0 — Audit and baseline
- [ ] Read repository instructions, inspect Git status and existing edits.
- [ ] Inventory locked deps, source, config, entry points, tests, CI and existing guardrails.
- [ ] Document actual public interfaces and provider settings without printing secrets.
- [ ] Identify live tests and isolate before execution.
- [ ] Run documented baseline commands and record exit codes, counts, coverage where available.
- [ ] Map actual behavior to candidate contracts/invariants; record missing/unsupported behavior.
- [ ] Propose threshold and specific baseline debt handling.
Acceptance: docs/guardrails-baseline.md contains actual evidence, environment and commit, risks and approvals. Stop for owner approval if pre-existing mandatory failures or breaking changes require resolution.

## Phase 1 — Agent governance
- [ ] Merge AGENTS_ADDENDUM.md into existing instructions without discarding rules.
- [ ] Write audited architecture, contracts and invariants under docs/.
- [ ] Record compatibility policy, approval requirements and test mapping.
- [ ] Define protected files and review process.
Acceptance: actual module/symbol names, environment defaults and existing public contracts documented; no runtime change needed; user-approved exceptions recorded.

## Phase 2 — Test suite
- [ ] Add missing test dependencies using UV and review lock diff.
- [ ] Implement fake LLM fixtures compatible with installed LangChain.
- [ ] Add actual graph integration tests (no-tool, one tool, sequential and batched).
- [ ] Verify limits, error paths, invalid calls, timeout, cancellation and result size.
- [ ] Test provider adapter arguments and local configuration/auth behavior with dummy keys.
- [ ] Test memory continuity, isolation, reset and disabled mode.
- [ ] Test streaming single execution and event contract with callback-capable fake if necessary.
- [ ] Add contract tests for public schemas, tool contracts and CLI behavior.
- [ ] Add reproduction tests for known bugs (red evidence before approved fix).
- [ ] Isolate fixtures and block external sockets/tracing in default suite.
- [ ] Run all offline tests and collect branch coverage.
Acceptance: real graph runs against deterministic model; no external service/credentials; applicable T01–T25 and I01–I18 mapped; baseline differences clearly documented. Do not fix unrelated bugs without permission.

## Phase 3 — Static and security gates
- [ ] Configure Ruff and non-mutating format check.
- [ ] Introduce Mypy using approved strictness/ratchet.
- [ ] Configure Import Linter against actual packages; document narrow approved exceptions.
- [ ] Set approved coverage floor and critical-branch targets.
- [ ] Configure Bandit, dependency audit and secret scan.
- [ ] Implement scripts/quality_gate.py and locked run command.
- [ ] Test gate failure propagation using isolated fixture mutations.
- [ ] Re-run full offline gate and separately run advisory audit if allowed.
Acceptance: all mandatory offline checks pass or explicitly blocked; no hidden exemptions or relaxed rules; dependency audit outcome separately recorded.

## Phase 4 — Git and CI
- [ ] Add/merge pre-commit and pre-push hook examples with approved installation.
- [ ] Add CI workflow using locked dependencies and least privileges.
- [ ] Add CODEOWNERS with actual authorized owner handles and PR template.
- [ ] Owner configures required branch rules, no force push and review/bypass restrictions.
- [ ] Verify actual CI and deliberate safe failing PR cannot merge.
Acceptance: CI reports final commit status, owner verifies required checks/rules. If repository access or permissions unavailable, report setup/verification pending and provide owner steps. No claim of enforcement from YAML alone.

## Phase 5 — Final verification
- [ ] Check final diff, new files, dependency changes and docs.
- [ ] Run uv sync --locked and full quality gate from clean/reproducible environment.
- [ ] Verify app startup offline with fake provider; optional actual provider smoke only if authorized.
- [ ] Confirm LLM_BASE_URL, LLM_API_KEY, LLM_MODEL and supported defaults unchanged.
- [ ] Confirm no unsupported scope expansion, no runtime credentials committed.
- [ ] Produce baseline vs final table, tests added, coverage, audit, CI and limitations.
- [ ] Provide rollback plan and daily maintenance workflow.
Acceptance: all applicable mandatory checks pass, no unapproved breaking changes, unresolved limitations explicitly reported. If a command cannot run, mark unverified/blocked not complete.

## Evidence template

| Phase / check | Command or test path | Before | After | Exit code | Evidence / deviation |
|---|---|---|---|---|---|
| Offline tests | uv run --locked pytest -m 'not live' | pending | pending | — | actual outputs |
| Coverage | quality_gate.py | pending | pending | — | branch percentage and critical gaps |
| Architecture | lint-imports | pending | pending | — | passed contracts |
| Types and lint | mypy / ruff | pending | pending | — | actual errors |
| Security | bandit / pip-audit | pending | pending | — | advisory findings and date |
| CI | actual run URL/commit | pending | pending | — | required checks |
| Provider smoke | opt-in test | not run | not run | — | model/endpoint without credentials |

## Ongoing workflow (each feature or fix)
1. Read contract/architecture docs, identify risks and run baseline tests.
2. Create narrow change branch if authorized; define acceptance/reproduction test.
3. Implement small scoped changes, preserve env/provider and graph behavior.
4. Run focused and full offline gate. Review diff, documentation and test strength.
5. Open review/PR only when authorized; CI gates merge. Ask before changes to protected contracts/checks.
6. Report actual evidence. Maintain regression test and contract mapping.

## Suggested first request to coding agent

"Read GUARDRAILS_SPEC.md and TASKS.md, audit my existing codebase, and complete Phase 0 only. Report observed contracts, baseline tests, dependency and architecture findings, and a proposed incremental rollout. Do not modify runtime code or install new dependencies until I approve the plan."
