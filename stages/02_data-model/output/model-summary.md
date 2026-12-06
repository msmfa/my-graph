# The data model in five minutes

Stage 02 turns the spec's data model into files a graph database can load and that every later stage builds on. This page lists what is in it and the choices the spec left open.

## What exists

| File | What it is |
|---|---|
| `ontology.ttl` | the list of terms: 20 kinds of thing, 14 fixed lists of values, 67 fields and relations. Each has a label and a one-line definition |
| `shapes.ttl` | what each kind of thing must and may hold (SHACL). Every shape refuses any field it does not list |
| `queries/pack-checks/` | 8 checks on a pack: prerequisite cycles, orphan concepts, untagged questions, mis-tagged wrong answers, stray nodes, topic loops, duplicate block positions, more than one pack |
| `queries/publish-checks/` | 1 check run only when publishing: nothing unreviewed or rejected |
| `queries/learner-checks/` | 3 checks on a learner graph: stray nodes, more than one learner, duplicate estimates |
| `queries/views/learner-map.rq` | the learner map: for each concept, the mastery probability, whether it is mastered, whether it is ready to learn, and when its next review is due |
| `named-graphs.md` | which graphs exist, how they are named, who may write to each |
| `fixtures/` | a made-up 8-concept differentiation pack and one made-up learner that pass everything, and 27 broken files that each fail one named check |
| `test_model.py` | 319 tests |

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
| TeachingApproach | own | one setting on each of 9 dimensions (below) |
| TeachingMaterial | own | the concept it **teaches**, the approach it is **using**, its type, its ordered content blocks |
| ContentBlock | own | position, kind (which renderer shows it), body |
| Source | `prov:Entity` | citation, licence, passage |
| DraftingActivity, ReviewActivity | `prov:Activity` | who, when; a review also holds its decision (accepted, edited, rejected) |

Every concept, misconception, question and teaching material `prov:wasDerivedFrom` at least one Source and `prov:wasGeneratedBy` exactly one activity.

**In a learner graph**

| Kind | Based on | Holds |
|---|---|---|
| Learner | `prov:Agent` | pseudonymous id, age band, stated interests, accommodations. Nothing else is allowed |
| Accommodation | own | the adjustment, who set it (learner, parent or teacher), when |
| Attempt | xAPI statement | **by** a learner, **about** a question, **during** a decision; the answer, right or wrong, time taken, confidence, hints used, explanation score, error type, misconception shown |
| MasteryEstimate | own | BKT probability for one concept, whether the learner can explain, apply and retain it, when, and the evidence |
| MemoryState | own | FSRS stability and difficulty for one concept, last and next review |
| Decision | `prov:Activity` | the chosen approach, the alternatives, the plain-English why, the reward once known |
| ProfileCorrection | own | what the learner told us, its kind, the concept it is about |

**Teaching dimensions:** concrete or abstract first; step size (small, medium, large); Socratic or direct; interest analogies (yes or no); contrasting cases (yes or no); erroneous examples (yes or no); interleaving (none, light, heavy); pacing (slow, steady, fast); session length (short, medium, long).

## Named graphs

One graph per pack version, one per learner, one per pack for proposed content, plus a small catalog graph (which pack version is live) and the ontology graph. Details and write rules are in `named-graphs.md`. Deleting a learner is dropping one graph; a test proves nothing else mentions them.

## How "mastered" and "ready" work

- A concept is **mastered** when its mastery estimate says the learner can explain it, apply it and retain it: the spec's three-part definition, stored as three yes-or-no fields that the engine sets. The BKT probability is stored beside them and is not the test for mastery.
- A concept is **ready** when it is not mastered and every one of its direct prerequisites is. A concept with no prerequisites is ready from the start.

## Choices the spec left open

These were decided here so the build could go on. Each can be changed; the later a change comes, the more it costs.

1. **Base IRI.** A placeholder, `https://learning-platform.example/`. It needs a domain you own before real data is stored.
2. **Topics are their own kind.** The spec has concepts under broader concepts. Here a Topic groups concepts but is not taught or tested, so checks such as "every concept has a place among the prerequisites" do not trip over headings.
3. **Wrong answers are their own kind**, one per expected wrong answer, each tagged with the misconceptions it reveals. A tag must belong to a concept the question assesses. Every question needs at least one tagged wrong answer, explain questions included.
4. **Difficulty is 1 to 5**, judged by the reviewer. The engine can learn a measured difficulty from attempts later.
5. **The settings on each teaching dimension** (for example three step sizes) and the split of "pacing and session length" into two dimensions.
6. **Accommodations name an adjustment, never a diagnosis** ("shorter sessions", not "ADHD"), from a starter list of six: shorter sessions, frequent breaks, extra time, reduced text density, read aloud, low-distraction layout. This keeps health data out of the graph. The list needs your eye.
7. **Age bands:** 13 to 15, 16 to 17, 18 and over. No date of birth is stored.
8. **An attempt's decision is optional**, because a diagnostic question is answered before any teaching decision.
9. **Profile corrections are a kind of their own** with three types: "I know this", "I don't know this", and a change of preference. The spec names corrections but lists no class for them.
10. **One current mastery estimate and memory state per concept.** History can be rebuilt from attempts.
11. **Provenance pattern.** A published item was generated by its review activity, and the review points back to the drafting run. A drafted item in the proposed graph was generated by the drafting run.
12. **Two extra graphs** the spec does not list: the catalog and the ontology. Proposed content has one graph per pack.
13. **Validation runs in our code**, not inside GraphDB (see `named-graphs.md`, rule 4).
14. **Maths is plain text for now** (`6x + 4`). Stage 03 decides how each answer is also stored in a form SymPy can check.
15. **xAPI.** The xAPI ontology has terms for the result and the time of a statement, which are used as they are (`xapi:success`, `xapi:response`, `xapi:duration`, `xapi:timeStamp`). It has none for actor, verb and object, so those are `lp:by`, `lp:about` and a fixed "answered" verb recorded once on the Attempt class.
16. **Pseudonymous ids** look like `l-7f3k9q2m`, so an email address or a name can never be used as one.

## Not in the model yet

- A learner's report of a mistake in the content ("this answer is wrong"). Stage 03 owns the review queue and should add it.
- Per-learner settings of the scheduler and the approach chooser (FSRS parameters, the bandit's memory). Stage 04 decides whether they live in the learner graph; if they live anywhere else, deleting a learner must delete them too.
- Prerequisites that cross from one pack to another.
- Labels in more than one language.

## What has and has not been run

- `uv run pytest stages/02_data-model/output`: 319 passed. `uv run pyright stages/02_data-model/output`: 0 errors.
- Every query was also run on RDF4J 5.1, the query library GraphDB is built on, over named graphs with a second learner in the same store. The results matched, and the second learner did not leak into the first learner's map.
- **Not run: GraphDB itself.** It could not be downloaded in the build sandbox. Loading these files into a real GraphDB is the first job of whichever stage first starts one.
