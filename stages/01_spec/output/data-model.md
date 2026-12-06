---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Data model

The graph is RDF stored in GraphDB, built on three open vocabularies plus a small set of our own terms. RDF stores every fact as a *triple* (subject, predicate, object), and an *ontology* is the agreed list of classes and relations those triples may use.

## Vocabularies we reuse

- **SKOS** (Simple Knowledge Organization System): concepts, broader and narrower topics, labels and definitions.
- **PROV-O** (the W3C provenance ontology): who or what created an item, from which source, and when.
- **xAPI** (Experience API): a standard shape for learning events, "actor, verb, object" (for example, "learner 42 answered question 17").

## Key classes

| Class | Based on | Holds |
|---|---|---|
| `Concept` | `skos:Concept` | Label, definition, topic, subject pack, version |
| `Misconception` | own term | Name, description, the concept it belongs to |
| `Question` | own term | Prompt, answer, difficulty, type, misconception tags per wrong answer |
| `TeachingApproach` | own term | A setting on each adaptation dimension |
| `TeachingMaterial` | own term | Content blocks for one concept and one approach |
| `Source` | `prov:Entity` | Citation, licence, passage |
| `ReviewActivity` | `prov:Activity` | Reviewer, decision, time |
| `Learner` | `prov:Agent` | Pseudonymous id, age band, stated interests, accommodations |
| `Attempt` | xAPI statement | Answer, correctness, confidence, hints, time, error type |
| `MasteryEstimate` | own term | BKT probability per concept, with time and evidence |
| `MemoryState` | own term | FSRS stability and difficulty per concept, next review date |
| `Decision` | `prov:Activity` | Chosen approach, alternatives, the plain-English "why", reward when known |

## Key relations

- `Concept` **requires** `Concept` (prerequisite; must form no cycles)
- `Concept` `skos:broader` `Concept` (topic hierarchy)
- `Misconception` **misconceptionOf** `Concept`
- `Question` **assesses** `Concept`; each wrong option **reveals** a `Misconception`
- `TeachingMaterial` **teaches** `Concept` **using** `TeachingApproach`
- Any content item `prov:wasDerivedFrom` `Source` and `prov:wasGeneratedBy` a drafting or `ReviewActivity`
- `Attempt` **about** `Question`, **by** `Learner`, **during** `Decision`

## Named graphs

A *named graph* is a labelled bucket of triples inside the same database.

- One named graph per **subject pack version** (public, read-only to learners).
- One named graph per **learner** holding their attempts, estimates, memory states, decisions and profile corrections. Deleting a learner's data means dropping one graph.
- A separate graph for **proposed content** waiting for review.

A small sketch in Turtle (a text format for RDF):

```turtle
:chainRule a :Concept, skos:Concept ;
    skos:prefLabel "Chain rule" ;
    :requires :powerRule, :compositeFunctions ;
    prov:wasDerivedFrom :ocrSpecH240 .

:mcChainForgetInner a :Misconception ;
    :misconceptionOf :chainRule ;
    skos:definition "Differentiates the outer function but forgets to multiply by the inner derivative" .
```
