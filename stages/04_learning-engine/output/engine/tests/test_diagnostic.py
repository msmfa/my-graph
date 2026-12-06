"""The diagnostic: which question to ask next, and when placement is done."""

from __future__ import annotations

import math
import random

import pytest

from engine.bkt import (
    BktSettings,
    ConceptGraph,
    Observation,
    guess_chance,
    predict_correct,
    slip_chance,
    update,
)
from engine.diagnostic import (
    Candidate,
    DiagnosticLimits,
    entropy,
    expected_gain,
    next_question,
    total_entropy,
)

SETTINGS = BktSettings()
LIMITS = DiagnosticLimits()

# A small map: a line of four concepts, and one concept linked to nothing.
#   one <- two <- three <- four        island
SMALL = ConceptGraph(
    {
        "one": frozenset(),
        "two": frozenset({"one"}),
        "three": frozenset({"two"}),
        "four": frozenset({"three"}),
        "island": frozenset(),
    }
)
QUESTIONS = [Candidate(f"q-{name}", name, 3) for name in SMALL.concepts]


def test_entropy_is_highest_when_nothing_is_known() -> None:
    assert entropy(0.5) == pytest.approx(1.0)
    assert entropy(0.0) == 0.0
    assert entropy(1.0) == 0.0
    assert entropy(0.9) == pytest.approx(-(0.9 * math.log2(0.9) + 0.1 * math.log2(0.1)))


def brute_force_gain(beliefs: dict[str, float], candidate: Candidate) -> float:
    """Expected fall in total uncertainty, worked out the long way."""
    slip = slip_chance(SETTINGS, candidate.difficulty)
    guess = guess_chance(SETTINGS, candidate.difficulty, hints=0)
    right = predict_correct(beliefs[candidate.concept], slip=slip, guess=guess)
    before = total_entropy(beliefs, SMALL.concepts, SETTINGS)
    gain = 0.0
    for correct, chance in ((True, right), (False, 1 - right)):
        after = update(
            beliefs,
            Observation(candidate.concept, correct, candidate.difficulty),
            SMALL,
            SETTINGS,
        )
        gain += chance * (before - total_entropy(after, SMALL.concepts, SETTINGS))
    return gain


def test_expected_gain_is_the_expected_fall_in_uncertainty() -> None:
    beliefs = {"one": 0.7, "two": 0.5, "three": 0.4, "four": 0.2, "island": 0.5}
    for candidate in QUESTIONS:
        assert expected_gain(beliefs, candidate, SMALL, SETTINGS) == pytest.approx(
            brute_force_gain(beliefs, candidate)
        )


def test_the_next_question_is_the_one_that_reduces_uncertainty_most() -> None:
    beliefs = {name: 0.5 for name in SMALL.concepts}
    gains = {q.question: brute_force_gain(beliefs, q) for q in QUESTIONS}
    best = max(gains, key=lambda question: gains[question])
    chosen = next_question(beliefs, QUESTIONS, set(), SMALL, SETTINGS, LIMITS)
    assert chosen is not None
    assert chosen.question == best
    # A question in the middle of the line tells us about its neighbours too,
    # so it beats the concept that is linked to nothing.
    assert gains[best] > gains["q-island"]
    assert chosen.concept in {"two", "three"}


def test_a_question_already_asked_is_not_asked_again() -> None:
    beliefs = {name: 0.5 for name in SMALL.concepts}
    first = next_question(beliefs, QUESTIONS, set(), SMALL, SETTINGS, LIMITS)
    assert first is not None
    second = next_question(
        beliefs, QUESTIONS, {first.question}, SMALL, SETTINGS, LIMITS
    )
    assert second is not None
    assert second.question != first.question


def test_nothing_is_asked_about_what_is_already_clear() -> None:
    beliefs = {name: 0.97 for name in SMALL.concepts}
    assert next_question(beliefs, QUESTIONS, set(), SMALL, SETTINGS, LIMITS) is None


def test_placement_stops_at_the_question_limit() -> None:
    beliefs = {name: 0.5 for name in SMALL.concepts}
    asked = {f"earlier-{n}" for n in range(15)}
    assert next_question(beliefs, QUESTIONS, asked, SMALL, SETTINGS, LIMITS) is None


def wide_map() -> tuple[ConceptGraph, list[Candidate]]:
    """Thirty concepts in three strands of ten, three questions on each."""
    requires: dict[str, frozenset[str]] = {}
    for strand in "abc":
        for step in range(10):
            name = f"{strand}{step}"
            requires[name] = frozenset({f"{strand}{step - 1}"}) if step else frozenset()
    graph = ConceptGraph(requires)
    questions = [
        Candidate(f"q-{name}-{level}", name, level)
        for name in graph.concepts
        for level in (2, 3, 4)
    ]
    return graph, questions


@pytest.mark.parametrize("seed", range(12))
def test_placement_ends_within_fifteen_questions_and_finds_the_level(seed: int) -> None:
    """A made-up learner who knows the first few concepts of each strand."""
    graph, questions = wide_map()
    rng = random.Random(seed)
    reach = {strand: rng.randint(0, 10) for strand in "abc"}
    knows = {name: int(name[1:]) < reach[name[0]] for name in graph.concepts}

    beliefs: dict[str, float] = {}
    asked: set[str] = set()
    while True:
        question = next_question(beliefs, questions, asked, graph, SETTINGS, LIMITS)
        if question is None:
            break
        asked.add(question.question)
        slip = slip_chance(SETTINGS, question.difficulty)
        guess = guess_chance(SETTINGS, question.difficulty, hints=0)
        chance = (1 - slip) if knows[question.concept] else guess
        correct = rng.random() < chance
        beliefs = update(
            beliefs,
            Observation(question.concept, correct, question.difficulty),
            graph,
            SETTINGS,
        )
    assert 1 <= len(asked) <= 15

    # Placement is useful: belief is higher on what the learner knows.
    known = [
        beliefs.get(name, SETTINGS.prior) for name in graph.concepts if knows[name]
    ]
    unknown = [
        beliefs.get(name, SETTINGS.prior) for name in graph.concepts if not knows[name]
    ]
    if known and unknown:
        assert sum(known) / len(known) > sum(unknown) / len(unknown)
