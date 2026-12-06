---
type: stage
---
# 04_learning-engine - the engine behind the API

One job: build the subject-agnostic Python learning engine that the spec's REST API describes. Follows [02_data-model](../02_data-model/CONTEXT.md); it does not need 03, because it tests on 02's fixtures, so 03 and 04 can run in parallel in their own worktrees.

## Inputs
- Working (this run): `../02_data-model/output/ontology.ttl`, `../02_data-model/output/named-graphs.md`, `../02_data-model/output/queries/`, `../02_data-model/output/fixtures/`
- Reference (every run): [`../01_spec/output/learning-approach.md`](../01_spec/output/learning-approach.md) (signals, dimensions, bandit, BKT, FSRS, the "why")
- Reference (every run): [`../01_spec/output/engine-api.md`](../01_spec/output/engine-api.md) (the endpoints)
- Reference (every run): [`../01_spec/output/risks.md`](../01_spec/output/risks.md) (cold start, delayed reward, approach count, BKT tuning, write load)
- Reference (every run): [`../../_shared/working-method.md`](../../_shared/working-method.md) (test first, worktrees, hand-off review, reporting)
- Reference (every run): [`../../_shared/conventions.md`](../../_shared/conventions.md)
- Reference (every run): [`../../_memory/MEMORY.md`](../../_memory/MEMORY.md)

Do NOT load: the tutor or app sections, the content pipeline, any pack's folder. The engine knows nothing about maths.

## Process
1. If an input is missing or empty, or 02's `check.md` is not `pass`, stop and say which.
2. Start a new git worktree from the latest main branch.
3. **Tests first, one part at a time.** For each part below, write its tests, watch them fail with `uv run pytest stages/04_learning-engine/output/engine`, then build the part until they pass, before starting the next:
   - API contract: one test per endpoint in engine-api.md (request and response shapes, `kind` tags, errors), against GraphDB free edition in Docker (`docker-compose.yml`);
   - graph-aware BKT: hand-worked posterior values after a known sequence of answers; failing a concept lowers belief in its prerequisites, mastering it raises them;
   - FSRS: reviews scheduled before predicted forgetting; parameters fitted per learner move towards that learner's forgetting;
   - diagnostic: the next question maximises expected information gain on a small fixture map; placement ends within 15 questions;
   - bandit: Thompson sampling over a small set of named approaches; priors from similar learners; delayed reward replaces down-weighted short-term proxies;
   - decisions: every decision is stored with its alternatives and a plain-English "why", and a profile correction changes the next decision;
   - privacy: deleting a learner drops their named graph and nothing of theirs remains;
   - simulation (`simulate/`): made-up learners with known forgetting rates and a hidden best approach, over many simulated weeks; the bandit beats the fixed default on delayed recall and transfer.
4. Export `openapi.json` from the FastAPI app.
5. Run `uv run pytest stages/04_learning-engine/output/engine` and `uv run pyright stages/04_learning-engine/output/engine`. Both must be green.
6. Hand off through the no-mistakes gate (working method): commit, write `handoff.md`, and let a fresh small driver agent run `/no-mistakes` with it as the intent. Never push to `origin` directly; anything that needs Michael is parked in `review.md`.

## Outputs
- `engine/` (code, tests, `Dockerfile`, `README.md`), `simulate/`, `openapi.json`, `docker-compose.yml`, `handoff.md`, `review.md` (if anything is parked) -> `output/`
- `simulation-report.md` -> `output/`: the bandit against the fixed default approach on delayed recall and transfer, with the numbers

## Check
Once the gate has opened the PR with every step green, the full test and typecheck run writes `output/check.md`: `pass` when everything is green and the simulation shows the bandit beating the fixed default on delayed recall; otherwise `fail: <which test or number>`.
