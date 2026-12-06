"""The made-up world: learners, and what happens when they are taught.

Each learner has a known forgetting rate (``speed``: how long their memories
last next to the usual learner's) and a hidden best approach (``fit``: how
well each named approach suits them, from 0 to 1). The engine sees neither.

What a lesson leads to:

- *Whether it was learned* depends on the fit alone.
- *Soon after the lesson* the engine sees the two stand-ins the spec names:
  a grade for how well the learner explained their answer, and whether they
  recalled the concept unaided the next day. Both are better when the lesson
  was learned. The usual approach (worked examples first) looks better still
  on both, by a bonus that does not last: a worked example just seen is easy
  to repeat. This is the "fluency" effect the spec's delayed reward exists
  to see past. Whether an answer in the lesson was right is not looked at.
- *A week later*, something learned is recalled with the chance the engine's
  own forgetting curve gives for that learner's speed; something never
  learned is recalled only by a lucky guess. Transfer needs recall, and then
  depends on the fit. Fewer hints are needed the better the fit.

Every lesson's luck is drawn from the seed, the learner and the lesson's
number alone, so two ways of choosing meet the same learners with the same
luck, and only their choices differ.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Literal

from engine import fsrs

Scenario = Literal["varied", "one-best", "default-best", "no-difference"]


@dataclass(frozen=True)
class World:
    approaches: tuple[str, ...] = (
        "worked-example-first",
        "socratic-contrast",
        "analogy-led",
        "retrieval-first",
    )
    default: str = "worked-example-first"
    bands: tuple[str, ...] = ("Age13to15", "Age16to17", "Age18Plus")
    learners_per_band: int = 60
    weeks: int = 24
    lessons_per_week: int = 3
    joining_weeks: int = 8
    """Learners join over this many weeks, so later ones can start from earlier ones' results."""
    test_delay_days: float = 7.0
    scenario: Scenario = "varied"
    best_fit: float = 0.85
    other_fit: float = 0.45
    fit_noise: float = 0.05
    band_leaning: float = 0.6
    """The share of an age band whose best approach is the band's typical one."""
    default_best_share: float | None = None
    """In the varied world: the share of learners the usual approach suits best.
    Left out, it is about one in ten (whoever draws it when not leaning with their band)."""
    fluency_bonus: float = 0.15
    """What the usual approach adds to how a lesson looks soon after, learned or not."""
    shallow_next_day: float = 0.3
    """The chance of recalling, the next day, a lesson that was not learned."""
    speed_spread: float = 0.5
    learned_floor: float = 0.25
    learned_gain: float = 0.7
    relearn_bonus: float = 0.1
    guess_recall: float = 0.08


@dataclass(frozen=True)
class SimLearner:
    number: int
    band: str
    joins_week: int
    speed: float
    fit: dict[str, float]
    best: str


@dataclass(frozen=True)
class Luck:
    """The dice for one lesson, thrown before any choice is made."""

    soon: tuple[float, float, float, float]
    learned: float
    recall: float
    transfer: float
    hint: float


def make_learners(world: World, seed: int) -> list[SimLearner]:
    rng = random.Random(f"learners-{seed}")
    others = [name for name in world.approaches if name != world.default]
    learners: list[SimLearner] = []
    for index, band in enumerate(world.bands):
        typical = others[index % len(others)]
        for _ in range(world.learners_per_band):
            speed = rng.lognormvariate(0.0, world.speed_spread)
            joins = rng.randrange(world.joining_weeks + 1)
            drawn = (
                typical
                if rng.random() < world.band_leaning
                else rng.choice(world.approaches)
            )
            noise = {name: rng.gauss(0.0, world.fit_noise) for name in world.approaches}
            if world.default_best_share is not None:
                # Drawn last, so that the other draws are the same with it or without.
                suited = rng.random() < world.default_best_share
                leaning = rng.random() < world.band_leaning
                elsewhere = rng.choice(others)
                drawn = world.default if suited else typical if leaning else elsewhere
            if world.scenario == "no-difference":
                best = world.default
                fit = {name: 0.6 for name in world.approaches}
            else:
                if world.scenario == "one-best":
                    best = others[0]
                elif world.scenario == "default-best":
                    best = world.default
                else:
                    best = drawn
                top = min(0.95, max(0.7, world.best_fit + noise[best]))
                fit = {
                    name: min(top - 0.1, max(0.05, world.other_fit + noise[name]))
                    for name in world.approaches
                }
                fit[best] = top
            learners.append(SimLearner(len(learners), band, joins, speed, fit, best))
    return learners


def luck_of(seed: int, learner: int, lesson: int) -> Luck:
    rng = random.Random(seed * 1_000_003 + learner * 10_007 + lesson)
    throws = [rng.random() for _ in range(8)]
    return Luck((throws[0], throws[1], throws[2], throws[3]), *throws[4:])


def soon_after(
    world: World, learner: SimLearner, approach: str, learned: bool, luck: Luck
) -> tuple[float, bool]:
    """What the engine sees before the delayed test.

    A grade from 0 to 1 for the learner's explanation, and whether they
    recalled the concept unaided the next day.
    """
    bonus = world.fluency_bonus if approach == world.default else 0.0
    usual = 0.2 + (0.45 if learned else 0.0) + 0.2 * learner.fit[approach] + bonus
    grade = min(1.0, max(0.0, usual + 0.3 * (luck.soon[0] - 0.5)))
    if learned:
        first = fsrs.first_review(fsrs.Rating.GOOD)
        chance = fsrs.retrievability(1.0, first.stability * learner.speed)
    else:
        chance = world.shallow_next_day
    return grade, luck.soon[1] < min(0.98, chance + bonus)


def is_learned(
    world: World, learner: SimLearner, approach: str, again: bool, luck: Luck
) -> bool:
    chance = world.learned_floor + world.learned_gain * learner.fit[approach]
    if again:
        chance += world.relearn_bonus
    return luck.learned < min(0.98, chance)


def recall_chance(world: World, learner: SimLearner, learned: bool) -> float:
    """The chance of recalling a lesson at the delayed test."""
    if not learned:
        return world.guess_recall
    first = fsrs.first_review(fsrs.Rating.GOOD)
    return fsrs.retrievability(world.test_delay_days, first.stability * learner.speed)


def delayed_result(
    world: World, learner: SimLearner, approach: str, learned: bool, luck: Luck
) -> tuple[float, float, float]:
    """Delayed recall, transfer success and hint use, each from 0 to 1."""
    fit = learner.fit[approach]
    recalled = luck.recall < recall_chance(world, learner, learned)
    transferred = recalled and luck.transfer < 0.2 + 0.7 * fit
    if not recalled:
        hint_use = 1.0
    elif luck.hint < 0.4 + 0.5 * fit:
        hint_use = 0.0
    else:
        hint_use = 0.5
    return (1.0 if recalled else 0.0, 1.0 if transferred else 0.0, hint_use)
