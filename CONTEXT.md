---
type: pipeline
---
# Adaptive learning platform - the build

The flow: freeze the spec, model the graph, fill it with reviewed content, build the engine that reads it, then the app learners use.

| Stage | Job | Check |
|---|---|---|
| [01_spec](stages/01_spec/CONTEXT.md) | snapshot the spec into sections | Michael reads it |
| [02_data-model](stages/02_data-model/CONTEXT.md) | ontology, shapes, named graphs, queries | Michael signs off the model |
| [03_content-pipeline](stages/03_content-pipeline/CONTEXT.md) | draft, check, review, publish a pack | a maths teacher reviews the first pack |
| [04_learning-engine](stages/04_learning-engine/CONTEXT.md) | Python engine behind the REST API | tests and learner simulation pass |
| [05_app](stages/05_app/CONTEXT.md) | TS server, tutor, React app | Michael does one full session |

Each stage's own `CONTEXT.md` holds its inputs, process, outputs and check. 04 needs only 02 (it tests on 02's fixtures), so 03 and 04 can run side by side once 02 passes; 05 needs both.

- Factory (stable, every run): `stages/01_spec/output/` (the spec) and [`_shared/conventions.md`](_shared/conventions.md).
- Product (new each run): each later stage's `output/`, and each pack's folder under `packs/`.
- Source of truth: the spec doc, https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ. The files in `01_spec/output/` are a snapshot of it; a decision changes in the doc first.

Status is whatever exists: a stage is complete when its `output/` holds its artifacts and `output/check.md` starts with `pass`. The `.gitkeep` that holds an empty `output/` does not count.

Code lives in each stage's `output/` until it moves to a git repository; when it does, the stage's Outputs list names the repository path instead.
