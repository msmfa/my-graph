"""Graph-aware BKT, checked against values worked out by hand.

The arithmetic is written out beside each expected value so a reader can
redo it with a calculator. A question of difficulty 1 has a slip chance of
0.05 and a guess chance of 0.25 under the default settings.
"""

from __future__ import annotations

import pytest

from engine.bkt import (
    BktSettings,
    ConceptGraph,
    Observation,
    guess_chance,
    posterior,
    predict_correct,
    slip_chance,
    target_difficulty,
    update,
)

SETTINGS = BktSettings()
# a builds on b, and b builds on c.
CHAIN = ConceptGraph({"a": frozenset({"b"}), "b": frozenset({"c"}), "c": frozenset()})
ALONE = ConceptGraph({"a": frozenset()})


def test_slip_and_guess_follow_difficulty() -> None:
    assert slip_chance(SETTINGS, 1) == pytest.approx(0.05)
    assert slip_chance(SETTINGS, 3) == pytest.approx(0.13)
    assert slip_chance(SETTINGS, 5) == pytest.approx(0.21)
    assert guess_chance(SETTINGS, 1, hints=0) == pytest.approx(0.25)
    assert guess_chance(SETTINGS, 5, hints=0) == pytest.approx(0.13)


def test_each_hint_makes_a_right_answer_weaker_evidence() -> None:
    assert guess_chance(SETTINGS, 1, hints=2) == pytest.approx(0.45)
    # However many hints, a right answer never counts against the learner.
    assert guess_chance(SETTINGS, 1, hints=9) == pytest.approx(0.60)


def test_posterior_after_a_right_answer() -> None:
    # 0.2 * 0.95 / (0.2 * 0.95 + 0.8 * 0.25) = 0.19 / 0.39
    assert posterior(0.2, correct=True, slip=0.05, guess=0.25) == pytest.approx(
        0.19 / 0.39
    )


def test_posterior_after_a_wrong_answer() -> None:
    # 0.2 * 0.05 / (0.2 * 0.05 + 0.8 * 0.75) = 0.01 / 0.61
    assert posterior(0.2, correct=False, slip=0.05, guess=0.25) == pytest.approx(
        0.01 / 0.61
    )


def test_known_sequence_of_answers_while_being_taught() -> None:
    """Right, then wrong, then right, on one concept with no links."""
    beliefs = {"a": 0.2}
    # Right: 0.19 / 0.39 = 0.487179; learning: 0.487179 + 0.512821 * 0.15 = 0.564103
    beliefs = update(beliefs, Observation("a", True, 1, taught=True), ALONE, SETTINGS)
    assert beliefs["a"] == pytest.approx(0.564103, abs=1e-6)
    # Wrong: 0.564103 * 0.05 / (0.564103 * 0.05 + 0.435897 * 0.75)
    #      = 0.028205 / 0.355128 = 0.079422; learning: + 0.920578 * 0.15 = 0.217509
    beliefs = update(beliefs, Observation("a", False, 1, taught=True), ALONE, SETTINGS)
    assert beliefs["a"] == pytest.approx(0.217509, abs=1e-6)
    # Right: 0.217509 * 0.95 / (0.217509 * 0.95 + 0.782491 * 0.25)
    #      = 0.206634 / 0.402257 = 0.513686; learning: + 0.486314 * 0.15 = 0.586633
    beliefs = update(beliefs, Observation("a", True, 1, taught=True), ALONE, SETTINGS)
    assert beliefs["a"] == pytest.approx(0.586633, abs=1e-5)


def test_no_learning_is_assumed_outside_teaching() -> None:
    """A diagnostic or review answer is evidence only."""
    beliefs = update({"a": 0.2}, Observation("a", True, 1), ALONE, SETTINGS)
    assert beliefs["a"] == pytest.approx(0.19 / 0.39)


def test_a_right_answer_with_hints_moves_belief_less() -> None:
    # guess = 0.25 + 2 * 0.10 = 0.45; 0.19 / (0.19 + 0.8 * 0.45) = 0.19 / 0.55
    beliefs = update({"a": 0.2}, Observation("a", True, 1, hints=2), ALONE, SETTINGS)
    assert beliefs["a"] == pytest.approx(0.19 / 0.55)


def test_failing_a_concept_lowers_belief_in_its_prerequisites_a_little() -> None:
    before = {"a": 0.2, "b": 0.5, "c": 0.5}
    after = update(before, Observation("a", False, 1), CHAIN, SETTINGS)
    assert after["a"] == pytest.approx(0.01 / 0.61)
    # b alone would fall to 0.5 * 0.05 / (0.5 * 0.05 + 0.5 * 0.75) = 0.0625.
    # Only 0.3 of that fall is passed on: 0.5 + 0.3 * (0.0625 - 0.5) = 0.36875
    assert after["b"] == pytest.approx(0.36875)
    # c is two links away: 0.3 * 0.3 = 0.09 of the fall: 0.5 - 0.09 * 0.4375
    assert after["c"] == pytest.approx(0.460625)
    assert after["c"] > after["b"] > after["a"]


def test_getting_a_concept_right_raises_belief_in_its_prerequisites() -> None:
    before = {"a": 0.2, "b": 0.5, "c": 0.5}
    after = update(before, Observation("a", True, 1), CHAIN, SETTINGS)
    # b alone would rise to 0.475 / 0.6 = 0.791667; 0.5 + 0.3 * 0.291667 = 0.5875
    assert after["b"] == pytest.approx(0.5875)
    # c: 0.5 + 0.09 * 0.291667 = 0.52625
    assert after["c"] == pytest.approx(0.52625)


def test_failing_a_prerequisite_lowers_belief_in_what_builds_on_it() -> None:
    before = {"a": 0.2, "b": 0.5, "c": 0.5}
    after = update(before, Observation("c", False, 1), CHAIN, SETTINGS)
    assert after["c"] == pytest.approx(0.0625)
    assert after["b"] == pytest.approx(0.36875)
    # a alone would fall to 0.01 / 0.61 = 0.016393; 0.2 + 0.09 * (0.016393 - 0.2)
    assert after["a"] == pytest.approx(0.183475, abs=1e-6)


def test_getting_a_prerequisite_right_says_nothing_about_what_builds_on_it() -> None:
    before = {"a": 0.2, "b": 0.5, "c": 0.5}
    after = update(before, Observation("c", True, 1), CHAIN, SETTINGS)
    assert after["a"] == before["a"]
    assert after["b"] == before["b"]


def test_a_concept_not_seen_before_starts_at_the_prior() -> None:
    after = update({}, Observation("a", True, 1), CHAIN, SETTINGS)
    assert after["a"] == pytest.approx(0.19 / 0.39)
    # b starts at 0.2: alone it would rise to 0.19 / 0.39; 0.2 + 0.3 * (0.487179 - 0.2)
    assert after["b"] == pytest.approx(0.2 + 0.3 * (0.19 / 0.39 - 0.2))


def test_beliefs_stay_inside_their_bounds() -> None:
    beliefs = {"a": 0.5}
    for _ in range(40):
        beliefs = update(
            beliefs, Observation("a", True, 1, taught=True), ALONE, SETTINGS
        )
    assert beliefs["a"] == pytest.approx(0.99)
    for _ in range(40):
        beliefs = update(beliefs, Observation("a", False, 5), ALONE, SETTINGS)
    assert beliefs["a"] == pytest.approx(0.01)


def test_two_routes_to_a_prerequisite_count_once() -> None:
    """d builds on b and c, which both build on a: a is two links away, once."""
    diamond = ConceptGraph(
        {
            "d": frozenset({"b", "c"}),
            "b": frozenset({"a"}),
            "c": frozenset({"a"}),
            "a": frozenset(),
        }
    )
    before = {"a": 0.5, "b": 0.5, "c": 0.5, "d": 0.5}
    after = update(before, Observation("d", True, 1), diamond, SETTINGS)
    assert after["a"] == pytest.approx(0.52625)


def test_predicted_chance_of_a_right_answer() -> None:
    # 0.6 * (1 - 0.05) + 0.4 * 0.25 = 0.67
    assert predict_correct(0.6, slip=0.05, guess=0.25) == pytest.approx(0.67)


def test_difficulty_is_chosen_for_about_three_right_in_four() -> None:
    """The target is 70 to 85% right; the middle is 77.5%."""
    # p = 0.99: level 5 gives 0.99 * 0.79 + 0.01 * 0.13 = 0.7834, the closest.
    assert target_difficulty(0.99, SETTINGS) == 5
    # p = 0.9: level 3 gives 0.9 * 0.87 + 0.1 * 0.19 = 0.802; level 4 gives
    # 0.9 * 0.83 + 0.1 * 0.16 = 0.763. Level 4 is closer to 0.775.
    assert target_difficulty(0.9, SETTINGS) == 4
    # p = 0.5: even level 1 gives only 0.6, so the easiest it is.
    assert target_difficulty(0.5, SETTINGS) == 1
