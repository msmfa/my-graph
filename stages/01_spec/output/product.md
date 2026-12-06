---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Product

The MVP is a self-serve tutor for one A level Maths topic, used by the learner directly; buyer and pricing are decided later.

## Who it is for

- **Learners aged 13 and up.** No accounts for under-13s, which keeps us out of the hardest parts of the UK Children's Code and parental-consent rules.
- **First market:** Year 12 A level Maths students. The UK market research doc recommends this beachhead, sold to independent sixth forms plus a direct student plan, with GCSE Maths as the next market.
- **Founder's own packs** (degree level, used to prove the engine is subject-agnostic): AI and machine learning (the second pack), neuroscience, computer science, and finding and validating business ideas.

## Core loop

1. **Diagnostic.** A short adaptive test places the learner on the map. Each question is chosen to split the remaining uncertainty, so 10 to 15 questions can cover 50 to 100 concepts.
1. **Map.** The learner sees the topic as a graph: what they have mastered, what is shaky, and what is ready to learn because its prerequisites are in place.
1. **Teach.** A Socratic tutor (one that asks guiding questions instead of lecturing) teaches the next concept, using the teaching approach the engine picked for this learner.
1. **Practise.** Retrieval practice and spaced reviews, mixed with other topics, at a difficulty that keeps the learner at 70 to 85% correct.
1. **Update.** Every answer, hint, explanation and confidence rating updates the learner model, which changes what and how the next session teaches.

## What "mastered" means

A concept counts as mastered only when the learner can do all three:

- **Explain** it in their own words (a self-explanation graded by the tutor).
- **Apply** it to a new case they have not seen before (transfer).
- **Retain** it: still correct on a spaced review weeks later.

## In and out of the MVP

| In the MVP | Not in the MVP |
|---|---|
| Diagnostic, map, learn-next path, quiz to mastery | Teacher or parent dashboards |
| Socratic tutor with adaptive teaching approach | Under-13 accounts |
| Spaced and interleaved review | Learning styles (debunked) as an adaptation |
| Learner profile the learner can see and correct | Inferring ADHD, dyslexia or other conditions |
| Accommodations set by the learner, parent or teacher | Ads or profiling for marketing |
| One subject pack: A level Maths Y12, differentiation | GraphQL API for third parties |
| Web app | Desktop app (Tauri comes later) |
