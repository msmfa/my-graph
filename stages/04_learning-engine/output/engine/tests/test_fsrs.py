"""FSRS memory model and review scheduling.

The update rules are checked against the reference library (py-fsrs, the
scheduler's own authors), and the scheduling and per-learner fitting against
properties the spec asks for.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta

import pytest
from fsrs import Card, Scheduler
from fsrs import Rating as ReferenceRating

from engine.fsrs import (
    DEFAULT_PARAMETERS,
    Memory,
    PastReview,
    Rating,
    first_review,
    fit_speed,
    interval_days,
    rate,
    retrievability,
    review,
)

START = datetime(2026, 1, 5, 16, 0, tzinfo=UTC)

# Ratings and the whole days since the review before. Zero means the same day.
SEQUENCES: list[list[tuple[Rating, int]]] = [
    [(Rating.GOOD, 0), (Rating.GOOD, 3), (Rating.GOOD, 9), (Rating.GOOD, 30)],
    [(Rating.AGAIN, 0), (Rating.GOOD, 1), (Rating.HARD, 2), (Rating.EASY, 6)],
    [(Rating.EASY, 0), (Rating.AGAIN, 20), (Rating.HARD, 0), (Rating.GOOD, 4)],
    [(Rating.HARD, 0), (Rating.HARD, 1), (Rating.AGAIN, 5), (Rating.AGAIN, 0)],
    [(Rating.GOOD, 0), (Rating.EASY, 0), (Rating.GOOD, 50), (Rating.AGAIN, 200)],
]


@pytest.mark.parametrize("sequence", SEQUENCES)
def test_memory_updates_match_the_reference_scheduler(
    sequence: list[tuple[Rating, int]],
) -> None:
    reference = Scheduler(learning_steps=(), relearning_steps=(), enable_fuzzing=False)
    card = Card()
    when = START
    memory: Memory | None = None
    for rating, gap in sequence:
        when = when + timedelta(days=gap, minutes=5)
        card, _ = reference.review_card(card, ReferenceRating(int(rating)), when)
        if memory is None:
            memory = first_review(rating)
        else:
            memory = review(memory, rating, elapsed_days=float(gap))
        assert card.stability is not None and card.difficulty is not None
        assert memory.stability == pytest.approx(card.stability, rel=1e-9)
        assert memory.difficulty == pytest.approx(card.difficulty, rel=1e-9)


def test_retrievability_matches_the_reference_scheduler() -> None:
    reference = Scheduler(learning_steps=(), relearning_steps=(), enable_fuzzing=False)
    card, _ = reference.review_card(Card(), ReferenceRating.Good, START)
    memory = first_review(Rating.GOOD)
    for days in (0, 1, 3, 10, 100):
        expected = reference.get_card_retrievability(card, START + timedelta(days=days))
        assert retrievability(days, memory.stability) == pytest.approx(expected)


def test_recall_is_certain_at_once_and_ninety_percent_after_one_stability() -> None:
    """Stability is defined as the days it takes recall to fall to 90%."""
    assert retrievability(0, 12.0) == pytest.approx(1.0)
    assert retrievability(12.0, 12.0) == pytest.approx(0.9)
    assert retrievability(40.0, 12.0) < retrievability(20.0, 12.0) < 0.9


@pytest.mark.parametrize("stability", [0.3, 2.3065, 15.0, 120.0])
@pytest.mark.parametrize("target", [0.8, 0.9, 0.95])
def test_a_review_is_scheduled_just_before_predicted_forgetting(
    stability: float, target: float
) -> None:
    """At the scheduled moment, predicted recall has only just reached the target."""
    days = interval_days(stability, desired_retention=target)
    assert retrievability(days, stability) == pytest.approx(target)
    assert retrievability(days * 0.9, stability) > target


def test_a_fast_forgetter_is_scheduled_sooner() -> None:
    usual = interval_days(15.0, desired_retention=0.9)
    sooner = interval_days(15.0, desired_retention=0.9, speed=0.5)
    assert sooner == pytest.approx(usual * 0.5)
    # For this learner, recall at the scheduled time is back at the target.
    assert retrievability(sooner, 15.0 * 0.5) == pytest.approx(0.9)


def test_an_interval_is_never_shorter_than_ten_minutes() -> None:
    assert interval_days(0.001) == pytest.approx(10 / (24 * 60))


def test_rating_an_answer() -> None:
    assert rate(correct=False, hints=0, confidence=0.9) is Rating.AGAIN
    assert rate(correct=True, hints=1, confidence=0.9) is Rating.HARD
    assert rate(correct=True, hints=0, confidence=0.9) is Rating.EASY
    assert rate(correct=True, hints=0, confidence=0.5) is Rating.GOOD
    assert rate(correct=True, hints=0, confidence=None) is Rating.GOOD


def simulated_reviews(true_speed: float, count: int, seed: int) -> list[PastReview]:
    """Reviews of a made-up learner whose memories last true_speed times as long."""
    rng = random.Random(seed)
    reviews: list[PastReview] = []
    for _ in range(count):
        stability = rng.choice([2.0, 5.0, 10.0, 20.0, 40.0])
        elapsed = stability * rng.uniform(0.5, 2.0)
        recalled = rng.random() < retrievability(elapsed, stability * true_speed)
        reviews.append(PastReview(elapsed, stability, recalled))
    return reviews


def test_with_no_reviews_the_fit_is_the_usual_learner() -> None:
    assert fit_speed([]) == pytest.approx(1.0)


@pytest.mark.parametrize("true_speed", [0.4, 2.5])
def test_the_fit_moves_towards_the_learners_own_forgetting(true_speed: float) -> None:
    """More reviews, closer fit; and always on the right side of the usual.

    The fit is cautious on purpose: it starts from the usual learner, and
    one review says little, because the forgetting curve is flat. After 400
    reviews it has covered at least three quarters of the way.
    """
    distances: list[float] = []
    for count in (10, 40, 400):
        fits = [
            fit_speed(simulated_reviews(true_speed, count, seed)) for seed in range(20)
        ]
        mean_log = sum(math.log(fit) for fit in fits) / len(fits)
        distances.append(abs(mean_log - math.log(true_speed)))
        assert (mean_log < 0) == (true_speed < 1)
    assert distances[0] > distances[1] > distances[2]
    assert distances[2] < 0.25 * abs(math.log(true_speed))


def test_a_few_reviews_cannot_swing_the_fit_far() -> None:
    """Three lapses in a row are weak evidence; the fit stays near the usual."""
    lapses = [PastReview(5.0, 10.0, False)] * 3
    assert 0.5 < fit_speed(lapses) < 1.0


def test_same_day_reviews_do_not_inform_the_fit() -> None:
    crammed = [PastReview(0.01, 10.0, True)] * 50
    assert fit_speed(crammed) == pytest.approx(1.0)


def test_the_default_parameters_are_the_reference_ones() -> None:
    assert Scheduler().parameters == pytest.approx(DEFAULT_PARAMETERS)


def test_no_review_is_put_off_for_more_than_a_hundred_years() -> None:
    assert interval_days(1e12) == pytest.approx(36500.0)
    assert interval_days(1e300, speed=1e6) == pytest.approx(36500.0)
