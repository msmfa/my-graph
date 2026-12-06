"""FSRS: how long a memory lasts, and when to review it.

FSRS (Free Spaced Repetition Scheduler) keeps two numbers for each memory:
its *stability*, the number of days until the chance of recall falls to 90%,
and its *difficulty*, from 1 to 10. A review moves both.

The update rules and default parameters below are FSRS-6, taken from the
reference implementation py-fsrs 6.3.4 (MIT licence, Open Spaced
Repetition). The tests compare this module with that library. What is ours
is the per-learner fit at the bottom: one number, the learner's *speed*,
which says how much longer or shorter their memories last than usual.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

DEFAULT_PARAMETERS: tuple[float, ...] = (
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    0.1542,
)

LEAST_STABILITY = 0.001
SHORTEST_INTERVAL_DAYS = 10 / (24 * 60)
"""Ten minutes: after a lapse, the next look is at least this far away."""


class Rating(IntEnum):
    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True)
class Memory:
    """The state of one memory: stability in days, difficulty from 1 to 10."""

    stability: float
    difficulty: float


@dataclass(frozen=True)
class PastReview:
    """One past review, as the fit needs it."""

    elapsed_days: float
    stability: float
    """The memory's stability going into the review, before any learner's speed."""
    recalled: bool


def rate(*, correct: bool, hints: int, confidence: float | None) -> Rating:
    """Turn an answer into an FSRS rating."""
    if not correct:
        return Rating.AGAIN
    if hints > 0:
        return Rating.HARD
    if confidence is not None and confidence >= 0.8:
        return Rating.EASY
    return Rating.GOOD


def _factor(decay: float) -> float:
    return 0.9 ** (1 / decay) - 1


def retrievability(
    elapsed_days: float,
    stability: float,
    parameters: Sequence[float] = DEFAULT_PARAMETERS,
) -> float:
    """Predicted chance of recall after this many days."""
    decay = -parameters[20]
    return (1 + _factor(decay) * max(0.0, elapsed_days) / stability) ** decay


LONGEST_INTERVAL_DAYS = 36500.0
"""No review is put off for more than a hundred years, as in py-fsrs."""


def interval_days(
    stability: float,
    desired_retention: float = 0.9,
    parameters: Sequence[float] = DEFAULT_PARAMETERS,
    *,
    speed: float = 1.0,
) -> float:
    """Days until predicted recall falls to the desired retention.

    ``speed`` is the learner's fitted speed: below 1, their memories fade
    faster than usual and the review comes sooner.
    """
    decay = -parameters[20]
    days = (stability * speed / _factor(decay)) * (desired_retention ** (1 / decay) - 1)
    return min(LONGEST_INTERVAL_DAYS, max(SHORTEST_INTERVAL_DAYS, days))


def _clamp_difficulty(difficulty: float) -> float:
    return min(10.0, max(1.0, difficulty))


def _initial_difficulty(rating: Rating, parameters: Sequence[float]) -> float:
    return parameters[4] - math.exp(parameters[5] * (rating - 1)) + 1


def first_review(
    rating: Rating, parameters: Sequence[float] = DEFAULT_PARAMETERS
) -> Memory:
    """The memory after the first answer on a concept."""
    return Memory(
        stability=max(LEAST_STABILITY, parameters[rating - 1]),
        difficulty=_clamp_difficulty(_initial_difficulty(rating, parameters)),
    )


def _next_difficulty(
    difficulty: float, rating: Rating, parameters: Sequence[float]
) -> float:
    change = -(parameters[6] * (rating - 3))
    damped = difficulty + (10.0 - difficulty) * change / 9.0
    easiest = _initial_difficulty(Rating.EASY, parameters)
    return _clamp_difficulty(parameters[7] * easiest + (1 - parameters[7]) * damped)


def _same_day_stability(
    stability: float, rating: Rating, parameters: Sequence[float]
) -> float:
    increase = math.exp(parameters[17] * (rating - 3 + parameters[18])) * (
        stability ** -parameters[19]
    )
    if rating is not Rating.AGAIN:
        increase = max(increase, 1.0)
    return stability * increase


def _stability_after_forgetting(
    memory: Memory, recall: float, parameters: Sequence[float]
) -> float:
    long_term = (
        parameters[11]
        * (memory.difficulty ** -parameters[12])
        * (((memory.stability + 1) ** parameters[13]) - 1)
        * math.exp((1 - recall) * parameters[14])
    )
    short_term = memory.stability / math.exp(parameters[17] * parameters[18])
    return min(long_term, short_term)


def _stability_after_recall(
    memory: Memory, recall: float, rating: Rating, parameters: Sequence[float]
) -> float:
    hard_penalty = parameters[15] if rating is Rating.HARD else 1.0
    easy_bonus = parameters[16] if rating is Rating.EASY else 1.0
    return memory.stability * (
        1
        + math.exp(parameters[8])
        * (11 - memory.difficulty)
        * (memory.stability ** -parameters[9])
        * (math.exp((1 - recall) * parameters[10]) - 1)
        * hard_penalty
        * easy_bonus
    )


def review(
    memory: Memory,
    rating: Rating,
    *,
    elapsed_days: float,
    parameters: Sequence[float] = DEFAULT_PARAMETERS,
    speed: float = 1.0,
) -> Memory:
    """The memory after a later answer, ``elapsed_days`` after the one before.

    ``speed`` is the learner's fitted speed; it changes how likely recall
    was judged to be, and so how much a success or a lapse teaches.
    """
    if elapsed_days < 1:
        stability = _same_day_stability(memory.stability, rating, parameters)
    else:
        recall = retrievability(elapsed_days, memory.stability * speed, parameters)
        if rating is Rating.AGAIN:
            stability = _stability_after_forgetting(memory, recall, parameters)
        else:
            stability = _stability_after_recall(memory, recall, rating, parameters)
    return Memory(
        stability=max(LEAST_STABILITY, stability),
        difficulty=_next_difficulty(memory.difficulty, rating, parameters),
    )


# --------------------------------------------------------------------------
# Fitting to one learner
# --------------------------------------------------------------------------

_SPEED_PRIOR_SPREAD = 0.5
"""How far from the usual learner we expect a learner to be, in log units."""
_SPEED_GRID = [step / 50 for step in range(-100, 101)]
"""Candidate speeds from e^-2 (about 0.14) to e^2 (about 7.4), in log units."""


def fit_speed(
    reviews: Sequence[PastReview],
    parameters: Sequence[float] = DEFAULT_PARAMETERS,
) -> float:
    """The learner's speed that best explains their own reviews.

    A speed of 1 is the usual learner. Each review is one piece of evidence:
    was the memory recalled after that many days? The fit starts from the
    belief that the learner is usual and moves as their reviews accumulate,
    so three lapses cannot swing it far but three hundred can. Reviews on
    the same day as the one before say nothing about forgetting and are
    left out.

    This is an approximation. Each review's stability is taken as given,
    worked out for the usual learner, and only scaled by the candidate
    speed; it is not worked out afresh for each candidate. The exact fit
    would follow each memory forward under each speed and costs many times
    more.
    """
    spaced = [past for past in reviews if past.elapsed_days >= 1]

    def log_belief(log_speed: float) -> float:
        total = -0.5 * (log_speed / _SPEED_PRIOR_SPREAD) ** 2
        speed = math.exp(log_speed)
        for past in spaced:
            recall = retrievability(
                past.elapsed_days, past.stability * speed, parameters
            )
            recall = min(1 - 1e-9, max(1e-9, recall))
            total += math.log(recall if past.recalled else 1 - recall)
        return total

    return math.exp(max(_SPEED_GRID, key=log_belief))
