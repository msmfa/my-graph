---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Open questions and risks

| Item | Why it matters | First response |
|---|---|---|
| Cold start for the bandit | Little data per learner early on, so choices are near random | Priors from similar learners and a sensible default approach |
| Delayed reward | Recall and transfer results arrive weeks later, so learning is slow | Use short-term proxies (self-explanation grade, next-day recall) weighted down, replaced as real results come in |
| Too many approach combinations | Eight dimensions multiply into far more options than data can test | Start with a small set of named approaches; add dimensions as evidence grows |
| Content review cost | Expert review of every item is slow and costly | Start with one topic; measure review time per item; improve drafts with reviewer feedback |
| Tutor gives wrong maths or leaks answers | Breaks trust, and helps cheating | SymPy checks, fixed misconception list, eval set gate on every change |
| Graph-aware BKT tuning | How strongly evidence flows along prerequisites is a guess at first | Fit on study data; compare to plain BKT |
| GraphDB performance on per-learner writes | Many small writes per session | Benchmark early; buffer events and write in batches if needed |
| Buyer and pricing | Not yet decided | Follow the market research doc's recommendation after the validation study |
| Exam board choice | A level specifications differ (AQA, Edexcel, OCR) | Pick the board most used by the study's school |
| Content licences | Textbooks and past papers have owners | Use specifications, our own writing, and licensed or open material only |
