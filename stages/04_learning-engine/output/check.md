pass

Signed off by the builder (Claude Fable 5.2, high effort) under Michael's delegation: he asked for stage sign-offs to be handled for him so the build keeps going, on green tests, a clean type check and a clean adversarial review. Michael has not read `simulation-report.md` or `review.md` yet. Nothing here stops him changing a choice: the 22 items parked for him are in `review.md`, and item 5 is the one to read first.

What the sign-off rests on:

- `uv run pytest stages/04_learning-engine/output/engine`: 554 passed.
- `uv run pyright stages/04_learning-engine/output`: 0 errors. `uv run ruff check`: clean.
- `openapi.json` is what the app serves (a test compares them), with the spec's 11 endpoints.
- The simulation (`simulation-report.md`): in the varied world the chooser beats always using the default on delayed recall, 0.612 against 0.543, in 10 runs out of 10, and beats choosing at random (0.570).
- Adversarial review by Claude Opus 5.5 at xhigh effort, with a fresh context each time and told to break the work: seven rounds. The first found 2 blockers; none since. Rounds two to six each found sentences told to learners that were untrue in some state, and each was fixed test first. The seventh ended "CLEAN": nothing that has to be fixed, and four small points. Those four were applied afterwards and have not been reviewed again; one changes code (an answer stamped by a slow device clock), with its own test.

What it does not rest on (details in `handoff.md`):

- The simulation result holds only where the default approach suits fewer than about four learners in ten. Where the default suits most learners, always using it does better than the chooser. Which of these the real world is, nobody knows yet (`review.md`, items 5 and 6).
- GraphDB itself has never been run against this engine, and the container and compose files have never been started. Docker does not run in the cloud sandbox; a stand-in written from the RDF4J documentation was used (`review.md`, items 2 and 18).
- The no-mistakes gate has not run on this branch, so there is no pull request. It runs on Michael's Mac, after stage 02 has been through it.
- "Every sentence of the why is true" is tested state by state and by random driving, not proved. Six rounds each found a state the tests had missed before one found none.
