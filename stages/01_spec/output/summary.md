---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Summary

We are building an AI tutor for learners aged 13 and up. It sits on a knowledge graph (a map of concepts and how they depend on each other), and it adapts *how* it teaches each person, not just *what* comes next.

- **Promise to the learner:** AI that helps you understand hard things, not AI that does your homework.
- **Launch subject:** A level Maths, Year 12, starting with one hard topic (differentiation, about 50 to 100 concepts).
- **Differentiator:** a learning engine that reads detailed evidence from each learner, chooses a teaching approach, and keeps testing that choice against that person. It is rewarded for learning that lasts weeks, not for a correct answer today.
- **Trust:** people design the map's structure, AI fills it from cited sources, a person reviews it, and SymPy (a maths library) checks every maths step before a learner sees it. Every engine decision comes with a plain-English "why" that the learner can read and correct.

**Long-term vision.** The same graph and engine become a personal knowledge graph: a model of what one person knows, how they learn best, and what they are working towards. Learning is its first app; an adaptive personal operating system is where it leads. Nothing in the MVP depends on that vision, but the data model is built so it can grow there (per-learner graphs, open vocabularies, provenance on every fact).
