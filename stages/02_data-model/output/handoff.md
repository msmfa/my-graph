HANDOFF: INTENT

# Stage 02: the data model

Branch `stage-02-data-model`. Everything is under `stages/02_data-model/output/`, plus `uv.lock` and one line in `.gitignore` at the root.

## What this branch is for

It turns the data model in the spec (`stages/01_spec/output/data-model.md`, with the content pipeline, learning approach and privacy sections) into an RDF model that later stages load and build on:

- `ontology.ttl`: our own terms in one namespace, on SKOS, PROV-O and the xAPI ontology where the spec says "based on".
- `shapes.ttl`: SHACL shapes saying what each kind of thing must and may hold. Every shape is closed.
- `queries/`: SPARQL checks for rules that look across nodes, and the learner map view.
- `named-graphs.md`: the graphs, the address scheme, who writes where, and which checks read which graphs.
- `fixtures/` and `test_model.py`: a made-up pack and learner that pass, 96 broken files that each break one rule, and the tests.
- `model-summary.md`: the five-minute read for Michael, with the choices the spec left open. `review.md`: the choices parked for him.
- `cross_check.py` and `cross-check/`: a rerun of every query on RDF4J.

No runtime code is in this stage. The rules about which graphs a check reads are written in `named-graphs.md` and mirrored by helpers in the test file; stages 03 and 04 implement them.

## What a reviewer should try to break

1. **Privacy.** A learner graph holds only what `privacy.md` allows. Nothing outside a learner's graph names that learner by address, so deleting a learner is dropping one graph. A pack graph, which is public, holds no learner data and nothing about staff beyond a kind and a label. Addresses have a fixed form, so none can reach into another graph. The checks fix the form and cannot judge what an address spells: they cannot keep a name out of a learner's id (`l_janesmith` passes), a date out of a record's number (`20100314` passes), or either out of the words of a name in a pack or of an approach; an estimate's or memory state's address repeats a pack's. So the engine must make ids at random and number records by counting, and names in packs and of approaches are the pipeline's and the reviewer's to choose (`named-graphs.md`, "IRIs of the things inside").
2. **Content integrity.** No prerequisite cycles, no orphan concepts, every question has a wrong answer tagged with a misconception of a concept it assesses, every content item has a source, and nothing passes the publish check unless a review that names a person accepted or edited one named drafting run.
3. **The learner map.** Mastered means the estimate says the learner can explain, apply and retain. Ready means not mastered and every direct prerequisite mastered.
4. **The tests themselves.** Each rule should have a test that fails when the rule is removed or loosened.

## How to check it

From the workspace root:

- `uv run pytest stages/02_data-model/output` gives 684 passed.
- `uv run pyright stages/02_data-model/output` gives 0 errors.
- The RDF4J cross-check (needs Java 17 and Maven; the two commands are at the top of `cross_check.py`) gives 2,208 query runs over 92 sets of fixtures with 0 differences from rdflib, and 0 statements mentioning the learner after their graph is dropped.

## How it was built, including where the method slipped

- **First pass, tests first.** Fixtures and tests were committed before any model (commit 17371dc): 40 of 44 tests failed. The 4 that passed only inspect the fixtures. The model followed (5bed706).
- **A slip.** The per-field tests and 4 broken fixtures in commit 0613ce0 were written in the same commit as the rules they test, so they were never seen failing. That commit's message also undersells what it holds.
- **Adversarial review, round 1** (Claude Opus 5.5, xhigh effort, given the code and told to break it): 2 blockers and 8 should-fix findings. The worst: personal data could sit on agent nodes in a public pack graph, and the drafting software could "review" its own work. The tests were weak because they read their expectations from the shapes they were testing. Fixed in e44bc33. In that round the broken fixtures were written first, but the shapes and queries were changed before the expected findings were written down, so those tests passed on their first run.
- **Adversarial review, round 2** (same reviewer settings, fresh context): 2 blockers and 7 should-fix findings. The software reviewer could still pass by also being typed as a person; a learner's id could be written into a pack at a look-alike address; the approaches graph and the catalog had no checks of their own; nothing recorded which pack version a learner saw; a correction to a published item could not be drafted; 13 loosened rules went unnoticed by the tests. For this round the fixtures and tests were written first and seen failing (121 failures), then the model was changed (b78ff21).
- **Adversarial review, round 3** (same settings, fresh context): 2 blockers and 4 should-fix findings, all in what round 2 had added. The rule for laying drafts over the live pack let a draft delete or change reviewed content unseen; a learner record could name a pack version nobody published and so skip the checks against the pack; addresses were checked by their beginning only, so `..` segments got through; four rules had no test; times without a time zone were accepted. Tests first again (148 failures), then the model. The draft-overlay rule was taken out of this stage: how a candidate pack is built from drafts is stage 03's to design, with the traps listed below.
- **Adversarial review, round 4** (same settings, fresh context): 1 blocker and 2 should-fix findings. A learner's id could still be used as the name of an approach or of a pack in the catalog; nothing said the proposed-content graph may not name a learner; "NaN" and "Infinity" were accepted as numbers. Tests first (133 failures), then the model. Learner ids now have a form (`l_…`) that no name can have, so the rule holds in every graph without a check of its own.
- **Adversarial review, round 5** (same settings, fresh context): no blockers, 4 should-fix findings and 3 minor ones. Checking a learner against a pack version that none of their records name passed in silence; the white-space rules of the approaches graph and the catalog had no test; two sentences here and in `model-summary.md` claimed more than the checks deliver (that no address can carry a name; the checks only fix an address's form, see "Privacy" above); this file pointed at a `check.md` that did not exist yet. Tests first (8 failures), then the queries. Two confirming reviews of the fixes each found the corrected privacy sentence still claimed too much. It now says only what the checks do: they fix an address's form. The learner map now names its learner on every row and builds each row from that learner's records alone.
- **A test of the tests.** A script removes or loosens one rule at a time in a copy and reruns the suite; a change the suite does not notice marks a rule with no real test. The script is not in the repository. Loosening rules (56 changes, run after round 4; it changes `shapes.ttl`, `pack-graph-strays.rq` and `learner-graph-strays.rq`, none of which has changed since): none went unnoticed. Removing one line of a check query at a time (208 changes, run on the queries as they are now): 10 went unnoticed, all in `pack-iris.rq`. Nine were the address forms of single kinds of pack content and one was the rule that an address starts with the pack's address and does not merely contain it. Twelve tests (one for each kind) and a broken fixture were added, and each was checked by hand: with its line removed in a copy, the new test fails. The four fixtures added for round 5 were checked the same way. The whole run was not repeated after that. Removing one rule of the shapes at a time (428 changes) has only been run part-way, about 180 changes, with none unnoticed.

## What was not run

- **GraphDB itself.** It could not be downloaded in the build sandbox. RDF4J, the query engine inside GraphDB, stood in for it. Loading these files into a real GraphDB with reasoning off is the first job of whichever stage first starts one.
- **The whole test of the tests.** The run that removes each rule of the shapes in turn has not been finished, and the run over the check queries was not repeated after its last tests were added (see above).
- **SHACL on a second engine.** The shapes are checked by pyshacl only. That is also how they will run in the product (in our own code), so this matters less than the queries.
- **The no-mistakes gate.** It lives on Michael's Mac and this branch was built in the cloud. So the gate has not run on this branch, and no pull request is open.

## Not in the model yet

Each belongs to a later stage, which should add it to the ontology and shapes with tests.

- **Stage 03, content pipeline**
  - the result of the SymPy check on each answer, and the answer in a form SymPy can read;
  - a learner's report of a mistake in the content. In the proposed-content graph it is the item and the words only, never the learner's id or address (the report can be tied to the learner inside the learner's own graph), so that deleting a learner stays one dropped graph;
  - softer warnings about a pack that is valid but thin: a topic with no concepts, a concept with no question, a group of concepts cut off from the rest.
- **Stage 03 must also guarantee what the store cannot.** The checks read what a graph says, not who wrote it or when. Found while reviewing this stage:
  - *Who wrote a review.* Nothing stops the drafting step writing a review that names a person. Give the drafting step and the review screen separate write access, and take reviewers from a list the drafting step cannot write.
  - *Change after review.* A reviewed item can be reworded and still point at its old review. Store a fingerprint of the item and its parts on the review, and check it when publishing.
  - *Building the candidate pack.* When drafts are combined with the live version: a draft must not restate the pack itself; a draft may only replace an item of the same kind at the same address, together with that item's own wrong answers or blocks; a wrong answer or block is never replaced without its question or material; a drafted item must be generated by a drafting run or review made for that draft, not an older one; sources and agents are added, not rewritten. Each of these needs a test in stage 03.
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

Smaller things left as they are: an attempt's `lp:during` decision need not be about the same concept as its question (mixed practice); the words used for names inside pack addresses are free; text made only of invisible characters counts as text; a duration may be zero or any longer length and a reward any plain number; the tests read values after the library has tidied how they are written, so the rule that the tidied graph is what gets stored (`named-graphs.md`, rule 6) is stage 03's and 04's to follow; the cross-check covers the good fixtures and every broken fixture except the five whose addresses end in a line break (RDF4J refuses to load those at all), and not the variations the tests build in memory.

## Open items for Michael

Parked in `review.md`. None of them blocked the build.
