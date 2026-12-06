pass

Signed off by the builder (Claude Fable 5.2, high effort) under Michael's delegation: he asked for stage sign-offs to be handled for him so the build keeps going, on green tests, a clean type check and a clean adversarial review. Michael has not read `model-summary.md` yet. Nothing here stops him changing a choice: the choices the spec left open are listed there, and the six items parked for him are in `review.md`.

What the sign-off rests on:

- `uv run pytest stages/02_data-model/output`: 684 passed.
- `uv run pyright stages/02_data-model/output`: 0 errors.
- The RDF4J cross-check: 2,208 query runs over 92 sets of fixtures, 0 differences from rdflib.
- Adversarial review by Claude Opus 5.5 at xhigh effort, with a fresh context each time and told to break the work: five full rounds, then three confirming passes over the fixes for round 5. The last pass ended "VERDICT: clean": no blockers, nothing that needed fixing, and four small wording points. Those four were applied afterwards and have not been reviewed again; they change comments and document sentences only.

What it does not rest on (details in `handoff.md`):

- The no-mistakes gate has not run on this branch. It runs on Michael's Mac.
- GraphDB itself has not been run; RDF4J, its query engine, stood in.
- The test of the tests is complete for the check queries and for loosened rules, and only part-way for removing each rule of the shapes.
