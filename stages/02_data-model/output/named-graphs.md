# Named graphs

A named graph is a labelled bucket of triples inside the one database. This page says which buckets exist, how they are named, who may write to each, and which checks read which.

## Base IRI

Every IRI starts with `https://learning-platform.example/`. That is a placeholder on a reserved test domain. It must be swapped for a domain we own before any real data is stored, because changing it later means rewriting every triple. It appears in `ontology.ttl`, `shapes.ttl`, the queries, the fixtures and the tests.

## The graphs

| Graph | IRI | Holds | Written by | Read by |
|---|---|---|---|---|
| Ontology | `…/graph/ontology` | `ontology.ttl` | deployment only | anyone |
| Catalog | `…/graph/catalog` | for each pack, every version ever published (`<pack> lp:publishedGraph <pack-version graph>`) and the one that is live (`<pack> lp:liveGraph <pack-version graph>`) | the content pipeline's publish step only | engine, server |
| Approaches | `…/graph/approaches` | every teaching approach, shared by all packs and all learners | the content pipeline only; an approach is added, never changed | everyone |
| Pack version | `…/graph/pack/{slug}/{version}` | one version of one subject pack: topics, concepts, misconceptions, questions, teaching materials, sources, the drafting and review activities and the agents that ran them | the publish step only, once; never changed afterwards | everyone, learners included |
| Proposed content | `…/graph/proposed/{slug}` | drafted content for one pack, waiting for review | the content pipeline. The drafting step writes drafted items and its own drafting run; only the review screen writes reviews and the people who made them | the content pipeline and reviewers only; never learners |
| Learner | `…/graph/learner/{pseudonymous id}` | one learner: profile, accommodations, attempts, mastery estimates, memory states, decisions, profile corrections | the learning engine only | the learning engine, on behalf of that learner |

`{slug}` is the pack's short name (`a-level-maths-y12-differentiation`), `{version}` is three numbers (`1.0.0`), and a pseudonymous id is `l_` followed by 8 to 32 lower-case letters and digits (`l_7f3k9q2m`).

## IRIs of the things inside

IRIs of pack content do not include the version, so a learner's history still points at the same concept after the pack is republished.

| Thing | IRI |
|---|---|
| Subject pack | `…/pack/{slug}` |
| Topic, concept, misconception, question, material, source | `…/pack/{slug}/topic/{name}`, `…/concept/{name}`, `…/misconception/{name}`, `…/question/{name}`, `…/material/{name}`, `…/source/{name}` |
| Wrong answer, content block | `…/pack/{slug}/question/{name}/wrong/{n}`, `…/pack/{slug}/material/{name}/block/{n}` |
| Drafting or review activity, agent | `…/pack/{slug}/activity/{name}`, `…/pack/{slug}/agent/{name}` |
| Teaching approach | `…/approach/{name}` |
| Learner | `…/learner/{id}` |
| A learner's attempts, decisions, corrections, accommodations | `…/learner/{id}/attempt/{n}`, `…/decision/{n}`, `…/correction/{n}`, `…/accommodation/{n}`, where `{n}` is a number |
| A learner's mastery estimate and memory state for a concept | `…/learner/{id}/mastery/{slug}/{concept name}`, `…/learner/{id}/memory/{slug}/{concept name}` |

A `{name}` is lower-case letters, digits and hyphens, like a slug. A learner's id has an underscore, so an id can never be a slug or a name, or part of one, in any graph. What is checked, and by which query:

- Every node in a pack graph has exactly the address its kind calls for, under `…/pack/{slug}/` with the pack's own slug, and points only at that pack's content, at an approach or at a term of the ontology (`pack-iris.rq`). So two packs cannot claim the same content, and an address cannot climb out of the pack with `..` or `%` tricks to a learner's address. A wrong answer sits under its own question's address and a content block under its own material's.
- A learner's address is built from their id. A numbered record (an attempt, decision, correction or accommodation) sits at exactly the learner's address, its kind and a number. An estimate or memory state sits at the learner's address, `mastery` or `memory`, and then the pack's slug and the concept's name, copied from the concept's own address (`learner-iris.rq`). So every address in a learner graph has a fixed form. The checks fix the form and cannot judge what an address spells. Two things are the engine's to choose well: the id (`l_janesmith` passes, so ids must be made at random) and a record's number (`20100314` passes, so records must be numbered by counting). The slug and concept name in an estimate's or memory state's address are the pack's words, which are not checked either (last point of this list). Two packs with a concept called `power-rule` do not collide. Pointers from a learner graph into a pack must have exactly the form of a question's, concept's, misconception's or approach's address (`shapes.ttl`).
- An approach's address is `…/approach/{name}` (`approach-graph-strays.rq`), and a pack's in the catalog is `…/pack/{slug}` (`catalog-strays.rq`).
- Nothing is left without an address: blank nodes are refused in pack and learner graphs. No address may have white space in it.
- The words chosen for a slug or a `{name}` are not checked. `concept/janes-favourite` would pass. Names are chosen by the content pipeline and seen by a reviewer.

**Why approaches have their own graph.** A learner's decisions point at approaches, and the approach chooser learns across packs. So an approach is described once, and once any pack or decision uses it, its settings never change. A different combination of settings is a new approach with a new name. A pack graph may not describe an approach itself (`pack-graph-strays.rq`).

## Rules

1. **A query always names its graphs.** No query in `queries/` mentions a graph. The caller chooses the graphs the query may see (`FROM` clauses, or the `default-graph-uri` parameter of the SPARQL protocol). Without that, GraphDB would search every graph at once, every learner's included. The graph store interface must refuse to run a query that names no graph.
2. **Learner data lives only in that learner's graph.** A learner graph points at pack content and approaches by address. The checks keep every address in the pack, approaches and catalog graphs away from learners, and keep a learner graph from pointing at another learner. So deleting a learner's data is one statement, `DROP GRAPH <…/graph/learner/{id}>`, plus deleting their logs. A test proves that nothing in the fixtures mentions the learner afterwards. The proposed-content graph must not name a learner either: whatever is written to it is first checked as part of a candidate pack (rule 10), which applies the same address rules, and a learner's report of a mistake is stored there as the item and the words only. What no check can read is free text: the wording of a source or a question could still quote a learner. Keeping that out is the reviewer's job, and stage 03's when it handles a report.
3. **No personal data about staff in a pack graph either.** A pack is public. The people and programs that drafted and reviewed it appear only as an address, one kind (a person or a piece of software, never both) and one label, and only if an activity names them. The label and the name in the agent's address should be a role or a pseudonym ("Reviewer A", `agent/reviewer-a`), not a person's name; a query cannot tell the two apart, so the review screen must write them that way.
4. **One learner per learner graph, one pack per pack graph, one live version per pack.** All checked (`several-learners.rq`, `several-packs.rq`, `catalog-strays.rq`).
5. **The name of a graph must match what is inside it.** A query never sees the name of the graph it is run over. So the code that writes must check two things itself: a learner graph named `…/graph/learner/{id}` holds the learner `…/learner/{id}`, and a pack-version graph's slug and version match `lp:slug` and `lp:version` inside it.
6. **Check before writing.** A graph is validated with `shapes.ttl` and its check queries before it is written (table below). Validation runs in our own code (pyshacl and the queries), not in GraphDB, so the graph store stays swappable and the rules are the same ones the tests run. If the validator itself fails, the write is refused. What is sent to the store is the graph that was validated, written out again by the same library, never the text it was read from: the library tidies how values are written (`+1` becomes `1`), and the store must hold the tidied form.
7. **No reasoning in the store.** The GraphDB repository should be created with inference off (the "empty" ruleset), so that it holds exactly what was written. Nothing here needs inference: data is typed with our own classes, plus `prov:Person` or `prov:SoftwareAgent` on agents. The checks have not been tried with inference on.
8. **Publishing is copying, then switching.** Reviewed items are copied from the proposed-content graph into a new pack-version graph; the graph must pass the pack checks and the publish check; then the new graph is added to the catalog's published versions and `lp:liveGraph` is switched to it. Older version graphs are kept, and stay listed.
9. **A learner's record names the pack version it was written against.** Every attempt, decision, mastery estimate and memory state, and every correction about a concept, holds `lp:packGraph <…/graph/pack/{slug}/{version}>`. Addresses of content do not change between versions, but content can be dropped or reworded. So:
   - the version a record names must be one the catalog lists as published (`unpublished-pack-versions.rq`), and a version of the same pack as the content it points at (`pack-version-mismatch.rq`);
   - a record is checked against the version it names and no other. To check a whole learner graph, run the learner-pack checks once for each version its records name. Republishing a pack does not turn a learner's history into errors;
   - the engine stamps a new record with the live version. When a pack is republished, moving estimates and memory states over to the new version is the engine's job. The learner map shows an estimate whatever version it was last written against.
10. **Drafted content is checked as the pack it would become.** The proposed-content graph is a workspace and is never checked by itself, because drafts point at live content. Stage 03 builds a candidate pack-version graph from the live version and the drafts, and the candidate must pass everything a published pack must. A correction has to take the place of the item it corrects; adding it beside the live item fails the shapes. How the candidate is built is stage 03's to design and test. `handoff.md` lists the traps found while reviewing this stage.
11. **Write values in the plain form.** Yes-or-no values as `true` or `false`, numbers as plain decimals (`0.62`; a Python `float` becomes an `xsd:double` and is refused, so use `Decimal`; `NaN` and `Infinity` are refused), and every time with its time zone (`2026-11-12T16:20:00Z`).

## Which checks run where

"Read together" means the caller hands the check all of those graphs at once.

| What is being checked | SHACL (`shapes.ttl`) reads | Queries | Queries read |
|---|---|---|---|
| A pack version, or a candidate for one, before it is published | the pack graph and the approaches graph | `pack-checks/` and `publish-checks/` | the pack graph alone |
| The approaches graph, before an approach is added | the approaches graph alone | `approach-checks/` | the approaches graph alone |
| The catalog, before the live version is switched | nothing | `catalog-checks/` | the catalog alone |
| A learner graph, by itself | the learner graph alone | `learner-checks/` | the learner graph alone |
| A learner graph, against the catalog | nothing | `learner-catalog-checks/` | the learner graph and the catalog |
| A learner graph, against the content it points at | nothing | `learner-pack-checks/` | the learner graph, one pack-version graph and the approaches graph; once for each version the learner's records name. If the pack in view is not one the records name (it is missing, empty, another pack or another version), `no-pack-in-view.rq` lists every record that names a pack version instead of passing in silence |
| The learner map | nothing | `views/learner-map.rq` | one pack-version graph and one learner graph. Each row names its learner and is built from that learner's records alone; with no learner in view there are no rows |

The pack queries read the pack graph without the approaches graph, so a pack that tries to describe an approach of its own is caught. Run on a candidate, the publish check lists every item that is not approved yet: not reviewed, or rejected.

**What the checks cannot see.** They check what a graph says, not who wrote it. A review must name a person, and an agent cannot be both a person and software; but nothing in the store can prove that the named person really made the decision, or that an item was not changed after its review. Both are the content pipeline's to guarantee (separate write access for the drafting step and the review screen; a fingerprint of the reviewed item). Free text is not read either (rule 2).

A check query returns one row per problem, with the offending node in `?node`. No rows means the check passes.
