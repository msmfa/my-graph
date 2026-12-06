# Simulation report: the chooser against the fixed default

**The result.** On made-up learners who each have a hidden best teaching approach, where the default approach suits about one learner in ten, the engine's chooser beat always using the default: delayed recall rose from 0.543 to 0.612 and transfer from 0.301 to 0.409. It was ahead on both in all 10 runs. It also beat choosing at random (0.570 and 0.346), in all 10 runs.

**The condition it rests on.** The gain depends on how many learners the default suits. It shrinks as that share grows, is about nothing at 40%, and is a loss beyond that. When the default is best for everyone the chooser is worse than the default by 0.077 on delayed recall, which is more than it gains in the world above. Leaning harder on similar learners cuts that loss to about 0.02 without costing anything in the worlds tried here.

Nothing here is evidence about real learners. The world is made up and its rules are mine; what the simulation shows is that the engine's own code learns what it is meant to learn when there is something to learn, and what it costs when there is not.

## The made-up world

- 180 learners in three age bands, joining over the first 8 weeks, taught 3 lessons a week for 24 weeks. 10 runs, each with different learners and different luck. About 10,500 delayed tests in each run.
- Each learner has a **known forgetting rate** (how long their memories last next to the usual learner's, spread widely) and a **hidden best approach** out of four named approaches. The best approach suits them at about 0.85 on a scale from 0 to 1; the others at about 0.45. In each age band 60% of learners share that band's typical best approach; the rest are spread evenly, so the default is best for about one learner in ten. That share is an assumption, and the section on the break-even varies it.
- A lesson is learned more often the better the approach fits.
- **Soon after a lesson** the engine sees the two stand-ins the spec names: a grade for how well the learner explained their answer, and whether they recalled the concept unaided the next day. Both are better when the lesson was learned. Whether an answer in the lesson was right is not looked at.
- **The default approach looks better soon after than it lasts.** Under the default (worked examples first), the explanation grade and the chance of next-day recall are both higher by 0.15, whether or not anything was learned. This is built into the world on purpose: it is the reason the spec has the delayed result replace the stand-in.
- **A week later** the learner is tested: something learned is recalled with the chance the engine's own forgetting curve gives for that learner's forgetting rate; something never learned is recalled only by a lucky guess (0.08). Transfer needs recall and then depends on the fit. A failed test sends the concept back to be taught again.
- Each comparison is paired: the same learners and the same luck, with only the way of choosing changed.

The chooser, the reward (0.6 × delayed recall + 0.4 × transfer − 0.2 × hint use), the stand-in and the memory model are the engine's own functions. The simulation keeps running totals instead of reading every learner's graph, so that it stays quick; a test checks that those totals give exactly the beliefs the engine gives for the same history, and another test drives the real engine through its API until it learns from delayed results. A lesson's stand-in is entered as soon as the lesson is over, though one of its two parts is a recall a day later: every lesson here is at least a day before the learner's next.

**Two things are simpler here than in the engine.** The engine judges the first decision on a concept apart from every later decision on it, and in the engine one lesson is several decisions (learn, practise, explain), each with its own choice of approach. Here a lesson is one decision, so the only "later" decisions are concepts taught again after a failed test. And every lesson here gets both parts of the stand-in, whereas the engine gives the recall part only to the latest decision on a concept before the answer that shows the recall. So the simulation exercises the engine's chooser, reward and stand-in functions, but not the way the engine splits a real lesson into steps; how well the chooser learns across those steps is untested.

## The chooser against the fixed default and against chance

Means over 10 runs. The ± is the standard error of the gain.

| Way of choosing | Delayed recall | Transfer | Lessons taught with the learner's best approach |
|---|---|---|---|
| Fixed default | 0.543 | 0.301 | 10% |
| At random, learning nothing | 0.570 (+0.027 ± 0.001) | 0.346 (+0.045 ± 0.002) | 25% |
| **The engine's chooser** | **0.612** (+0.068 ± 0.002) | **0.409** (+0.108 ± 0.004) | 47% |
| The chooser without similar learners | 0.600 (+0.057 ± 0.002) | 0.391 (+0.090 ± 0.003) | 41% |
| The chooser on stand-ins only | 0.587 (+0.044 ± 0.002) | 0.372 (+0.070 ± 0.002) | 34% |

- **Against the fixed default** the chooser was ahead on delayed recall and on transfer in 10 runs out of 10. Hint use fell from 0.55 to 0.47.
- **Against chance.** Where the default suits one learner in ten, any change of approach helps: choosing at random gets about two fifths of the chooser's gain on recall without learning anything. What the chooser adds by learning is the rest: +0.041 ± 0.002 on recall and +0.063 ± 0.003 on transfer over choosing at random, ahead in 10 runs out of 10.
- **It learns slowly.** The share of lessons taught with the learner's best approach rose from 22% in the first week to 45% by week 12 and 55% by week 24. Always knowing would give 100%.
- **Similar learners help most at the start.** Over each learner's first three lessons, the best approach was used 31% of the time with similar learners' results and 23% without.
- **Delayed results matter.** A chooser that only ever sees the stand-ins is pulled towards the default, which looks better soon after than it lasts, and gets about two thirds of the gain. This follows from how the world was built; it shows the engine uses the delayed result when it arrives, not that real lessons behave this way.

## The break-even: how many learners the default suits

The same world, with the share of learners whose best approach is the default set by hand. The gain is the chooser's delayed recall less the fixed default's; the last column is the same chooser leaning on similar learners as worth up to 30 of the learner's own results instead of 4.

| Default is best for | Fixed default | At random | The chooser | Gain over the default | Gain over chance | Gain with the strong lean |
|---|---|---|---|---|---|---|
| 10% of learners | 0.544 | 0.572 | 0.612 | +0.067 ± 0.003 (10 of 10 runs) | +0.040 | +0.080 ± 0.004 |
| 25% | 0.572 | 0.571 | 0.607 | +0.035 ± 0.003 (10 of 10) | +0.036 | +0.037 ± 0.004 |
| **40%** | 0.603 | 0.572 | 0.606 | **+0.004 ± 0.003 (6 of 10)** | +0.034 | +0.005 ± 0.003 |
| 55% | 0.631 | 0.572 | 0.612 | −0.019 ± 0.002 (0 of 10) | +0.040 | −0.015 ± 0.001 |
| 70% | 0.658 | 0.571 | 0.617 | −0.041 ± 0.002 (0 of 10) | +0.046 | −0.021 ± 0.001 |
| 85% | 0.687 | 0.572 | 0.627 | −0.059 ± 0.002 (0 of 10) | +0.056 | −0.023 ± 0.001 |
| 100% | 0.715 | 0.572 | 0.640 | −0.076 ± 0.001 (0 of 10) | +0.068 | −0.020 ± 0.001 |

- **The chooser pays only where the default suits fewer than about four learners in ten.** Above that, always using the default does better, because the chooser spends lessons finding out what the default already had right. Transfer breaks even at the same place.
- **The chooser always beats chance**, by 0.03 to 0.07 on recall, wherever the default stands.
- **A strong lean does not move the break-even but caps the loss beyond it** at about 0.02, because once most similar learners have done best on the default a new learner starts there and stays. It costs nothing below the break-even in this world.
- Whether the real default suits one learner in ten or seven in ten is not known. It is the first thing the validation study should measure, and it is parked as a question in `review.md`.

## Two other worlds

The same learners, with one approach best for everyone.

| World | Fixed default (recall / transfer) | At random | The chooser | Gain on recall over the default |
|---|---|---|---|---|
| One approach, not the default, is best for everyone | 0.524 / 0.272 | 0.570 / 0.343 | 0.635 / 0.445 | +0.111 ± 0.002 |
| **The default is best for everyone** | 0.714 / 0.567 | 0.571 / 0.346 | 0.636 / 0.448 | **−0.077 ± 0.001** |

When the default is best for everyone, the chooser still spends lessons finding that out: it used the default for 59% of lessons over the run (44% in the first week, 65% in the last). That is the price of not assuming the default is right. In this one world the chooser on stand-ins only loses less (−0.060) than the full chooser, because the stand-ins flatter the default and here the flattery happens to point the right way.

A fourth world, where the approaches do not differ at all, gives every way of choosing the same recall and transfer to every digit. That is true by construction (the outcome does not depend on the choice, and the luck is shared), so it says nothing about the chooser; it only confirms that the comparisons are paired as described.

## How much to lean on similar learners

The engine counts the results of similar learners as worth at most 4 of the learner's own results (`prior_strength` in `engine/config.py`). I set that by hand before running anything. In this world a stronger lean does better everywhere, because learners in a band really are alike here:

| Similar learners count for at most | Default suits one in ten: gain on recall | One other best for all: gain | Default best for all: gain |
|---|---|---|---|
| 0 results | +0.061 | +0.081 | −0.108 |
| **4 results (the setting)** | +0.068 | +0.111 | −0.077 |
| 10 results | +0.078 | +0.141 | −0.046 |
| 30 results | +0.089 | +0.167 | −0.017 |

The setting is still 4. A made-up world where bands are alike will always reward leaning on bands; real learners may not be so alike, and a strong lean slows the engine from finding the learner who differs. Against that, the strong lean is what limits the loss when the default suits most learners. This is the first number to decide, and it is parked as a choice in `review.md`.

## Forgetting rates

A separate run: 60 learners, 24 weeks, every lesson learned, reviews scheduled by the engine. The engine is not told anyone's forgetting rate.

- **The fit moves towards each learner's true rate, slowly.** Taking every learner to be the usual learner is off by 0.404 on average (in log units). After 24 weeks and about 300 reviews each, the engine's fitted speed is off by 0.296: a quarter closer. Learners who forget fast are mostly found to be fast (rank agreement 0.69, where 1 is perfect).
- **Why slowly.** The forgetting curve is flat near the point where reviews are scheduled, so whether one review was recalled says little about the learner's rate. A few hundred reviews narrow it only so far. The fit is also an approximation: it scales each memory's stability by a candidate speed instead of working the memory forward afresh under that speed. The reviewer measured the exact fit on this run at an error of about 0.26; it costs many times more to compute.
- **Reviews land a little nearer the target.** The target is a 0.90 chance of recall at each review. With the fit, the true chance at review time missed the target by 0.022 on average; without it, by 0.026. Recall at review was 0.880 with the fit and 0.876 without. Both sit below 0.90 because a review happens on the first day it is due or after, never before.
- **A limit.** Here every lesson was learned, so forgetting is the only reason for a lapse. In real use a failed review can also mean the concept was never learned, and the fit cannot tell these apart: it will read such learners as forgetting faster than they do.

## What this does and does not show

It shows that the chooser finds a hidden best approach from delayed results and beats both a fixed default that suits few learners and choosing at random; that priors from similar learners and the replacement of stand-ins both do what the spec intends; that the per-learner memory fit moves in the right direction; and where the chooser stops paying.

It does not show that teaching approaches differ between real learners, by how much, how many learners the default suits, or that age band is the right way to find similar learners. Those are questions for the validation study.

## Running it again

From `stages/04_learning-engine/output`:

```
PYTHONPATH=. uv run python -m simulate > simulate/report-run.json
```

The numbers above are from `simulate/report-run.json` (seeds 1 to 10; about nine minutes). A smaller version of each comparison runs with the tests (`engine/tests/test_simulation.py`).
