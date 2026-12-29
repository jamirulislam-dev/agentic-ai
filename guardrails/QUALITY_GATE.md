# Local quality gate and tooling

## 1. Audit-first installation

Inspect pyproject.toml and uv.lock. Keep existing version constraints and add only missing dev tools in an isolated dependency change. Example:

```sh
uv add --dev pytest pytest-asyncio pytest-cov pytest-socket
uv add --dev ruff mypy import-linter
uv add --dev bandit pip-audit pre-commit
uv sync --locked
```

Use the actual Python version already supported (original brief used 3.12). Review transitive lock changes. Keep production dependency group unchanged where possible. Do not upgrade all dependencies merely to install checks.

## 2. Merge configuration examples, do not replace pyproject

```toml
[tool.ruff]
target-version = "py312"
line-length = 88

[tool.ruff.lint]
select = ["E4", "E7", "E9", "F", "I", "B", "UP", "SIM"]

[tool.mypy]
python_version = "3.12"
check_untyped_defs = true
warn_unused_ignores = true
no_implicit_optional = true

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
addopts = "-ra --strict-markers -m 'not live'"
markers = [
  "integration: real component integration",
  "contract: public compatibility test",
  "regression: reproduction of an existing defect",
  "e2e: end-to-end offline test",
  "live: external provider test, opt-in only",
]

[tool.coverage.run]
branch = true
source = ["app"]

[tool.coverage.report]
show_missing = true
```

Adapt package path, version and existing settings. Target Mypy strict progressively per audited modules; do not use blanket ignore_missing_imports or disabling checks. For untyped third-party packages, scope ignores narrowly and document them. Do not blindly add strict=true to a legacy package and then weaken code to pass. Establish coverage floor from approved baseline; example 80% below only after it is feasible. Existing stronger thresholds are retained. Raise thresholds via reviewed ratchets.

## 3. Mandatory local command

Create scripts/quality_gate.py (example). The gate is non-mutating: no formatter --fix, dependency upgrades, test snapshot generation or live network provider calls. Use a locked installation first and run child commands with --locked (or --no-sync after a successful locked sync). The example assumes the approved coverage floor is 80; change it once during rollout to the approved baseline, not to pass a feature.

```python
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CHECKS = [
    ("Lock", ["uv", "lock", "--check"]),
    ("Lint", ["uv", "run", "--locked", "ruff", "check", "."]),
    ("Format", ["uv", "run", "--locked", "ruff", "format", "--check", "."]),
    ("Types", ["uv", "run", "--locked", "mypy", "app"]),
    ("Architecture", ["uv", "run", "--locked", "lint-imports"]),
    ("Offline tests", ["uv", "run", "--locked", "pytest",
        "-m", "not live", "--disable-socket", "--allow-unix-socket",
        "--cov=app", "--cov-branch", "--cov-report=term-missing",
        "--cov-report=xml", "--cov-fail-under=80"]),
    ("Security", ["uv", "run", "--locked", "bandit", "-r", "app"]),
]

def main() -> int:
    failed: list[str] = []
    for name, argv in CHECKS:
        print(f"\n== {name} ==", flush=True)
        try:
            result = subprocess.run(argv, cwd=ROOT, check=False, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"{name}: could not complete ({type(exc).__name__})")
            failed.append(name)
            continue
        if result.returncode:
            failed.append(name)
            print(f"{name}: exit code {result.returncode}")
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    print("All mandatory offline checks passed")
    return 0

if __name__ == "__main__":
    sys.exit(main())
```

Set practical per-check timeouts if needed. Missing tools, no collected tests, coverage failure and any nonzero exit are failures. Do not swallow exceptions or report an overall pass if one step fails. Add coverage.xml and other generated files to ignore rules, not source control. Keep test network controls consistent for direct runs, e.g. through documented default pytest addopts. In the gate script, subprocess uses fixed argv without shell=True; if Bandit flags the intentional subprocess call when scanning scripts, use reviewed narrow handling rather than disabling subprocess rules globally.

```sh
uv sync --locked
uv run --locked python scripts/quality_gate.py
```

Focused development checks can be faster; the full gate is mandatory before handoff/merge. Lint/format repair commands must be scoped to changed files and only run when requested/appropriate.

## 4. Security and locked dependency audit

Bandit detects some suspicious Python patterns, not vulnerabilities in dependencies. Run it on runtime code, add scripts as appropriate; investigate findings rather than automatically suppress. Audit locked runtime deps separately; this needs external advisory access and must be reported as blocked when unavailable. Export requirements from existing lock, without editable project/workspace entries if needed; verify export covers all deployed dependencies and platform markers.

```sh
uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file requirements-audit.txt
uv run --locked pip-audit -r requirements-audit.txt --no-deps --disable-pip
```

Use actual installed pip-audit flags; confirm hash/marker handling with selected version and audit target environment. Audit dev dependencies separately if required. Never auto-fix vulnerabilities by broadly upgrading the lockfile; assess exploitability, patch version compatibility, mitigation and regression test. Approved time-bound advisory exceptions must include identifier, rationale, scope, owner and expiration. A scanner failure or unavailable advisory service is not a clean result.

Add a secret scanner (e.g. existing org-standard or reviewed gitleaks) to CI and staged-file workflow, and ensure .env/.venv/caches excluded. Never log secret matches. Do not assume Bandit or pip-audit detects leaked secrets.

## 5. Quality gate evidence

Record command, exit code, duration, pass/fail/skip counts, branch coverage, missing critical paths and audit timestamp. Use baseline and final reports. Confirm guardrail negative checks using an isolated temp project/worktree: inject a failing test, an import violation, type/lint error and a deliberately stale lock, then verify each relevant check exits nonzero. Do not leave mutations in the repository; do not modify user changes. Avoid introducing intentionally vulnerable deps just to test scanning; mock scanner nonzero exit.

## References
- https://docs.astral.sh/uv/concepts/projects/sync/
- https://docs.astral.sh/ruff/
- https://mypy.readthedocs.io/
- https://pytest-cov.readthedocs.io/
- https://github.com/miketheman/pytest-socket
- https://bandit.readthedocs.io/
- https://github.com/pypa/pip-audit
