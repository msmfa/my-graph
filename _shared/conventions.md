---
type: factory
---
# Build conventions

The rules every build stage follows. Product and design decisions live in the spec ([01_spec/output](../stages/01_spec/output/summary.md)), not here.

## Code

- **Python** (engine, content pipeline): 3.12+, `uv` for environments, Pydantic v2, FastAPI, `ruff` and `pytest`. Type hints everywhere.
- **TypeScript** (server, web): strict mode, `pnpm` workspaces, `vitest`. No `any` at a module boundary.
- **Typed boundaries.** Every payload crossing a process boundary is a tagged union with a `kind` field. TS types for the engine are generated from its `openapi.json`, never written by hand.
- **Swappable parts.** The graph store, the language model, the maths renderer and the map view each sit behind an interface with one implementation today.
- **Tests sit beside the code** and run from the workspace root with one command, written in the stage's Process. Tests come before code: see [working method](working-method.md).
- **Typecheck** is part of green: `pyright` for Python, `tsc --noEmit` for TypeScript. End-to-end web tests use Playwright.

## Data and secrets

- Learner data only ever goes into that learner's named graph; fixtures and tests use made-up pseudonymous learners.
- Secrets (Claude API key, GraphDB credentials) come from environment variables; a `.env.example` lists them. Never commit a real one.
- The Claude model id comes from configuration, so the tutor and the drafting step can move to a newer model without code changes. Check the current model list before choosing a default.

## Writing

- Plain English in anything a learner reads, including every "why".
- No timelines or schedules in any file in this workspace.

## Checks

A stage's check writes `output/check.md`; its first line is `pass` or `fail: <why>`. A fail stops the build at that stage.
