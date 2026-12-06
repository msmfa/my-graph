"""The approach chooser: Thompson sampling over a small set of named approaches."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from engine.bandit import (
    Arm,
    AttemptSummary,
    Outcome,
    RewardWeights,
    choose,
    normalise_reward,
    outcome_of,
    posterior,
    prior_from_similar,
    proxy_value,
    reward,
)

APPROACHES = ["worked-example-first", "socratic-contrast", "faded-steps"]


def same(arm: Arm, alpha: float, beta: float) -> bool:
    return arm.alpha == pytest.approx(alpha) and arm.beta == pytest.approx(beta)


DEFAULT = "worked-example-first"
WEIGHTS = RewardWeights()


def test_reward_is_durable_learning_minus_heavy_hint_use() -> None:
    # 0.6 * 1.0 + 0.4 * 0.5 - 0.2 * 0.25 = 0.75
    assert reward(1.0, 0.5, 0.25, WEIGHTS) == pytest.approx(0.75)
    assert reward(0.0, 0.0, 1.0, WEIGHTS) == pytest.approx(-0.2)
    assert reward(1.0, 1.0, 0.0, WEIGHTS) == pytest.approx(1.0)


def test_reward_is_put_on_a_scale_from_nought_to_one() -> None:
    # The worst is -0.2 and the best 1.0, a range of 1.2.
    assert normalise_reward(-0.2, WEIGHTS) == pytest.approx(0.0)
    assert normalise_reward(1.0, WEIGHTS) == pytest.approx(1.0)
    assert normalise_reward(0.75, WEIGHTS) == pytest.approx(0.95 / 1.2)


def test_with_no_evidence_the_default_approach_has_a_small_head_start() -> None:
    arms = prior_from_similar(APPROACHES, [], default=DEFAULT)
    assert arms[DEFAULT] == Arm(2.0, 1.0)
    assert arms["socratic-contrast"] == Arm(1.0, 1.0)
    assert arms["faded-steps"] == Arm(1.0, 1.0)


def test_priors_come_from_similar_learners_but_stay_weak() -> None:
    """Forty good results for one approach among similar learners count as four."""
    similar = [Outcome("socratic-contrast", 0.9, 1.0)] * 40
    arms = prior_from_similar(APPROACHES, similar, default=DEFAULT, strength=4.0)
    # 40 results worth 36 successes and 4 failures, scaled by 4 / 40.
    assert same(arms["socratic-contrast"], 1 + 3.6, 1 + 0.4)
    assert arms[DEFAULT] == Arm(1.0, 1.0)
    assert arms["socratic-contrast"].mean > arms[DEFAULT].mean


def test_a_little_evidence_from_similar_learners_is_not_scaled_up() -> None:
    similar = [Outcome("faded-steps", 1.0, 1.0)] * 2
    arms = prior_from_similar(APPROACHES, similar, default=DEFAULT, strength=4.0)
    assert same(arms["faded-steps"], 3.0, 1.0)


def test_the_learners_own_results_update_the_prior() -> None:
    prior = prior_from_similar(APPROACHES, [], default=DEFAULT)
    own = [
        Outcome("socratic-contrast", 0.8, 1.0),
        Outcome("socratic-contrast", 0.5, 0.3),
        Outcome(DEFAULT, 0.0, 1.0),
    ]
    arms = posterior(prior, own)
    # 1 + 0.8 + 0.3 * 0.5 = 1.95 and 1 + 0.2 + 0.3 * 0.5 = 1.35
    assert same(arms["socratic-contrast"], 1.95, 1.35)
    assert same(arms[DEFAULT], 2.0, 2.0)
    assert arms["faded-steps"] == Arm(1.0, 1.0)


def test_own_evidence_outgrows_the_prior() -> None:
    similar = [Outcome(DEFAULT, 0.9, 1.0)] * 100
    prior = prior_from_similar(APPROACHES, similar, default=DEFAULT)
    own = [Outcome(DEFAULT, 0.1, 1.0)] * 20 + [Outcome("faded-steps", 0.9, 1.0)] * 20
    arms = posterior(prior, own)
    assert arms["faded-steps"].mean > arms[DEFAULT].mean


def test_short_term_results_stand_in_until_the_real_result_arrives() -> None:
    attempts = [AttemptSummary(success=True, hints=0, explanation_score=0.8)]
    stand_in = outcome_of("socratic-contrast", None, attempts, WEIGHTS)
    assert stand_in is not None
    assert stand_in.weight == pytest.approx(0.3)
    assert stand_in.value == pytest.approx(proxy_value(attempts))

    real = outcome_of("socratic-contrast", 0.75, attempts, WEIGHTS)
    assert real is not None
    assert real.weight == pytest.approx(1.0)
    assert real.value == pytest.approx(0.95 / 1.2)


def test_a_decision_with_no_answers_and_no_result_says_nothing() -> None:
    assert outcome_of("socratic-contrast", None, [], WEIGHTS) is None


def test_short_term_value_blends_success_explanation_and_hints() -> None:
    # 0.5 * 1 + 0.3 * 0.8 + 0.2 * (1 - 0 / 3) = 0.94
    assert proxy_value([AttemptSummary(True, 0, 0.8)]) == pytest.approx(0.94)
    # With no explanation graded, success stands in: 0.5 * 0 + 0.3 * 0 + 0.2 * (1 - 3/3)
    assert proxy_value([AttemptSummary(False, 5, None)]) == pytest.approx(0.0)
    # The mean over the attempts made under the decision.
    both = [AttemptSummary(True, 0, 0.8), AttemptSummary(False, 5, None)]
    assert proxy_value(both) == pytest.approx(0.47)


def test_choice_follows_the_chance_of_being_best() -> None:
    """Thompson sampling: an approach is tried as often as it is likely the best."""
    arms = {
        "worked-example-first": Arm(8.0, 4.0),
        "socratic-contrast": Arm(4.0, 8.0),
        "faded-steps": Arm(1.0, 1.0),
    }
    rng = random.Random(7)
    picks = Counter(choose(arms, rng).approach for _ in range(4000))

    check = random.Random(11)
    best = Counter[str]()
    for _ in range(40000):
        draws = {
            name: check.betavariate(arm.alpha, arm.beta) for name, arm in arms.items()
        }
        best[max(draws, key=lambda name: draws[name])] += 1
    for name in arms:
        assert picks[name] / 4000 == pytest.approx(best[name] / 40000, abs=0.03)
    assert (
        picks["worked-example-first"]
        > picks["faded-steps"]
        > picks["socratic-contrast"]
    )


def test_a_choice_reports_its_propensity_and_alternatives() -> None:
    arms = {
        "worked-example-first": Arm(30.0, 2.0),
        "socratic-contrast": Arm(2.0, 30.0),
    }
    choice = choose(arms, random.Random(3))
    assert choice.approach == "worked-example-first"
    assert choice.alternatives == ("socratic-contrast",)
    assert 0.95 < choice.propensity <= 1.0
    assert not choice.exploring


def test_propensity_is_never_zero() -> None:
    """Even a long shot has a recorded chance, so results can be reweighted later."""
    arms = {"a": Arm(1.0, 60.0), "b": Arm(60.0, 1.0)}
    seen = {choose(arms, random.Random(seed)).propensity for seed in range(30)}
    assert all(0 < value <= 1 for value in seen)


def test_trying_something_other_than_the_current_best_is_marked_as_exploring() -> None:
    arms = {"a": Arm(6.0, 4.0), "b": Arm(5.0, 5.0)}
    kinds = {
        (choice.approach, choice.exploring)
        for choice in (choose(arms, random.Random(seed)) for seed in range(60))
    }
    assert ("a", False) in kinds
    assert ("b", True) in kinds
    assert ("a", True) not in kinds


def test_one_approach_is_chosen_with_certainty() -> None:
    choice = choose({"only": Arm(1.0, 1.0)}, random.Random(1))
    assert choice.approach == "only"
    assert choice.propensity == 1.0
    assert choice.alternatives == ()


def test_the_bandit_finds_a_hidden_best_approach() -> None:
    """A made-up learner for whom one approach works much better."""
    truth = {"worked-example-first": 0.4, "socratic-contrast": 0.8, "faded-steps": 0.5}
    rng = random.Random(5)
    own: list[Outcome] = []
    prior = prior_from_similar(APPROACHES, [], default=DEFAULT)
    picks: list[str] = []
    for _ in range(200):
        choice = choose(posterior(prior, own), rng)
        value = 1.0 if rng.random() < truth[choice.approach] else 0.0
        own.append(Outcome(choice.approach, value, 1.0))
        picks.append(choice.approach)
    assert Counter(picks[-50:])["socratic-contrast"] >= 35


# ------------------------------------------------------------ one draw


def test_one_draw_takes_the_approach_whose_sample_is_highest() -> None:
    from engine.bandit import sample

    arms = {"proven": Arm(400.0, 2.0), "poor": Arm(2.0, 400.0)}
    rng = random.Random(7)
    assert {sample(arms, rng) for _ in range(200)} == {"proven"}


def test_one_draw_tries_each_approach_about_as_often_as_it_may_be_best() -> None:
    from engine.bandit import sample

    arms = {"a": Arm(1.0, 1.0), "b": Arm(1.0, 1.0), "c": Arm(1.0, 1.0)}
    rng = random.Random(7)
    picks = [sample(arms, rng) for _ in range(3000)]
    for name in arms:
        assert 0.28 < picks.count(name) / 3000 < 0.39
