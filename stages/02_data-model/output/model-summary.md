# The data model in five minutes

Stage 02 turns the spec's data model into files a graph database can load and that every later stage builds on. This page lists what is in it and the choices the spec left open.

## What exists

| File | What it is |
|---|---|
| `ontology.ttl` | the list of terms: 20 kinds of thing, 14 fixed lists of values, 68 fields and relations. Each has a label and a one-line definition |
| `shapes.ttl` | what each kind of thing must and may hold (SHACL). Every shape refuses any field it does not list |
| `queries/pack-checks/` | 9 checks on a pack: prerequisite cycles, orphan concepts, untagged questions, mis-tagged wrong answers, a wrong answer equal to the right one, stray nodes, topic loops, duplicate block positions, more than one pack |
| `queries/publish-checks/` | 1 check run when publishing: nothing unreviewed or rejected |
| `queries/learner-checks/` | 4 checks on a learner graph alone: stray nodes, more than one learner, duplicate estimates, anything outside the learner's own address |
| `queries/learner-pack-checks/` | 2 checks on a learner graph read with its pack: pointers to content that is not there, and an attempt blamed on a misconception its question cannot show |
| `queries/views/learner-map.rq` | the learner map: for each concept, the mastery probability, whether it is mastered, whether it is ready to learn, and when its next review is due |
| `named-graphs.md` | which graphs exist, how they are named, who may write to each, which checks read which graphs |
| `fixtures/` | a made-up 8-concept differentiation pack, two teaching approaches and one made-up learner that pass everything, and 52 broken files that each fail a named check |
| `test_model.py` | 435 tests |

## Kinds of thing

**In a pack graph**

| Kind | Based on | Holds |
|---|---|---|
| SubjectPack | `skos:ConceptScheme` | title, slug, version |
| Topic | `skos:Concept` | label, the broader topic it sits under |
| Concept | `skos:Concept` | label, definition, topic, pack, the concepts it **requires** |
| Misconception | own | name, description, the one concept it is a **misconceptionOf** |
| Question | own | prompt, correct answer, difficulty 1 to 5, type (recall, apply, transfer, explain), the concepts it **assesses**, its wrong answers |
| WrongAnswer | own | the wrong answer's text and the misconceptions it **reveals** |
| TeachingMaterial | own | the concept it **teaches**, the approach it is **using**, its type, its ordered content blocks |
| ContentBlock | own | position, kind (which renderer shows it), body |
| Source | `prov:Entity` | citation, licence, passage |
| DraftingActivity, ReviewActivity | `prov:Activity` | who, when; a review also holds its decision (accepted, edited, rejected) and the drafting run it reviewed |
| Agent (person, software, organisation) | PROV-O | one label, nothing else |

Every topic, concept, misconception, question and teaching material `prov:wasDerivedFrom` at least one Source and `prov:wasGeneratedBy` exactly one activity. To be published, that activity must be a review that accepted or edited the item, carried out by a person (never by software), of a named drafting run. Wrong answers and content blocks are parts of a question or a material and are reviewed with it.

**In the approaches graph**

| Kind | Holds |
|---|---|
| TeachingApproach | one setting on each of 9 dimensions: concrete or abstract first; step size (small, medium, large); Socratic or direct; interest analogies (yes or no); contrasting cases (yes or no); erroneous examples (yes or no); interleaving (none, light, heavy); pacing (slow, steady, fast); session length (short, medium, long) |

**In a learner graph**

| Kind | Based on | Holds |
|---|---|---|
| Learner | `prov:Agent` | pseudonymous id, age band, stated interests, accommodations. Nothing else is allowed |
| Accommodation | own | the adjustment, who set it (learner, parent or teacher), when |
| Attempt | xAPI statement | **by** a learner, **about** a question, **during** a decision; the answer, right or wrong, time taken, confidence, hints used, explanation score, error type, misconception shown |
| MasteryEstimate | own | BKT probability for one concept, whether the learner can explain, apply and retain it, when, and the attempts that are the evidence |
| MemoryState | own | FSRS stability and difficulty for one concept, last and next review |
| Decision | `prov:Activity` | the chosen approach, the alternatives, how likely the chooser was to pick it, the plain-English why, the reward once known |
| ProfileCorrection | own | what the learner told us, its kind, the concept it is about |

A wrong attempt is either a conceptual error, which must name the misconception shown, or a slip or not yet classified, which must not. A right attempt has neither.

## Named graphs

One graph per pack version, one per learner, one per pack for proposed content, one for teaching approaches, plus a small catalog graph (which pack version is live) and the ontology graph. Details and write rules are in `named-graphs.md`. Deleting a learner is dropping one graph; a test proves nothing else mentions them.

## How "mastered" and "ready" work

- A concept is **mastered** when its mastery estimate says the learner can explain it, apply it and retain it: the spec's three-part definition, stored as three yes-or-no fields that the engine sets. The BKT probability is stored beside them and is not the test for mastery. The made-up learner's mastered concepts each have the evidence the spec asks for (a scored explanation, a right answer on an apply or transfer question, and a right answer after a gap), and a test checks that.
- A concept is **ready** when it is not mastered and every one of its direct prerequisites is. A concept with no prerequisites is ready from the start.
- The map returns facts, not a status word. "Shaky" (the spec's word for started but not secure) is a concept with an estimate that is not mastered; the app can show it from the map's columns.

## Choices the spec left open

These were decided here so the build could go on. Each can be changed; the later a change comes, the more it costs.

1. **Base IRI.** A placeholder, `https://learning-platform.example/`. It needs a domain you own before real data is stored.
2. **Topics are their own kind.** The spec has concepts under broader concepts. Here a Topic groups concepts but is not taught or tested, so checks such as "every concept has a place among the prerequisites" do not trip over headings. A topic still needs a source and a review.
3. **Wrong answers are their own kind**, one per expected wrong answer, each tagged with the misconceptions it reveals. A tag must belong to a concept the question assesses. Every question needs at least one tagged wrong answer, explain questions included.
4. **Difficulty is 1 to 5**, judged by the reviewer. The engine can learn a measured difficulty from attempts later.
5. **The settings on each teaching dimension** (for example three step sizes) and the split of "pacing and session length" into two dimensions.
6. **Teaching approaches are shared, in a graph of their own**, and never change once used (see `named-graphs.md`).
7. **Accommodations name an adjustment, never a diagnosis** ("shorter sessions", not "ADHD"), from a starter list of six: shorter sessions, frequent breaks, extra time, reduced text density, read aloud, low-distraction layout. This keeps health data out of the graph. The list needs your eye.
8. **Age bands:** 13 to 15, 16 to 17, 18 and over. No date of birth is stored.
9. **An attempt's decision is optional**, because a diagnostic question is answered before any teaching decision. An attempt's decision does not have to be about the same concept as its question, because mixed practice (interleaving) puts questions on older concepts inside a session on a new one.
10. **Profile corrections are a kind of their own** with three types: "I know this", "I don't know this", and a change of preference. The first two must name a concept. The spec names corrections but lists no class for them.
11. **One current mastery estimate and memory state per concept.** History can be rebuilt from attempts.
12. **Version is on the pack, not on each concept.** The spec lists a version on Concept. A pack version is published whole and never changed, so the pack's version already says which wording of a concept a learner saw.
13. **Provenance pattern.** A published item was generated by its review activity, and the review points back to the drafting run. A drafted item in the proposed graph was generated by the drafting run.
14. **Three extra graphs** the spec does not list: the catalog, the approaches and the ontology. Proposed content has one graph per pack.
15. **Validation runs in our code**, not inside GraphDB, and the GraphDB repository must have reasoning switched off (see `named-graphs.md`, rules 6 and 7).
16. **Maths is plain text for now** (`6x + 4`). Stage 03 decides how each answer is also stored in a form SymPy can check.
17. **xAPI.** The xAPI ontology has terms for the result and the time of a statement, which are used as they are (`xapi:success`, `xapi:response`, `xapi:duration`, `xapi:timeStamp`). It has none for actor, verb and object, so those are `lp:by`, `lp:about` and a fixed "answered" verb recorded once on the Attempt class.
18. **Pseudonymous ids** look like `l-7f3k9q2m`. The pattern refuses anything shaped like an email address or a full name. It cannot stop someone choosing `l-janesmith`, so the engine must generate ids at random and never accept one from a person.

## Not in the model yet

Each of these belongs to a later stage, which should add it to the ontology and shapes with tests.

- Stage 03, content pipeline:
  - the result of the SymPy check on each answer, and the answer in a form SymPy can read;
  - a learner's report of a mistake in the content ("this answer is wrong");
  - proof that a reviewed item has not changed since its review (a fingerprint of the item and its parts, stored on the review);
  - softer warnings about a pack that is valid but thin: a topic with no concepts, a concept with no question, a group of concepts cut off from the rest.
- Stage 04, learning engine:
  - per-learner settings of the scheduler and the approach chooser (FSRS parameters, the bandit's memory) and the snapshot of what the chooser knew at each decision. If any of it lives outside the learner graph, deleting a learner must delete it too;
  - the per-concept BKT settings (chance of a guess, of a slip, of learning).
- Later:
  - prerequisites that cross from one pack to another;
  - labels in more than one language.

## What has and has not been run

- `uv run pytest stages/02_data-model/output`: 435 passed. `uv run pyright stages/02_data-model/output`: 0 errors.
- As a test of the tests, each rule in `shapes.ttl` and each line of each query was removed in turn to see whether a test noticed. The results are in `handoff.md`.
- Every query was also run on RDF4J 5.1, the query library GraphDB is built on, over named graphs with a second learner in the same store. The results matched, and the second learner did not leak into the first learner's map.
- **Not run: GraphDB itself.** It could not be downloaded in the build sandbox. Loading these files into a real GraphDB, with reasoning off, is the first job of whichever stage first starts one.
