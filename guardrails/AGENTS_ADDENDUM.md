# AGENTS.md addendum — maintenance guardrails

Merge this section into the existing AGENTS.md after auditing the repository. These rules apply to coding agents modifying this project. More specific scoped instructions apply within their directories unless they conflict with safety/compatibility requirements. Raise conflicting requirements with the maintainer.

## Operating contract

Protect working functionality, public interfaces, developer workflows and user data. Do not rewrite the application to satisfy a small change. The user authorizes the task, not arbitrary refactors, unrelated dependency upgrades or governance exceptions.

### Before editing
1. Read root and applicable scoped AGENTS.md, architecture, contracts and invariants.
2. Inspect Git status and user changes; do not alter unrelated edits.
3. Inspect actual code, tests, locked dependencies and configuration relevant to the task.
4. Identify public behavior, affected paths and potential regressions. Write measurable acceptance criteria.
5. Run relevant baseline tests and record results. If the baseline is failing, do not disguise it; report and seek a scoped remediation decision.
6. Make a small implementation plan and identify whether approval is needed.

### During editing
- Bug fix: reproduce with a failing regression test; verify it fails for the expected reason; fix; verify green. If reproduction is impossible, explain and add the best characterization test (do not invent a red result).
- Feature: add tests for new behavior, edge/error cases and compatibility with existing callers. New optional configuration must preserve existing default paths.
- Refactor: characterize behavior before editing; preserve contracts; prefer small steps.
- Use typed, injected dependencies. Keep composition separate from business logic and keep provider-specific code out of graph nodes.
- Preserve stable tool names, schemas, call/result pairing and budgets. Preserve message reducer behavior, thread isolation and one execution per streamed request.
- Do not make credentials necessary for offline tests. Treat model/tool outputs as untrusted.
- Avoid unrelated edits and lockfile churn. Use UV and lock dev dependency versions. Review transitive changes.
- Never print secrets, raw Authorization headers, unredacted user data or reasoning traces.
- Do not run real hosted LLM calls, paid evaluations or externally side-effecting tools without approval.
- Run focused tests while developing. Review diffs for accidental changes.

### Protected changes — explicit approval required
Do not remove or weaken an existing test/assertion, skip tests, lower coverage, change markers to exclude failing tests, add broad mypy ignores, disable lint/security checks, waive architecture contracts or alter required CI status semantics to pass a check. Legitimate changes to protected tests/contracts require review of old vs new behavior and revised evidence. Never disguise a regression as a test update.

Ask before incompatible API/schema/tool/CLI/env/default/persistence changes, migrations, destructive commands, major dependency upgrades, force pushes or changes to branch protection/bypass rules. Do not commit/push (including tags) without authorization. Preserve existing user edits and do not overwrite unrelated files. Do not modify guardrail definitions solely to make a failing change pass.

### Before completion
Run the documented full quality gate on the final diff:
```sh
uv sync --locked
uv run --locked python scripts/quality_gate.py
```
Run applicable additional checks (platform, package build, CI and separately approved live provider smoke). If checks are missing during rollout, label not available; if failed/blocked, do not mark complete. Fix failures introduced by your changes. Review changes with git diff and git diff --check; inspect new/untracked files as well. Update contract/invariant documentation and tests for approved additions.

### Completion report template

- Task and acceptance criteria:
- Root cause (bug only):
- Changed files and why:
- Baseline behavior and verification:
- Compatibility impact (providers, env, APIs, tool schema, memory, events):
- Regression tests added and red/green evidence:
- Actual commands, exit codes, pass/fail/skip counts and coverage:
- Security/architecture findings:
- CI status and branch protection (verified or not):
- Unverified checks, limitations and rollback:
- Status: complete / blocked / partial.

Do not imply that an unexecuted test passed. Report failures plainly.

## Reusable request template

Implement: [specific feature or bug]. Follow AGENTS.md and applicable contracts/invariants. Audit the affected code and baseline tests before editing. Add a failing reproduction test for a bug or acceptance tests for a feature. Preserve existing interfaces and provider configuration. Ask before breaking changes or changing guardrails. Run the full gate after implementation. Return the completion report with real evidence. Do not commit or push without permission.
