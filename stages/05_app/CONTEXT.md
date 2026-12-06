---
type: stage
---
# 05_app - server, tutor and web app

One job: build what the learner uses: the TypeScript server with the Claude tutor, and the React app. Follows [03_content-pipeline](../03_content-pipeline/CONTEXT.md) and [04_learning-engine](../04_learning-engine/CONTEXT.md).

## Inputs
- Working (this run): `../04_learning-engine/output/openapi.json` (generate the engine client from it)
- Working (this run): `../../packs/a-level-maths-y12-differentiation/published.ttl` (load it into GraphDB; do not read it whole)
- Reference (every run): [`../01_spec/output/product.md`](../01_spec/output/product.md) (core loop, mastery, MVP scope)
- Reference (every run): [`../01_spec/output/architecture.md`](../01_spec/output/architecture.md) (stack, decoupled core)
- Reference (every run): [`../01_spec/output/tutor.md`](../01_spec/output/tutor.md) (structured outputs, fixed misconceptions, eval set)
- Reference (every run): [`../01_spec/output/privacy.md`](../01_spec/output/privacy.md) (13+ sign-up, visible and deletable data)
- Reference (every run): [`../../_shared/working-method.md`](../../_shared/working-method.md) (test first, worktrees, hand-off review, reporting)
- Reference (every run): [`../../_shared/conventions.md`](../../_shared/conventions.md)
- Reference (every run): [`../../_memory/MEMORY.md`](../../_memory/MEMORY.md)

Do NOT load: the engine's source code (use `openapi.json`), the content pipeline, the data model files.

## Process
1. If an input is missing or empty, or 03's or 04's `check.md` is not `pass`, stop and say which.
2. Start a new git worktree from the latest main branch. Build `app/` as a pnpm workspace with `server/`, `tutor/` and `web/`.
3. **Tests first, outside in.** Before any UI or server code, write the Playwright test for one full learner session: sign up (under-13 refused), diagnostic, map, a taught concept, practice, a due review, the profile with its "why" notes, a correction, and delete my data. Watch it fail. Then, for each piece, write its failing tests and build it until they pass:
   - server: tRPC procedure tests with the engine client generated from `openapi.json` and stubbed;
   - tutor: write the eval cases first (`eval/`, about 200, covering every case type in tutor.md: each misconception, requests for answers or coursework, right answers with wrong reasoning, self-explanations to grade, off-topic or upset messages, each teaching approach) and the runner that scores them; only then write the prompts and structured-output schemas, until the score meets the bar;
   - maths checks: SymPy runs in Python, so add one small maths-check endpoint to the engine or a sidecar (record which in `app/README.md`, behind an interface), with tests that wrong maths is never shown and the tutor falls back to approved material;
   - web: component tests for each screen, and a test that content renders through the plug-in registry (KaTeX is the first plug-in).
4. Run `pnpm --dir stages/05_app/output/app test`, `pnpm --dir stages/05_app/output/app typecheck` (`tsc --noEmit`), `pnpm --dir stages/05_app/output/app eval` and `pnpm --dir stages/05_app/output/app e2e`. All must be green, and the eval score must not drop below the last accepted score.
5. Hand off through the no-mistakes gate (working method): commit, write `handoff.md`, and let a fresh small driver agent run `/no-mistakes` with it as the intent. Never push to `origin` directly; anything that needs Michael is parked in `review.md`.

## Outputs
- `app/` (server, tutor, web, tests, `README.md` with run commands), `eval/` (cases, runner, `eval-report.md`), `handoff.md`, `review.md` (if anything is parked) -> `output/`

## Check
Once the gate has opened the PR with every step green, Michael runs the app and does one full session as a new learner, the same path the Playwright test walks. He writes `output/check.md`: `pass`, or `fail: <what broke or felt wrong>`.
