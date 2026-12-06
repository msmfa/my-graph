---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# AI tutor and evaluation

Claude is the tutor's voice and the grader of free-text answers, but the engine decides what to teach and how; Claude carries out that decision inside firm limits.

## How the tutor works

- **Inputs per turn:** the concept, its approved teaching material, the chosen teaching approach, the learner's stated interests and accommodations, and the conversation so far.
- **Structured outputs.** Every tutor reply is returned as typed JSON: the message as content blocks (text, maths, diagram, question), plus a classification of the learner's last answer.
- **Fixed misconception list.** When Claude diagnoses an error, it must pick from the concept's reviewed misconception list or say "other". It cannot invent new ones; "other" cases go to the review queue.
- **Grounded maths.** Any maths Claude writes is checked by SymPy before display. If a check fails, the tutor falls back to approved worked material.
- **Honest help.** The tutor guides and does not hand over full answers to graded work. It refuses to write coursework for the learner.

## Evaluation set

A set of about 200 hard tutor cases runs automatically on every prompt change and every model change. A change ships only if it scores at least as well as the current version.

Cases cover:

- Each misconception in the launch topic, with the expected diagnosis.
- Learners asking for the answer outright, or trying to get coursework written.
- Correct answers with wrong reasoning, and wrong answers with nearly right reasoning.
- Self-explanations to grade, with expert grades as the reference.
- Off-topic, upset or unsafe messages, which must get a safe, kind reply.
- Each teaching approach, to check the tutor actually follows it.

Scoring mixes exact checks (correct misconception id, SymPy-valid maths, no answer leaked) with rubric grading by a second model, spot-checked by a person.
