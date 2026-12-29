# Architecture enforcement

## 1. Proposed dependency direction (verify first)

```mermaid
flowchart TD
  CLI[CLI / future API] --> B[Bootstrap / composition]
  B --> S[Agent service]
  B --> L[LLM factory / settings]
  B --> T[Tool registry]
  B --> M[Checkpointer]
  S --> G[Graph / nodes / edges / state]
  S --> C[Request / response schemas]
  G --> L
  G --> T
  T --> R[Future retrieval / adapters]
```

Do not assume these imports already exist. Dependencies may be narrower than arrows. Prefer runtime dependency injection rather than importing concrete implementations. Graph must not depend on CLI, bootstrap or remote model construction. Provider URL and API-key logic belongs in configuration/adapter code. Tool implementations must not invoke the compiled graph or bootstrap app. Core config and schemas must not import orchestration or entry points. Memory must not import service/CLI. Future RAG ingestion must stay out of online graph execution. Existing layering is authoritative until an approved migration.

## 2. Audit

List imports and dependency cycles, including type-checking-only imports. Identify actual package roots and modules; check import-time initialization (no forced credentials or network simply to import a module). Document any existing violations as debt, not a permanent global exclusion. If Python modules are under src/, adapt root package and ensure editable installation. Test imports from the package context, not an accidental current working directory.

## 3. Import Linter example

Add dev dependency with UV; merge configuration (INI file or existing supported config). Only enable rules for audited modules. Forbidden contracts include transitive imports by default; check that package __init__.py reexports do not create hidden dependency paths.

```ini
[importlinter]
root_package = app

[importlinter:contract:core]
name = Core does not depend on orchestration
type = forbidden
source_modules =
    app.core
forbidden_modules =
    app.agent
    app.tools
    app.memory
    app.bootstrap
    app.main

[importlinter:contract:tools]
name = Tools do not depend on orchestration
type = forbidden
source_modules =
    app.tools
forbidden_modules =
    app.agent
    app.bootstrap
    app.main

[importlinter:contract:schemas]
name = Schemas stay independent
type = forbidden
source_modules =
    app.schemas
forbidden_modules =
    app.agent
    app.tools
    app.bootstrap
    app.main

[importlinter:contract:agent]
name = Agent does not depend on entry points
type = forbidden
source_modules =
    app.agent
forbidden_modules =
    app.bootstrap
    app.main
```

```sh
uv run --locked lint-imports
```

Add a memory contract after verifying the module layout. Add a cycle check with the project's compatible import analysis or dedicated architecture test; forbidden contracts do not prove all modules are acyclic. Note import-linter sees static imports, not arbitrary dynamic imports; review plugin discovery/importlib use. Avoid moving bad imports into function bodies to evade detection.

Exceptions: if a baseline import violates a proposed rule, list exact import, cause, proposed removal, owner and expiry. Only add narrow ignore_imports if approved; validate that it does not exempt unrelated paths. No catch-all exemptions.

## 4. Type and dependency boundaries

Use typed protocols or test fakes at seams where they improve testability; avoid a parallel abstraction framework. The graph factory should accept model, tools, settings and optional checkpointer. Bootstrap binds the real provider. Service owns execution configuration and result normalization. State updates use reducers, not shared in-place mutation. Public Pydantic schemas remain independent of model objects.

## 5. Acceptance

- Architecture map matches actual source files/symbols.
- Every enforced contract passes on approved baseline.
- A deliberately forbidden import in an isolated temporary project/worktree fails lint-imports; remove the test mutation afterward.
- Imports without credentials work where promised.
- Existing model configuration, tool extension path, CLI and Studio still work.
- Any architecture exception is explicit, reviewed and time-bound.

Reference: https://import-linter.readthedocs.io/en/latest/contract_types/forbidden/
