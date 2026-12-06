---
type: stage
---
# 02_data-model - ontology, shapes, named graphs

One job: turn the spec's data model into a working RDF model that GraphDB can load and every later stage builds on. Follows [01_spec](../01_spec/CONTEXT.md).

## Inputs
- Reference (every run): [`../01_spec/output/data-model.md`](../01_spec/output/data-model.md) (classes, relations, named graphs, the Turtle sketch)
- Reference (every run): [`../01_spec/output/content-pipeline.md`](../01_spec/output/content-pipeline.md) (what a subject pack holds)
- Reference (every run): [`../01_spec/output/learning-approach.md`](../01_spec/output/learning-approach.md) (signals and teaching dimensions the model must store)
- Reference (every run): [`../01_spec/output/privacy.md`](../01_spec/output/privacy.md) (what a learner graph may hold; delete = drop one graph)
- Reference (every run): [`../../_shared/working-method.md`](../../_shared/working-method.md) (test first, worktrees, hand-off review, reporting)
- Reference (every run): [`../../_shared/conventions.md`](../../_shared/conventions.md)
- Reference (every run): [`../../_memory/MEMORY.md`](../../_memory/MEMORY.md)

Do NOT load: the tutor, engine API or app sections; any later stage's output.

## Process
1. If an input is missing or empty, stop and say which.
2. If the workspace is not a git repository yet, run `git init` and commit everything as it stands. Then start a new git worktree from the latest main branch.
3. **Tests first.** Before any ontology, write `fixtures/` and `test_model.py`:
   - a small good differentiation pack (about 8 concepts, with misconceptions, questions and sources) and one made-up learner graph, which must conform;
   - one broken fixture per rule, each expected to fail its own check: a prerequisite cycle, an orphan concept, a question with no misconception tags, a wrong option tagged with another concept's misconception, a content item with no `prov:wasDerivedFrom` Source, a learner holding a field privacy.md does not allow;
   - the learner map query returning the expected mastery and readiness for the made-up learner.
   Run `uv run pytest stages/02_data-model/output` and watch every test fail.
4. Write `ontology.ttl`: our own terms in one namespace, reusing SKOS, PROV-O and xAPI wherever the spec says "based on". Every class and relation in the spec appears once, with a label and a one-line definition.
5. Write `shapes.ttl` (SHACL) and `queries/` (SPARQL for cycles, orphans, untagged questions, the learner map view) until the tests pass.
6. Write `named-graphs.md`: the IRI scheme for pack-version graphs, learner graphs and the proposed-content graph, and which process may write to each.
7. Run `uv run pytest stages/02_data-model/output` and `uv run pyright stages/02_data-model/output`. Both must be green before going on.
8. Write `model-summary.md`: one page Michael can read in five minutes, with every class, relation and named graph, and the choices the spec left open.
9. Hand off through the no-mistakes gate (working method): commit, write `handoff.md`, and let a fresh small driver agent run `/no-mistakes` with it as the intent. Never push to `origin` directly; anything that needs Michael is parked in `review.md`.

## Outputs
- `ontology.ttl`, `shapes.ttl`, `named-graphs.md`, `queries/`, `fixtures/`, `test_model.py`, `model-summary.md`, `handoff.md`, `review.md` (if anything is parked) -> `output/`

## Check
Michael reads `output/model-summary.md` and any parked findings in `output/review.md`, then writes `output/check.md`: `pass`, or `fail: <what to change>`. People design the map's structure, so this check is a person, not a script.
