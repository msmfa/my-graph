"""The chooser against the fixed default, on the same learners with the same luck.

The ways of choosing an approach:

- ``fixed-default``: always the usual approach;
- ``bandit``: the engine's chooser, with everything it has;
- ``bandit-no-similar``: the same without starting beliefs from similar learners;
- ``bandit-stand-ins-only``: the same, but the delayed results never arrive;
- ``random``: any approach, with an equal chance each, learning nothing. Where
  the usual approach suits few learners, this too beats the fixed default, so
  it is the chooser's second baseline.

Beliefs are built by the engine's own functions (``prior_from_similar``,
``posterior``, ``stand_in_value``, ``outcome_of``, ``reward``, ``sample``).
A lesson's stand-in is entered as soon as the lesson is over, though one of
its two parts is a recall a day later: every lesson here is at least a day
before the learner's next.

Two things are simpler here than in the engine, and the report says so. The
engine judges a concept's first decision apart from every later decision on
it, and a lesson there is several decisions (learn, practise, explain). Here
a lesson is one decision, so the "later" decisions are only concepts taught
again after a failed test. And every lesson here gets both parts of the
stand-in, where the engine gives the recall part only to the latest decision
on a concept before the answer that shows the recall.

The ledger below only
keeps running totals so that a run of many learners stays quick; a test
checks that it gives the beliefs the engine gives for the same history.
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field

from engine import bandit
from engine.bandit import Arm, Outcome
from engine.config import EngineSettings
from simulate.world import (
    Luck,
    World,
    delayed_result,
    is_learned,
    luck_of,
    make_learners,
    soon_after,
)

POLICIES = (
    "fixed-default",
    "random",
    "bandit",
    "bandit-no-similar",
    "bandit-stand-ins-only",
)
LEARNS_NOTHING = ("fixed-default", "random")
FIRST_LESSONS = 3


@dataclass(frozen=True)
class Result:
    policy: str
    seed: int
    tests: int
    delayed_recall: float
    transfer: float
    hint_use: float
    reward: float
    best_share: float
    """The share of lessons taught with the learner's hidden best approach."""
    best_share_first_lessons: float
    """The same, over each learner's first three lessons."""
    best_share_by_week: tuple[float, ...]
    recall_by_week: tuple[float, ...]
    approach_share: dict[str, float]


class Ledger:
    """Every learner's results so far, held as the engine would hold them."""

    def __init__(
        self, approaches: Sequence[str], default: str, settings: EngineSettings
    ) -> None:
        self._approaches = tuple(sorted(approaches))
        self._default = default
        self._settings = settings
        self._own: dict[tuple[int, str], dict[int, Outcome]] = {}
        self._totals: dict[tuple[str, str], dict[str, list[float]]] = {}
        self._with_results: dict[tuple[str, str], dict[int, int]] = {}

    def _set(
        self,
        learner: int,
        band: str,
        context: str,
        decision: int,
        outcome: Outcome | None,
    ) -> None:
        own = self._own.setdefault((learner, context), {})
        totals = self._totals.setdefault(
            (band, context), {name: [0.0, 0.0] for name in self._approaches}
        )
        counted = self._with_results.setdefault((band, context), {})
        earlier = own.pop(decision, None)
        if earlier is not None:
            totals[earlier.approach][0] -= earlier.weight * earlier.value
            totals[earlier.approach][1] -= earlier.weight * (1 - earlier.value)
            counted[learner] -= 1
        if outcome is not None:
            own[decision] = outcome
            totals[outcome.approach][0] += outcome.weight * outcome.value
            totals[outcome.approach][1] += outcome.weight * (1 - outcome.value)
            counted[learner] = counted.get(learner, 0) + 1

    def stand_in(
        self,
        *,
        learner: int,
        band: str,
        context: str,
        decision: int,
        approach: str,
        value: float | None,
    ) -> None:
        """A lesson's stand-in is in; its delayed result is not."""
        outcome = bandit.outcome_of(approach, None, value, self._settings.weights)
        self._set(learner, band, context, decision, outcome)

    def real_result(
        self,
        *,
        learner: int,
        band: str,
        context: str,
        decision: int,
        approach: str,
        recall: float,
        transfer: float,
        hint_use: float,
    ) -> float:
        """The delayed result arrives and takes the stand-in's place."""
        value = bandit.reward(recall, transfer, hint_use, self._settings.weights)
        outcome = bandit.outcome_of(approach, value, None, self._settings.weights)
        self._set(learner, band, context, decision, outcome)
        return value

    def arms(
        self, *, learner: int, band: str, context: str, use_similar: bool = True
    ) -> dict[str, Arm]:
        own = list(self._own.get((learner, context), {}).values())
        similar: list[Outcome] = []
        counted = self._with_results.get((band, context), {})
        others = sum(1 for other, n in counted.items() if n > 0 and other != learner)
        if use_similar and others >= self._settings.least_similar_learners:
            totals = self._totals[(band, context)]
            for name in self._approaches:
                good = totals[name][0] - sum(
                    o.weight * o.value for o in own if o.approach == name
                )
                poor = totals[name][1] - sum(
                    o.weight * (1 - o.value) for o in own if o.approach == name
                )
                good, poor = max(0.0, good), max(0.0, poor)
                if good + poor > 1e-12:
                    similar.append(Outcome(name, good / (good + poor), good + poor))
        prior = bandit.prior_from_similar(
            self._approaches,
            similar,
            default=self._default,
            strength=self._settings.prior_strength,
        )
        return bandit.posterior(prior, own)


@dataclass
class _Pending:
    decision: int
    concept: int
    approach: str
    context: str
    learned: bool
    luck: Luck


@dataclass
class _Progress:
    lessons: int = 0
    next_concept: int = 0
    again: deque[int] = field(default_factory=lambda: deque[int]())
    pending: list[_Pending] = field(default_factory=lambda: list[_Pending]())


def _share(hits: int, total: int) -> float:
    return hits / total if total else 0.0


def run(
    world: World, policy: str, seed: int, settings: EngineSettings | None = None
) -> Result:
    if policy not in POLICIES:
        raise ValueError(f"no such way of choosing: {policy}")
    settings = settings or EngineSettings()
    learners = make_learners(world, seed)
    rng = random.Random(f"choices-{seed}")
    ledger = Ledger(world.approaches, world.default, settings)
    progress = {learner.number: _Progress() for learner in learners}

    tests = recalled = transferred = 0
    hint_use = reward = 0.0
    lessons = best = first_lessons = first_best = 0
    used: dict[str, int] = {}
    best_by_week: list[float] = []
    recall_by_week: list[float] = []

    for week in range(world.weeks):
        week_lessons = week_best = week_tests = week_recalled = 0
        for learner in learners:
            if learner.joins_week > week:
                continue
            mine = progress[learner.number]
            due, mine.pending = mine.pending, []
            for lesson in due:
                recall, transfer, hints = delayed_result(
                    world, learner, lesson.approach, lesson.learned, lesson.luck
                )
                value = bandit.reward(recall, transfer, hints, settings.weights)
                if policy not in (*LEARNS_NOTHING, "bandit-stand-ins-only"):
                    ledger.real_result(
                        learner=learner.number,
                        band=learner.band,
                        context=lesson.context,
                        decision=lesson.decision,
                        approach=lesson.approach,
                        recall=recall,
                        transfer=transfer,
                        hint_use=hints,
                    )
                tests += 1
                week_tests += 1
                recalled += int(recall)
                week_recalled += int(recall)
                transferred += int(transfer)
                hint_use += hints
                reward += value
                if not recall:
                    mine.again.append(lesson.concept)

            for _ in range(world.lessons_per_week):
                if mine.again:
                    concept, context = mine.again.popleft(), "later"
                else:
                    concept, context = mine.next_concept, "first"
                    mine.next_concept += 1
                if policy == "fixed-default":
                    approach = world.default
                elif policy == "random":
                    approach = rng.choice(world.approaches)
                else:
                    arms = ledger.arms(
                        learner=learner.number,
                        band=learner.band,
                        context=context,
                        use_similar=policy != "bandit-no-similar",
                    )
                    approach = bandit.sample(arms, rng)
                luck = luck_of(seed, learner.number, mine.lessons)
                learned = is_learned(world, learner, approach, context == "later", luck)
                if policy not in LEARNS_NOTHING:
                    grade, next_day = soon_after(
                        world, learner, approach, learned, luck
                    )
                    ledger.stand_in(
                        learner=learner.number,
                        band=learner.band,
                        context=context,
                        decision=mine.lessons,
                        approach=approach,
                        value=bandit.stand_in_value([grade], next_day),
                    )
                mine.pending.append(
                    _Pending(
                        mine.lessons,
                        concept,
                        approach,
                        context,
                        learned,
                        luck,
                    )
                )
                is_best = approach == learner.best
                lessons += 1
                week_lessons += 1
                best += int(is_best)
                week_best += int(is_best)
                if mine.lessons < FIRST_LESSONS:
                    first_lessons += 1
                    first_best += int(is_best)
                used[approach] = used.get(approach, 0) + 1
                mine.lessons += 1
        best_by_week.append(_share(week_best, week_lessons))
        recall_by_week.append(_share(week_recalled, week_tests))

    return Result(
        policy=policy,
        seed=seed,
        tests=tests,
        delayed_recall=_share(recalled, tests),
        transfer=_share(transferred, tests),
        hint_use=hint_use / tests if tests else 0.0,
        reward=reward / tests if tests else 0.0,
        best_share=_share(best, lessons),
        best_share_first_lessons=_share(first_best, first_lessons),
        best_share_by_week=tuple(best_by_week),
        recall_by_week=tuple(recall_by_week),
        approach_share={name: count / lessons for name, count in sorted(used.items())},
    )


def compare(
    world: World, seed: int, settings: EngineSettings | None = None
) -> dict[str, Result]:
    """Every way of choosing, on the same learners with the same luck."""
    return {policy: run(world, policy, seed, settings) for policy in POLICIES}
