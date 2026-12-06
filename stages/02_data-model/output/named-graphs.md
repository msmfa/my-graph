# Named graphs

A named graph is a labelled bucket of triples inside the one database. This page says which buckets exist, how they are named, who may write to each, and how queries pick them.

## Base IRI

Every IRI starts with `https://learning-platform.example/`. That is a placeholder on a reserved test domain. It must be swapped for a domain we own before any real data is stored, because changing it later means rewriting every triple. It appears in `ontology.ttl`, `shapes.ttl`, the queries and the fixtures.

## The graphs

| Graph | IRI | Holds | Written by | Read by |
|---|---|---|---|---|
| Ontology | `…/graph/ontology` | `ontology.ttl` | deployment only | anyone |
| Catalog | `…/graph/catalog` | one triple per pack: `<pack> lp:liveGraph <pack-version graph>` | the content pipeline's publish step only | engine, server |
| Pack version | `…/graph/pack/{slug}/{version}` | one version of one subject pack: topics, concepts, misconceptions, questions, teaching approaches and materials, sources, the drafting and review activities | the publish step only, once; never changed afterwards | everyone, learners included |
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
| Teaching approach (shared by all packs) | `…/approach/{name}` |
| Learner | `…/learner/{id}` |
| A learner's things | `…/learner/{id}/attempt/{n}`, `…/decision/{n}`, `…/correction/{n}`, `…/accommodation/{n}`, `…/mastery/{concept name}`, `…/memory/{concept name}` |

A teaching approach is described in full inside every pack-version graph that uses it, so a pack graph can be checked on its own.

## Rules

1. **A query always names its graphs.** No query in `queries/` mentions a graph. The caller chooses the graphs the query may see (`FROM` clauses, or the `default-graph-uri` parameter of the SPARQL protocol). Without that, GraphDB would search every graph at once, every learner's included. The graph store interface must refuse to run a query that names no graph.
   - Pack checks and publish checks: one pack-version graph, or one proposed-content graph.
   - Learner checks: one learner graph.
   - The learner map view: one pack-version graph and one learner graph.
2. **Learner data lives only in that learner's graph.** A learner graph points at pack content by IRI; nothing outside a learner graph points into one. So deleting a learner's data is one statement, `DROP GRAPH <…/graph/learner/{id}>`, plus deleting their logs.
3. **One learner per learner graph, one pack per pack graph.** Both are checked (`several-learners.rq`, `several-packs.rq`).
4. **Check before writing.** A graph is validated with `shapes.ttl` and its check queries before it is written: by the content pipeline before it writes a proposed or pack-version graph, and by the engine before it changes a learner graph. Validation runs in our own code, not in GraphDB, so the graph store stays swappable. (GraphDB's built-in validator also lacks closed shapes, which the privacy rule depends on.)
5. **Publishing is copying, then switching.** Reviewed items are copied from the proposed-content graph into a new pack-version graph; the graph must pass the pack checks and the publish check; then the catalog's `lp:liveGraph` triple is switched to it. Older versions stay, so a learner's history can be read against the version they saw.
6. **The slug and version in a pack-version graph's IRI must match `lp:slug` and `lp:version` inside it.** The publish step checks this; a query cannot, because it never sees the graph's name.

## Which checks run where

| Graph | SHACL | Queries |
|---|---|---|
| Proposed content | `shapes.ttl` | `queries/pack-checks/` |
| Pack version | `shapes.ttl` | `queries/pack-checks/` and `queries/publish-checks/` |
| Learner | `shapes.ttl` | `queries/learner-checks/` |

A check query returns one row per problem, with the offending node in `?node`. No rows means the check passes.
