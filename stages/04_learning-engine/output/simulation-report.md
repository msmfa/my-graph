# Simulation report: the chooser against the fixed default

**The result.** On made-up learners who each have a hidden best teaching approach, the engine's chooser beat always using the default approach: delayed recall rose from 0.543 to 0.612 and transfer from 0.301 to 0.412. It was ahead on both in all 10 runs. When the default really was the best approach for everyone, the chooser was worse than the default, by 0.077 on delayed recall: trying other approaches has a cost.

Nothing here is evidence about real learners. The world is made up and its rules are mine; what the simulation shows is that the engine's own code learns what it is meant to learn when there is something to learn, and what it costs when there is not.

## The made-up world

- 180 learners in three age bands, joining over the first 8 weeks, taught 3 lessons a week for 24 weeks. 10 runs, each with different learners and different luck. About 10,500 delayed tests in each run.
- Each learner has a **known forgetting rate** (how long their memories last next to the usual learner's, spread widely) and a **hidden best approach** out of four named approaches. The best approach suits them at about 0.85 on a scale from 0 to 1; the others at about 0.45. In each age band 60% of learners share that band's typical best approach; the rest are spread evenly, so the default is best for about one learner in ten.
- A lesson is learned more often the better the approach fits. A week later the learner is tested: something learned is recalled with the chance the engine's own forgetting curve gives for that learner's forgetting rate; something never learned is recalled only by a lucky guess (0.08). Transfer needs recall and then depends on the fit. A failed test sends the concept back to be taught again.
- **The default approach feels easier than it lasts.** In the lesson itself, answers under the default (worked examples first) are right more often, by 0.15, without anything more being learned. This is built into the world on purpose: it is the reason the spec has the delayed result replace the short-term stand-in.
- Each comparison is paired: the same learners and the same luck, with only the way of choosing changed.

The chooser, the reward (0.6 × delayed recall + 0.4 × transfer − 0.2 × hint use), the stand-in and the memory model are the engine's own functions. The simulation keeps running totals instead of reading every learner's graph, so that it stays quick; a test checks that those totals give exactly the beliefs the engine gives for the same history, and another test drives the real engine through its API until it learns from delayed results.

## The chooser against the fixed default

Means over 10 runs. The ± is the standard error of the gain over the fixed default.

| Way of choosing | Delayed recall | Transfer | Lessons taught with the learner's best approach |
|---|---|---|---|
| Fixed default | 0.543 | 0.301 | 10% |
| **The engine's chooser** | **0.612** (+0.069 ± 0.002) | **0.412** (+0.111 ± 0.003) | 48% |
| The chooser without similar learners | 0.599 (+0.056 ± 0.001) | 0.389 (+0.088 ± 0.002) | 41% |
| The chooser on stand-ins only | 0.578 (+0.035 ± 0.002) | 0.357 (+0.056 ± 0.003) | 29% |

- The chooser was ahead of the fixed default on delayed recall and on transfer in 10 runs out of 10. Hint use fell from 0.55 to 0.47.
- It learns slowly. The share of lessons taught with the learner's best approach rose from 23% in the first week to 45% by week 12 and 57% by week 24. Picking at random would give 25%; always knowing would give 100%.
- **Similar learners help most at the start.** Over each learner's first three lessons, the best approach was used 32% of the time with similar learners' results and 21% without.
- **Delayed results matter.** A chooser that only ever sees how the lesson went is pulled towards the default, which feels easier, and gets about half the gain. This follows from how the world was built; it shows the engine uses the delayed result when it arrives, not that real lessons behave this way.

## Three other worlds

The same learners, with a different rule for whose best approach is which.

| World | Fixed default (recall / transfer) | The chooser (recall / transfer) | Gain on recall |
|---|---|---|---|
| One approach, not the default, is best for everyone | 0.524 / 0.272 | 0.634 / 0.444 | +0.110 ± 0.002 |
| **The default is best for everyone** | 0.714 / 0.567 | 0.637 / 0.449 | **−0.077 ± 0.001** |
| The approaches do not differ at all | 0.595 / 0.369 | 0.595 / 0.369 | 0.000 (the same to every digit) |

When the default is best for everyone, the chooser still spends lessons finding that out: it used the default for 60% of lessons over the run (43% in the first week, 66% in the last). That is the price of not assuming the default is right. When approaches do not differ, choosing costs nothing.

## How much to lean on similar learners

The engine counts the results of similar learners as worth at most 4 of the learner's own results (`prior_strength` in `engine/config.py`). I set that by hand before running anything. In this world a stronger lean does better everywhere, because learners in a band really are alike here:

| Similar learners count for at most | Varied world: gain on recall | One best for all: gain | Default best for all: gain |
|---|---|---|---|
| 0 results | +0.061 | +0.080 | −0.107 |
| **4 results (the setting)** | +0.069 | +0.110 | −0.077 |
| 10 results | +0.076 | +0.136 | −0.050 |
| 30 results | +0.088 | +0.168 | −0.020 |

I have left the setting at 4. A made-up world where bands are alike will always reward leaning on bands; real learners may not be so alike, and a strong lean slows the engine from finding the learner who differs. This is the first number to tune on real data. It is parked as a choice in `review.md`.

## Forgetting rates

A separate run: 60 learners, 24 weeks, every lesson learned, reviews scheduled by the engine. The engine is not told anyone's forgetting rate.

- **The fit moves towards each learner's true rate, slowly.** Taking every learner to be the usual learner is off by 0.404 on average (in log units). After 24 weeks and about 300 reviews each, the engine's fitted speed is off by 0.296: a quarter closer. Learners who forget fast are mostly found to be fast (rank agreement 0.69, where 1 is perfect).
- **Why slowly.** The forgetting curve is flat near the point where reviews are scheduled, so whether one review was recalled says little about the learner's rate. A few hundred reviews narrow it only so far.
- **Reviews land a little nearer the target.** The target is a 0.90 chance of recall at each review. With the fit, the true chance at review time missed the target by 0.022 on average; without it, by 0.026. Recall at review was 0.880 with the fit and 0.876 without. Both sit below 0.90 because a review happens on the first day it is due or after, never before.
- **A limit.** Here every lesson was learned, so forgetting is the only reason for a lapse. In real use a failed review can also mean the concept was never learned, and the fit cannot tell these apart: it will read such learners as forgetting faster than they do.

## What this does and does not show

It shows that the chooser finds a hidden best approach from delayed results, that priors from similar learners and the replacement of stand-ins both do what the spec intends, that the per-learner memory fit moves in the right direction, and what exploring costs when the default was right.

It does not show that teaching approaches differ between real learners, by how much, or that age band is the right way to find similar learners. Those are questions for the validation study.

## Running it again

From `stages/04_learning-engine/output`:

```
PYTHONPATH=. uv run python -m simulate > simulate/report-run.json
```

The numbers above are from `simulate/report-run.json` (seeds 1 to 10; about four minutes). A smaller version of each comparison runs with the tests (`engine/tests/test_simulation.py`).
