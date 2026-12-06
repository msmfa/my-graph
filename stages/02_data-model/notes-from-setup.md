# 02_data-model - notes from the setup session

A short handoff from the session that set up this workspace to the builder of stage 02. These notes are suggestions, not decisions: the contract (`CONTEXT.md`) and the spec win where they differ, and anything chosen here belongs in `output/model-summary.md`.

## Done

- Stage 01 passed (Michael's go-ahead, `../01_spec/output/check.md`).
- `pyproject.toml` at the workspace root: one uv project with `rdflib` and `pyshacl` (group `data-model`), `pytest` and `pyright` (group `dev`). `uv sync` works; `uv run pytest stages/02_data-model/output` and `uv run pyright stages/02_data-model/output` are the commands.
- No code, tests or fixtures were written. Stage 02 starts from step 1 of the contract.

## Not done yet

- The `my-graph` GitHub repository does not exist yet (Michael is creating it). The setup session will push this workspace to it. Don't start a worktree until that's done, and don't push anywhere yourself.
- The no-mistakes gate is not installed. Michael does that from `../../setup/no-mistakes.md`.

## Suggested shape (one way to start; change it if the tests argue otherwise)

- One namespace with prefix `lp:`. The IRI is open: `https://w3id.org/my-graph/lp#` would need registering, so record whatever you choose.
- `lp:SubjectPack` as a `skos:ConceptScheme`, with concepts `skos:inScheme` their pack. Topics are `lp:Concept`s linked by `skos:broader`.
- Questions hold `lp:AnswerOption` nodes (`lp:isCorrect`, `lp:reveals` a Misconception). That makes "every wrong option reveals a misconception of the assessed concept" a SHACL-SPARQL constraint.
- Teaching dimensions as properties on `lp:TeachingApproach` (concrete or abstract first, step size, Socratic or direct, interest analogies, contrasting cases, erroneous examples, interleaving dose, session length).
- `lp:Learner` as a closed SHACL shape, so any field privacy.md does not allow fails validation.
- Attempts as `lp:Attempt` under the xAPI ontology's statement class (`https://w3id.org/xapi/ontology#`), carrying an xAPI verb IRI.
- `lp:ProfileCorrection` for the learner's corrections ("I know this", "no sport analogies"). The spec treats them as evidence but lists no class for them.
- Fixture topic: Year 12 differentiation only, as in the pack brief. No chain rule, since that is Year 13.
