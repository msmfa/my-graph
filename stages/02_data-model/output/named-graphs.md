# Named graphs

A named graph is a labelled bucket of triples inside the one database. This page says which buckets exist, how they are named, who may write to each, and how queries pick them.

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
| A learner's attempts, decisions, corrections, accommodations | `…/learner/{id}/attempt/{n}`, `…/decision/{n}`, `…/correction/{n}`, `…/accommodation/{n}` |
| A learner's mastery estimate and memory state for a concept | `…/learner/{id}/mastery/{slug}/{concept name}`, `…/learner/{id}/memory/{slug}/{concept name}` |

The pack's slug is part of a mastery or memory address, so two packs that each have a concept called `power-rule` do not collide.

**Why approaches have their own graph.** A learner's decisions point at approaches, and the approach chooser learns across packs. If each pack described its own copy of an approach, two packs could describe the same address differently. So an approach is described once, and once any pack or decision uses it, its settings never change. A different combination of settings is a new approach with a new name.

## Rules

1. **A query always names its graphs.** No query in `queries/` mentions a graph. The caller chooses the graphs the query may see (`FROM` clauses, or the `default-graph-uri` parameter of the SPARQL protocol). Without that, GraphDB would search every graph at once, every learner's included. The graph store interface must refuse to run a query that names no graph.
2. **Learner data lives only in that learner's graph.** A learner graph points at pack content and approaches by IRI. Nothing outside a learner graph may sit at, or point at, a learner's address; a pack graph is checked for that (`pack-graph-strays.rq`). Every node in a learner graph sits under that learner's own address and points at no other learner (`learner-iris.rq`). So deleting a learner's data is one statement, `DROP GRAPH <…/graph/learner/{id}>`, plus deleting their logs. A test proves that nothing mentions the learner afterwards.
3. **No personal data about staff in a pack graph either.** A pack is public. The people and programs that drafted and reviewed it appear only as an address, a kind (person, software, organisation) and one label, and only if an activity names them. The label should be a role or a pseudonym ("Reviewer A"), not a name; a query cannot tell the two apart, so the review screen must write it that way.
4. **One learner per learner graph, one pack per pack graph.** Both are checked (`several-learners.rq`, `several-packs.rq`).
5. **The name of a graph must match what is inside it.** A learner's address is built from their pseudonymous id (checked by `learner-iris.rq`), but a query never sees the name of the graph it is run over. So the code that writes must check two things itself: a learner graph named `…/graph/learner/{id}` holds the learner `…/learner/{id}`, and a pack-version graph's slug and version match `lp:slug` and `lp:version` inside it.
6. **Check before writing.** A graph is validated with `shapes.ttl` and its check queries before it is written: by the content pipeline before it writes a proposed or pack-version graph, and by the engine before it changes a learner graph. Validation runs in our own code (pyshacl and the queries), not in GraphDB, so the graph store stays swappable and the rules are the same ones the tests run.
7. **No reasoning in the store.** The GraphDB repository must be created with inference off (the "empty" ruleset). Data is typed only with our own classes. With inference on, the store would add types such as `prov:Agent` and `skos:Concept` by itself, and the checks that refuse unknown types would then refuse good data.
8. **Publishing is copying, then switching.** Reviewed items are copied from the proposed-content graph into a new pack-version graph; the graph must pass the pack checks and the publish check; then the catalog's `lp:liveGraph` triple is switched to it. Older versions stay, so a learner's history can be read against the version they saw.
9. **Write values in the plain form.** Yes-or-no values as `true` or `false`, and numbers as decimals (`0.62`). A Python `float` becomes an `xsd:double` and is refused; use `Decimal`.

## Which checks run where

"Read together" means the caller hands the query all of those graphs at once.

| What is being checked | Graphs read together | SHACL | Queries |
|---|---|---|---|
| A pack version, before it is published | the pack-version graph and the approaches graph | `shapes.ttl` | `queries/pack-checks/` and `queries/publish-checks/` |
| Drafted content | the proposed-content graph, the live pack-version graph and the approaches graph | `shapes.ttl` | `queries/pack-checks/` |
| A learner graph, by itself | the learner graph | `shapes.ttl` | `queries/learner-checks/` |
| A learner graph, against the content it points at | the learner graph, the pack-version graphs it uses and the approaches graph | none | `queries/learner-pack-checks/` |
| The learner map | one pack-version graph and one learner graph | none | `queries/views/learner-map.rq` |

Drafted content is never checked by itself: a drafted question points at concepts in the live pack, and alone it would look broken. Run on drafted content, the publish check lists everything not yet reviewed, which is the review queue.

A check query returns one row per problem, with the offending node in `?node`. No rows means the check passes.
