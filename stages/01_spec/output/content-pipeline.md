---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Knowledge map and content pipeline

People design the map's structure, AI drafts its contents from cited sources, and nothing reaches a learner until a person has reviewed it and, for maths, SymPy has checked it.

This mirrors the pattern Michael's employer uses for its own knowledge graph: a human-designed data model, an automated mapper that fills in facts, and provenance (a record of where each fact came from) on everything.

## What a subject pack contains

- **Concepts**, grouped into topics, with **prerequisite** links between them.
- **Misconceptions** per concept: a fixed, named list (for example, "applies the power rule to e^x").
- **Questions** per concept, tagged by difficulty, by type (recall, apply, transfer, explain) and by which misconceptions each wrong answer reveals.
- **Teaching materials** per concept for each teaching approach: worked examples, fading steps, contrasting cases, erroneous examples, analogy seeds.
- **Sources** for every item: the textbook, specification or paper it came from.

## Pipeline

The pipeline runs offline, separate from the live app.

1. **Gather sources.** Exam board specification, textbooks, past papers, and teacher notes we have rights to use.
1. **Draft with Claude.** Claude proposes concepts, prerequisite links, misconceptions and questions as a *proposed graph*, using structured outputs that match the data model. Each item cites the source passage it came from.
1. **Automatic checks.** SymPy (a Python library for symbolic maths) verifies every worked step and answer. Graph checks catch cycles in prerequisites, orphan concepts and questions with no misconception tags. Other subjects get their own checkers (for example, running code for computer science).
1. **Expert review screen.** A subject expert sees each proposed item beside its source and its check results, and accepts, edits or rejects it.
1. **Publish.** Accepted items go into the live graph as a new version of the pack, with provenance: who or what drafted it, who reviewed it, when, and from which source.

A learner's report of a mistake ("this answer is wrong") goes back into the review queue, linked to the item.
