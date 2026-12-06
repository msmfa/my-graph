"""Learners with known forgetting rates: does the engine's fit find them?

Every learner is taught new concepts each week and reviews each one when the
engine's schedule says it is due. Their true memory follows the engine's own
forgetting curve at their own speed, which the engine is not told. Two
schedulers meet the same learners with the same luck:

- ``fitted``: the engine's replay, which fits a speed to each learner's reviews;
- ``unfitted``: every learner taken to be the usual learner (speed 1).

Here every lesson is taken to be learned, so that forgetting is the only
reason for a lapse. In real use a failed review can also mean the concept was
never learned, and the fit cannot tell the two apart.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from engine import fsrs
from engine.bkt import ConceptGraph
from engine.config import EngineSettings
from engine.fsrs import Memory, Rating
from engine.model import AttemptRecord, Pack, QuestionInfo
from engine.tracing import replay_memory
from simulate.world import SimLearner, World, make_learners

START = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


@dataclass(frozen=True)
class ForgettingStudy:
    learners: int
    error_if_never_fitted: float
    """How far off "everyone is the usual learner" is: the mean of |log true speed|."""
    error_by_week: tuple[float, ...]
    """The mean of |log fitted speed - log true speed| at the start of each week."""
    rank_agreement: float
    """Spearman's rank correlation between fitted and true speeds at the end."""
    reviews_fitted: int
    reviews_unfitted: int
    recall_at_review_fitted: float
    recall_at_review_unfitted: float
    target_miss_fitted: float
    """The mean of |true chance of recall at the review - the target|."""
    target_miss_unfitted: float


@dataclass
class _Concept:
    truth: Memory
    last: datetime
    due: datetime
    reviews: int = 0


@dataclass
class _Tally:
    reviews: int = 0
    recalled: int = 0
    miss: float = 0.0


def _pack(concepts: int) -> Pack:
    names = [f"c{n}" for n in range(concepts)]
    return Pack(
        slug="simulated",
        version="0",
        graph="",
        labels={name: name for name in names},
        topics={},
        concepts=ConceptGraph({name: frozenset[str]() for name in names}),
        questions={
            f"q{n}": QuestionInfo((f"c{n}",), 3, "Recall", {}) for n in range(concepts)
        },
        misconceptions={},
    )


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    for rank, index in enumerate(order):
        ranks[index] = float(rank)
    return ranks


def _rank_agreement(first: list[float], second: list[float]) -> float:
    a, b = _ranks(first), _ranks(second)
    mean = (len(a) - 1) / 2
    top = sum((x - mean) * (y - mean) for x, y in zip(a, b, strict=True))
    bottom = sum((x - mean) ** 2 for x in a)
    return top / bottom if bottom else 0.0


def _one_learner(
    world: World,
    learner: SimLearner,
    seed: int,
    fit: bool,
    settings: EngineSettings,
    pack: Pack,
    tally: _Tally,
) -> list[float]:
    """Run one learner; return the speed the engine held at the start of each week."""
    attempts: list[AttemptRecord] = []
    concepts: dict[str, _Concept] = {}
    held = 1.0
    held_by_week: list[float] = []

    def answer(name: str, when: datetime, success: bool) -> None:
        number = len(attempts) + 1
        attempts.append(
            AttemptRecord(
                f"a{number}", number, "q" + name[1:], None, when, success, 0, None, None
            )
        )

    def reschedule() -> float:
        speed = 1.0
        if fit:
            _, reviews = replay_memory(attempts, pack, speed=1.0)
            speed = fsrs.fit_speed(reviews)
        believed, _ = replay_memory(attempts, pack, speed=speed)
        for name, (memory, last) in believed.items():
            days = fsrs.interval_days(
                memory.stability, settings.desired_retention, speed=speed
            )
            concepts[name].due = last + timedelta(days=days)
        return speed

    for day in range(world.weeks * 7):
        now = START + timedelta(days=day)
        changed = False
        for name, concept in concepts.items():
            if concept.due > now:
                continue
            elapsed = (now - concept.last).total_seconds() / 86400
            chance = fsrs.retrievability(
                elapsed, concept.truth.stability * learner.speed
            )
            throw = random.Random(
                seed * 1_000_003
                + learner.number * 10_007
                + int(name[1:]) * 101
                + concept.reviews
            ).random()
            recalled = throw < chance
            tally.reviews += 1
            tally.recalled += int(recalled)
            tally.miss += abs(chance - settings.desired_retention)
            concept.truth = fsrs.review(
                concept.truth,
                Rating.GOOD if recalled else Rating.AGAIN,
                elapsed_days=elapsed,
                speed=learner.speed,
            )
            concept.last = now
            concept.reviews += 1
            answer(name, now, recalled)
            changed = True
        if day % 7 == 0:
            held_by_week.append(held)
            for _ in range(world.lessons_per_week):
                name = f"c{len(concepts)}"
                concepts[name] = _Concept(fsrs.first_review(Rating.GOOD), now, now)
                answer(name, now, True)
            changed = True
        if changed:
            held = reschedule()
    held_by_week.append(held)
    return held_by_week


def forgetting_study(
    world: World, seed: int, settings: EngineSettings | None = None
) -> ForgettingStudy:
    settings = settings or EngineSettings()
    learners = make_learners(world, seed)
    pack = _pack(world.weeks * world.lessons_per_week)
    fitted, unfitted = _Tally(), _Tally()
    held = [
        _one_learner(world, who, seed, True, settings, pack, fitted) for who in learners
    ]
    for who in learners:
        _one_learner(world, who, seed, False, settings, pack, unfitted)

    truth = [math.log(who.speed) for who in learners]
    weeks = len(held[0])
    error_by_week = tuple(
        sum(abs(math.log(held[i][week]) - truth[i]) for i in range(len(learners)))
        / len(learners)
        for week in range(weeks)
    )
    return ForgettingStudy(
        learners=len(learners),
        error_if_never_fitted=sum(abs(value) for value in truth) / len(truth),
        error_by_week=error_by_week,
        rank_agreement=_rank_agreement([math.log(h[-1]) for h in held], truth),
        reviews_fitted=fitted.reviews,
        reviews_unfitted=unfitted.reviews,
        recall_at_review_fitted=fitted.recalled / fitted.reviews,
        recall_at_review_unfitted=unfitted.recalled / unfitted.reviews,
        target_miss_fitted=fitted.miss / fitted.reviews,
        target_miss_unfitted=unfitted.miss / unfitted.reviews,
    )
