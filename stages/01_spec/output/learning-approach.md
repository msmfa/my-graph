---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Learning approach

The engine adapts to evidence about each learner's needs, never to a fixed "type" of learner, and it optimises for learning that lasts.

## Evidence base

The teaching moves come from well-replicated learning research:

- **Retrieval practice:** recalling from memory beats re-reading.
- **Spacing:** reviews spread out over days and weeks beat cramming.
- **Interleaving:** mixing problem types teaches learners to pick the right method.
- **Elaboration and self-explanation:** explaining *why* a step works deepens understanding.
- **Worked examples with fading:** full solutions first, then steps removed one by one as skill grows.
- **Misconception diagnosis:** wrong answers usually come from a specific wrong idea, which can be named and fixed.
- **Socratic tutoring:** guiding questions make the learner do the thinking.
- **Zone of proximal development (ZPD):** teach just beyond what the learner can do alone.

We do **not** use learning styles ("visual learner", "auditory learner"); studies show matching teaching to a stated style does not help. Accommodations for ADHD, dyslexia and similar needs are set only by the learner, a parent or a teacher. The engine never infers a condition.

## Signals the engine reads

| Signal | What it tells us |
|---|---|
| Error type and misconception | Which wrong idea caused the mistake, from a fixed list per concept |
| Graded self-explanation | Whether the learner understands why, not just how |
| Confidence versus correctness | Overconfidence (confident and wrong) or underconfidence |
| Hints used and time taken | How much support the learner needed |
| Forgetting per concept | How fast this learner forgets this concept |
| Transfer | Whether the skill works on a new kind of problem |

## What the engine can change

Each teaching approach is a combination of settings on these dimensions:

- **Concrete or abstract first:** start from an example or from the general rule.
- **Step size:** how finely a solution is broken down.
- **Socratic or direct:** ask guiding questions or explain outright.
- **Interest-based analogies:** frame ideas through the learner's own interests (for example, rates of change through sprint times for a runner).
- **Contrasting cases:** two similar problems side by side so the key difference stands out.
- **Erroneous examples:** a worked solution with a planted mistake for the learner to find.
- **Interleaving dose:** how much mixing of problem types in practice.
- **Pacing and session length.**

## How it chooses: a contextual bandit

A *contextual bandit* is an algorithm that repeatedly picks one option from several, sees how well it worked, and learns which option suits which situation. Here, the options are teaching approaches and the situation (the *context*) is the learner's current state and the concept.

- **Explore and exploit.** Mostly it uses the approach that has worked best for this learner (exploit), but sometimes tries another to keep learning (explore). Thompson sampling is the starting method: it tries an approach in proportion to how likely it is to be the best.
- **Priors from similar learners.** A new learner starts with what worked for learners like them, then the engine shifts to their own evidence as it builds up.
- **Challenge target.** Practice difficulty is tuned so the learner gets 70 to 85% right.
- **Reward = durable learning.** The engine is not rewarded for a correct answer now. It is rewarded later, when the result of a spaced review and a transfer question comes in, with a penalty for heavy hint use:

```latex
\text{reward} = w_1 \cdot \text{delayed recall} + w_2 \cdot \text{transfer success} - w_3 \cdot \text{hint use}
```

The weights w1, w2 and w3 are set by hand at first and tuned in the validation study.

## Knowledge tracing and memory

- **Graph-aware BKT.** Bayesian Knowledge Tracing (BKT) keeps a probability that the learner knows each concept and updates it after every answer. *Graph-aware* means evidence flows along prerequisite links: failing a concept lowers belief in its prerequisites a little, and mastering it raises belief in them.
- **Deep knowledge tracing later.** A neural model may be added as one extra signal, never as the only source of truth, because it cannot explain itself.
- **FSRS per learner.** FSRS (Free Spaced Repetition Scheduler) predicts when a memory is about to fade and schedules the review just before. Its parameters are fitted to each learner's own forgetting.

## Explanations and the learner's profile

Every engine decision stores a plain-English "why" next to it, for example: "Starting with a worked example, because your last three self-explanations on chain rule steps were incomplete." The learner sees these and can see and correct their profile ("I do know this", "I don't like sport analogies"). Corrections become evidence the engine must respect.
