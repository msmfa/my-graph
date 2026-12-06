---
type: stage
---
# 03_content-pipeline - draft, check, review, publish

One job: build the offline pipeline that turns sources into a reviewed subject pack, and prove it on the first pack. Follows [02_data-model](../02_data-model/CONTEXT.md).

## Inputs
- Working (this run): [`../../packs/a-level-maths-y12-differentiation/CONTEXT.md`](../../packs/a-level-maths-y12-differentiation/CONTEXT.md) (the pack brief)
- Working (this run): `../02_data-model/output/ontology.ttl`, `../02_data-model/output/shapes.ttl`, `../02_data-model/output/named-graphs.md`, `../02_data-model/output/queries/`, `../02_data-model/output/fixtures/`
- Reference (every run): [`../01_spec/output/content-pipeline.md`](../01_spec/output/content-pipeline.md)
- Reference (every run): [`../01_spec/output/architecture.md`](../01_spec/output/architecture.md) (the pipeline never writes to the live graph without a person's approval)
- Reference (every run): [`../../_shared/working-method.md`](../../_shared/working-method.md) (test first, worktrees, hand-off review, reporting)
- Reference (every run): [`../../_shared/conventions.md`](../../_shared/conventions.md)
- Reference (every run): [`../../_memory/MEMORY.md`](../../_memory/MEMORY.md)

Do NOT load: the learning approach, engine API, tutor or app sections; other packs' folders.

## Process
1. If an input is missing or empty, or 02's `check.md` is not `pass`, stop and say which.
2. Start a new git worktree from the latest main branch.
3. **Tests first.** Write these in `pipeline/tests/` and watch them fail with `uv run pytest stages/03_content-pipeline/output/pipeline`:
   - check: SymPy rejects a worked example with one wrong step, an answer that is wrong, and a distractor that is accidentally correct; SHACL and 02's queries reject 02's broken fixtures;
   - draft: a recorded Claude reply that does not match the shapes is rejected; every drafted item cites a source passage;
   - publish: refuses any item with no review decision; writes a new pack-version graph, never the old one; every published item has PROV-O drafting and review records;
   - review queue: a learner's mistake report lands in the queue linked to its item;
   - review screen: a Playwright test that accepts, edits and rejects one item each.
4. Build `pipeline/`, a Python package with one module per step in content-pipeline.md (gather, draft, check, review, publish), until the tests pass. A subject's checker is a plug-in the brief chooses; drafting uses Claude with structured outputs matching `shapes.ttl`.
5. Run `uv run pytest stages/03_content-pipeline/output/pipeline` and `uv run pyright stages/03_content-pipeline/output/pipeline`. Both must be green.
6. Hand off through the no-mistakes gate (working method): commit, write `handoff.md`, and let a fresh small driver agent run `/no-mistakes` with it as the intent. Never push to `origin` directly; anything that needs Michael is parked in `review.md`.
7. Run the pipeline on the first pack, end to end. Drafts go to `packs/<slug>/proposed.ttl` and the check report to `packs/<slug>/check-report.md`; set the pack's `status:` to `drafted`.

## Outputs
- `pipeline/` (code, tests, review screen, `README.md` with run commands), `handoff.md`, `review.md` (if anything is parked) -> `output/`
- `proposed.ttl`, `check-report.md`, then `published.ttl` -> `packs/<slug>/`

## Check
A maths teacher works through every item of the first pack in the review screen. When no item is left undecided and the automatic checks report zero failures on the accepted items, publish, set the pack's `status:` to `published`, and write `output/check.md`: `pass`, or `fail: <why>`.
