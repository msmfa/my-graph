HANDOFF: INTENT

# Stage 02: the data model

Branch `stage-02-data-model`. Everything is under `stages/02_data-model/output/`, plus `uv.lock` and one line in `.gitignore` at the root.

## What this branch is for

It turns the data model in the spec (`stages/01_spec/output/data-model.md`, with the content pipeline, learning approach and privacy sections) into an RDF model that later stages load and build on:

- `ontology.ttl`: our own terms in one namespace, on SKOS, PROV-O and the xAPI ontology where the spec says "based on".
- `shapes.ttl`: SHACL shapes saying what each kind of thing must and may hold. Every shape is closed.
- `queries/`: SPARQL checks for rules that look across nodes, and the learner map view.
- `named-graphs.md`: the graphs, the address scheme, who writes where, and which checks read which graphs.
- `fixtures/` and `test_model.py`: a made-up pack and learner that pass, 71 broken files that each break one rule, and the tests.
- `model-summary.md`: the five-minute read for Michael, with the choices the spec left open.
- `cross_check.py` and `cross-check/`: a rerun of every query on RDF4J.

No runtime code is in this stage. The rules about which graphs a check reads are written in `named-graphs.md` and mirrored by helpers in the test file; stages 03 and 04 implement them.

## What a reviewer should try to break

1. **Privacy.** A learner graph holds only what `privacy.md` allows. Nothing outside a learner's graph names that learner by address, so deleting a learner is dropping one graph. A pack graph, which is public, holds no learner data and nothing about staff beyond a kind and a label.
2. **Content integrity.** No prerequisite cycles, no orphan concepts, every question has a wrong answer tagged with a misconception of a concept it assesses, every content item has a source, and nothing is published unless a person accepted or edited a named drafting run.
3. **The learner map.** Mastered means the estimate says the learner can explain, apply and retain. Ready means not mastered and every direct prerequisite mastered.
4. **The tests themselves.** Each rule should have a test that fails when the rule is removed or loosened.

## How to check it

From the workspace root:

- `uv run pytest stages/02_data-model/output` gives 564 passed.
- `uv run pyright stages/02_data-model/output` gives 0 errors.
- The RDF4J cross-check (needs Java 17 and Maven; the two commands are at the top of `cross_check.py`) gives 1,584 query runs over 72 sets of fixtures with 0 differences from rdflib, and 0 statements mentioning the learner after their graph is dropped.

## How it was built, including where the method slipped

- **First pass, tests first.** Fixtures and tests were committed before any model (commit 17371dc): 40 of 44 tests failed. The 4 that passed only inspect the fixtures. The model followed (5bed706).
- **A slip.** The per-field tests and 4 broken fixtures in commit 0613ce0 were written in the same commit as the rules they test, so they were never seen failing. That commit's message also undersells what it holds.
- **Adversarial review, round 1** (Claude Opus 5.5, xhigh effort, given the code and told to break it): 2 blockers and 8 should-fix findings. The worst: personal data could sit on agent nodes in a public pack graph, and the drafting software could "review" its own work. The tests were weak because they read their expectations from the shapes they were testing. Fixed in e44bc33. In that round the broken fixtures were written first, but the shapes and queries were changed before the expected findings were written down, so those tests passed on their first run.
- **Adversarial review, round 2** (same reviewer settings, fresh context): 2 blockers and 7 should-fix findings. The software reviewer could still pass by also being typed as a person; a learner's id could be written into a pack at a look-alike address; the approaches graph and the catalog had no checks of their own; nothing recorded which pack version a learner saw; a correction to a published item could not be drafted; 13 loosened rules went unnoticed by the tests. For this round the fixtures and tests were written first and seen failing (121 failures), then the model was changed (b78ff21).
- **Adversarial review, round 3:** see `check.md`.
- **A test of the tests.** A script removes or loosens one rule at a time in a copy and reruns the suite. The result is in `check.md`. The script is not in the repository.

## What was not run

- **GraphDB itself.** It could not be downloaded in the build sandbox. RDF4J, the query engine inside GraphDB, stood in for it. Loading these files into a real GraphDB with reasoning off is the first job of whichever stage first starts one.
- **SHACL on a second engine.** The shapes are checked by pyshacl only. That is also how they will run in the product (in our own code), so this matters less than the queries.
- **The no-mistakes gate.** It lives on Michael's Mac and this branch was built in the cloud. The branch is on GitHub, waiting for the gate; no pull request is open.

## Not in the model yet

Each belongs to a later stage, which should add it to the ontology and shapes with tests.

- **Stage 03, content pipeline**
  - the result of the SymPy check on each answer, and the answer in a form SymPy can read;
  - a learner's report of a mistake in the content, kept free of anything that names the learner once it reaches a pack graph;
  - proof that a reviewed item has not changed since its review (a fingerprint stored on the review);
  - softer warnings about a pack that is valid but thin: a topic with no concepts, a concept with no question, a group of concepts cut off from the rest;
  - a list of every version of a pack ever published, if listing graphs by name is not enough.
- **Stage 04, learning engine**
  - decisions other than the choice of teaching approach (what to study next, when to review, how hard a question). The spec wants a plain-English why for every engine decision; `Decision` today requires a chosen approach;
  - the parts of the reward (delayed recall, transfer, hint use) and the attempts they came from, so the weights can be retuned. Today `lp:reward` is one number with no bounds;
  - per-learner settings of the scheduler and the approach chooser, the snapshot of what the chooser knew at each decision, and the shared "learners like you" starting values. If any of it lives outside the learner graph, deleting a learner must deal with it;
  - per-concept BKT settings (chance of a guess, of a slip, of learning);
  - a preference correction in a form the engine can act on (today it is free text);
  - moving a learner's estimates and memory states to a new pack version when a pack is republished.
- **Later**
  - prerequisites that cross from one pack to another;
  - labels in more than one language.

Smaller things left as they are: an attempt's `lp:during` decision need not be about the same concept as its question (mixed practice); the names inside pack addresses are free; the cross-check covers the good fixtures and every broken fixture but not the variations the tests build in memory.

## Open items for Michael

None of these blocked the build. Each is a choice made on his behalf that he may want to change.

1. **The base address.** `https://learning-platform.example/` is a placeholder. A domain he owns is needed before real data is stored.
2. **The starter list of accommodations** (shorter sessions, frequent breaks, extra time, reduced text density, read aloud, low-distraction layout) needs his eye.
3. **May a person review their own draft?** Allowed today, because a founder writing content by hand would otherwise need a second person. Software can never review.
4. **Reviewer labels.** A pack is public, so the review screen should label reviewers by role or pseudonym, not by name. No check can enforce this.
5. **The gate.** This branch has not been through no-mistakes on his Mac.
