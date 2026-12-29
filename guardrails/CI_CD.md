# Git workflow, CI and protected merge

## 1. Local hooks (convenience, not security boundary)
Install pre-commit with existing UV dev group. Merge with any existing hook file. Keep commit hooks fast; full test gate on push. Example:

```yaml
repos:
  - repo: local
    hooks:
      - id: ruff
        name: Ruff lint
        entry: uv run --locked ruff check .
        language: system
        pass_filenames: false
        stages: [pre-commit]
      - id: format
        name: Ruff format check
        entry: uv run --locked ruff format --check .
        language: system
        pass_filenames: false
        stages: [pre-commit]
      - id: quality-gate
        name: Full offline gate
        entry: uv run --locked python scripts/quality_gate.py
        language: system
        pass_filenames: false
        always_run: true
        stages: [pre-push]
```

```sh
uv run --locked pre-commit install --hook-type pre-commit
uv run --locked pre-commit install --hook-type pre-push
uv run --locked pre-commit run --all-files
uv run --locked pre-commit run --hook-stage pre-push --all-files
```

Do not install hooks into an existing project without owner authorization if they overwrite existing configuration; merge safely. Hooks run against working tree when commands use ".", so verify final CI from clean checkout. Users can bypass hooks; CI and permissions remain essential.

## 2. GitHub Actions example

Adapt Python versions, package layout, existing workflow conventions, reviewed action versions and supported platform matrix. The references below are illustrative version tags; pin to reviewed full commit SHAs before rollout. Choose required stable job names, no path filter that prevents required checks from running. No real provider secrets. Use pull_request, not pull_request_target running untrusted code.

```yaml
name: Quality Gate
on:
  pull_request:
    branches: [main]
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: quality-${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

jobs:
  quality-gate:
    name: quality-gate
    runs-on: ubuntu-latest
    timeout-minutes: 20
    env:
      LANGSMITH_TRACING: "false"
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@v5
      - run: uv python install 3.12
      - run: uv sync --locked
      - run: uv run --locked python scripts/quality_gate.py

  dependency-audit:
    name: dependency-audit
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@v5
      - run: uv python install 3.12
      - run: uv sync --locked
      - run: uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file requirements-audit.txt
      - run: uv run --locked pip-audit -r requirements-audit.txt --no-deps --disable-pip
```

Add a reviewed secret scanner; if uploading coverage/artifacts, ensure no environment, secrets, raw prompts or tool payloads are exported. Run Windows matrix if supported and normalize required check names (or use an always-run aggregate gate that explicitly fails on failed/cancelled/skipped required jobs). Pin action and UV versions for reproducibility. For merge queues include merge_group event and test required statuses on the queue. Do not use continue-on-error or conditional skipping for mandatory checks. Audit service availability is separate from offline suite; agree on a reviewed emergency process, never automatically treat outages as passes.

No production deployment in scope. Do not expose secrets to untrusted PR code. Optional hosted-model smoke/eval workflow must be manually dispatched by authorized maintainer on trusted revision with protected environment and bounded token spend.

## 3. Protect main via owner-controlled rules

The repository owner must configure and verify actual ruleset, not just add YAML. GitHub plan/repository permissions may affect availability.

- Require pull requests and passing quality-gate, dependency-audit and any required secret scan.
- Require up-to-date branch or merge queue as appropriate.
- Require human approval for protected files where feasible; dismiss stale approvals or require approval after latest push.
- Block force pushes and deletion; restrict direct writes and bypass actors. Do not grant agent administrator privileges.
- Require status checks from expected GitHub App where available.
- Do not give agent PR credentials that can bypass governance. Review workflow changes with special scrutiny because PR code can modify checks.
- For solo projects, owner manually reviews and merges; avoid impossible self-review requirements. Prefer separate human reviewer for guardrail changes when available.
- If ruleset cannot be applied, report enforcement as unverified; local hooks alone are not equivalent.

## 4. CODEOWNERS example
Use actual authorized GitHub handles/team; owners need suitable repository access. Protect test and configuration changes broadly, not just existing regressions. CODEOWNERS itself must be protected; enable required code-owner review separately.

```text
/AGENTS.md                    @YOUR-OWNER
/**/AGENTS.md                 @YOUR-OWNER
/.github/                     @YOUR-OWNER
/pyproject.toml               @YOUR-OWNER
/uv.lock                      @YOUR-OWNER
/.importlinter                @YOUR-OWNER
/.pre-commit-config.yaml      @YOUR-OWNER
/scripts/quality_gate.py      @YOUR-OWNER
/tests/                      @YOUR-OWNER
/docs/contracts.md            @YOUR-OWNER
/docs/invariants.md           @YOUR-OWNER
/docs/guardrails-baseline.md   @YOUR-OWNER
```

Verify matching for actual paths and any last-match-wins patterns. Do not use fake handles in final config. Consider a centrally maintained trusted workflow/ruleset for higher assurance: branch review alone cannot prove an untrusted PR's modified tests are meaningful.

## 5. PR template and review
Include:
- [ ] Scoped requirement and acceptance criteria
- [ ] Baseline command/results recorded
- [ ] Public contract impact reviewed
- [ ] Bug reproduction or feature tests included
- [ ] Full local gate and CI passing
- [ ] No ignored/removed tests or lowered thresholds
- [ ] No secrets, unrelated dependencies or edits
- [ ] Architecture/CI/guardrail changes approved if applicable
- [ ] Risks/rollback/unverified features documented

Review actual diff, including generated files/lockfile and new tests. Re-run clean CI on final commit. For rollback prefer revert a reviewed merge, not rewriting shared history; for persistence changes use approved migration/backup plan.

## 6. Verification
Owner creates test PR with intentional nonzero check in safe isolated branch and verifies merge blocked; revert that test change and verify green required checks. Validate CODEOWNERS and branch rules on actual repository. Never claim CI/branch protection works based on static files alone.

References:
- https://docs.github.com/en/pull-requests/reference/status-checks
- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets
- https://pre-commit.com/
