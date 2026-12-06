# Named graphs

A named graph is a labelled bucket of triples inside the one database. This page says which buckets exist, how they are named, who may write to each, and which checks read which.

## Base IRI

Every IRI starts with `https://learning-platform.example/`. That is a placeholder on a reserved test domain. It must be swapped for a domain we own before any real data is stored, because changing it later means rewriting every triple. It appears in `ontology.ttl`, `shapes.ttl`, the queries, the fixtures and the tests.

## The graphs

| Graph | IRI | Holds | Written by | Read by |
|---|---|---|---|---|
| Ontology | `…/graph/ontology` | `ontology.ttl` | deployment only | anyone |
| Catalog | `…/graph/catalog` | one triple per pack: `<pack> lp:liveGraph <pack-version graph>` | the content pipeline's publish step only | engine, server |
| Approaches | `…/graph/approaches` | every teaching approach, shared by all packs and all learners | the content pipeline only; an approach is added, never changed | everyone |
| Pack version | `…/graph/pack/{slug}/{version}` | one version of one subject pack: topics, concepts, misconceptions, questions, teaching materials, sources, the drafting and review activities and the agents that ran them | the publish step only, once; never changed afterwards | everyone, learners included |
| Proposed content | `…/graph/proposed/{slug}` | drafted content for one pack, waiting for review | the content pipeline: the drafting step and the review screen | the content pipeline and reviewers only; never learners |
| Learner | `…/graph/learner/{pseudonymous id}` | one learner: profile, accommodations, attempts, mastery estimates, memory states, decisions, profile corrections | the learning engine only | the learning engine, on behalf of that learner |

`{slug}` is the pack's short name (`a-level-maths-y12-differentiation`), `{version}` is three numbers (`1.0.0`), and a pseudonymous id is `l-` followed by 8 to 32 lower-case letters and digits (`l-7f3k9q2m`).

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

What is checked, and by which query:

- Everything in a pack graph sits under `…/pack/{slug}/`, where `{slug}` is the pack's own, and points only at that pack's content, at an approach or at a term of the ontology (`pack-iris.rq`). So two packs cannot claim the same content, and a pack cannot name a learner by address.
- A learner's address is built from their id, every record sits under it, and a record's address is exactly its kind and a number, or for an estimate or memory state its concept's pack and name (`learner-iris.rq`). So an address cannot carry a name, a date or a diagnosis, and two packs with a concept called `power-rule` do not collide.
- The names inside a pack's addresses (`concept/{name}`) are not checked. They are chosen by the content pipeline and seen by a reviewer.

**Why approaches have their own graph.** A learner's decisions point at approaches, and the approach chooser learns across packs. So an approach is described once, and once any pack or decision uses it, its settings never change. A different combination of settings is a new approach with a new name. A pack graph may not describe an approach itself (`pack-graph-strays.rq`).

## Rules

1. **A query always names its graphs.** No query in `queries/` mentions a graph. The caller chooses the graphs the query may see (`FROM` clauses, or the `default-graph-uri` parameter of the SPARQL protocol). Without that, GraphDB would search every graph at once, every learner's included. The graph store interface must refuse to run a query that names no graph.
2. **Learner data lives only in that learner's graph.** A learner graph points at pack content and approaches by address. The checks keep every address in the pack, approaches and catalog graphs away from learners, and keep a learner graph from pointing at another learner. So deleting a learner's data is one statement, `DROP GRAPH <…/graph/learner/{id}>`, plus deleting their logs. A test proves that nothing in the fixtures mentions the learner afterwards. What no check can read is free text: the wording of a source or a question could still quote a learner. Keeping that out is the reviewer's job, and stage 03's when it handles a learner's report of a mistake.
3. **No personal data about staff in a pack graph either.** A pack is public. The people and programs that drafted and reviewed it appear only as an address, exactly one kind (person, software or organisation) and one label, and only if an activity names them. The label should be a role or a pseudonym ("Reviewer A"), not a name; a query cannot tell the two apart, so the review screen must write it that way.
4. **One learner per learner graph, one pack per pack graph, one live version per pack.** All checked (`several-learners.rq`, `several-packs.rq`, `catalog-strays.rq`).
5. **The name of a graph must match what is inside it.** A query never sees the name of the graph it is run over. So the code that writes must check two things itself: a learner graph named `…/graph/learner/{id}` holds the learner `…/learner/{id}`, and a pack-version graph's slug and version match `lp:slug` and `lp:version` inside it.
6. **Check before writing.** A graph is validated with `shapes.ttl` and its check queries before it is written (table below). Validation runs in our own code (pyshacl and the queries), not in GraphDB, so the graph store stays swappable and the rules are the same ones the tests run.
7. **No reasoning in the store.** The GraphDB repository should be created with inference off (the "empty" ruleset), so that it holds exactly what was written. Data is typed only with our own classes and nothing here needs inference. The checks have not been tried with inference on.
8. **Publishing is copying, then switching.** Reviewed items are copied from the proposed-content graph into a new pack-version graph; the graph must pass the pack checks and the publish check; then the catalog's `lp:liveGraph` triple is switched to it. Older version graphs are kept.
9. **A learner's record names the pack version it was written against.** Every attempt, decision, mastery estimate and memory state, and every correction about a concept, holds `lp:packGraph <…/graph/pack/{slug}/{version}>`. Addresses of content do not change between versions, but content can be dropped or reworded. So a record is checked against the version it names and no other: republishing a pack does not turn a learner's history into errors, and the history can be read against the version the learner saw. When a pack is republished, moving estimates and memory states over to the new version is the engine's job.
10. **A draft replaces; it does not add.** Drafted content is checked laid over the live pack: a drafted item takes the place of the live item at the same address, together with everything under that address (its wrong answers or content blocks). That is how a correction to a published item is drafted. A draft never restates the pack itself.
11. **Write values in the plain form.** Yes-or-no values as `true` or `false`, and numbers as decimals (`0.62`). A Python `float` becomes an `xsd:double` and is refused; use `Decimal`.

## Which checks run where

"Read together" means the caller hands the check all of those graphs at once.

| What is being checked | SHACL (`shapes.ttl`) reads | Queries | Queries read |
|---|---|---|---|
| A pack version, before it is published | the pack-version graph and the approaches graph | `pack-checks/` and `publish-checks/` | the pack-version graph alone |
| Drafted content | the proposed-content graph laid over the live pack-version graph (rule 10), and the approaches graph | `pack-checks/` | the proposed-content graph laid over the live pack-version graph |
| The approaches graph, before an approach is added | the approaches graph alone | `approach-checks/` | the approaches graph alone |
| The catalog, before the live version is switched | nothing | `catalog-checks/` | the catalog alone |
| A learner graph, by itself | the learner graph alone | `learner-checks/` | the learner graph alone |
| A learner graph, against the content it points at | nothing | `learner-pack-checks/` | the learner graph, one pack-version graph and the approaches graph |
| The learner map | nothing | `views/learner-map.rq` | one pack-version graph and one learner graph |

The pack queries read the pack graph without the approaches graph, so a pack that tries to describe an approach of its own is caught. The learner-pack queries look only at records written against the pack version they are given (rule 9); the engine runs them against the live version before it writes. Run on drafted content, the publish check lists every item that is not approved yet: not reviewed, or rejected.

A check query returns one row per problem, with the offending node in `?node`. No rows means the check passes.
