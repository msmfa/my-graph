"""The simulation: made-up learners, the chooser against the fixed default.

These run a smaller world than the report does, so that they stay quick.
Each comparison is paired: the same made-up learners and the same luck, with
only the way of choosing an approach changed.
"""

from __future__ import annotations

import functools
import math
from collections.abc import Sequence
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from engine.bandit import Arm
from engine.config import EngineSettings
from engine.service import Engine
from engine.tests.conftest import SOCRATIC, WORKED
from engine.tests.test_api import new_learner, next_step
from simulate.choosing import Ledger, Result
from simulate.choosing import run as simulate
from simulate.forgetting import ForgettingStudy, forgetting_study
from simulate.world import World, make_learners

SMALL = World(learners_per_band=30, weeks=16)
SEEDS = (1, 2, 3, 4, 5)


@functools.cache
def run(world: World, policy: str, seed: int) -> Result:
    return simulate(world, policy, seed)


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def test_a_run_is_repeatable() -> None:
    assert simulate(SMALL, "bandit", seed=3) == simulate(SMALL, "bandit", seed=3)
    assert simulate(SMALL, "bandit", seed=3) != simulate(SMALL, "bandit", seed=4)


def test_made_up_learners_have_a_known_forgetting_rate_and_a_hidden_best_approach() -> (
    None
):
    learners = make_learners(SMALL, seed=1)
    assert len(learners) == 90
    for learner in learners:
        assert learner.speed > 0
        assert learner.best in SMALL.approaches
        assert learner.fit[learner.best] == max(learner.fit.values())
    # Not everyone suits the same approach, and the usual one is best for a minority.
    best = [learner.best for learner in learners]
    assert len(set(best)) == len(SMALL.approaches)
    assert best.count(SMALL.default) / len(best) < 0.3
    speeds = [math.log(learner.speed) for learner in learners]
    assert max(speeds) - min(speeds) > 1.0


def test_the_fixed_default_always_uses_the_default() -> None:
    result = run(SMALL, "fixed-default", seed=1)
    assert result.approach_share == {SMALL.default: 1.0}


def test_the_bandit_beats_the_fixed_default_on_delayed_recall_and_transfer() -> None:
    recall: list[float] = []
    transfer: list[float] = []
    for seed in SEEDS:
        default = run(SMALL, "fixed-default", seed)
        bandit = run(SMALL, "bandit", seed)
        assert bandit.delayed_recall > default.delayed_recall, seed
        assert bandit.transfer > default.transfer, seed
        recall.append(bandit.delayed_recall - default.delayed_recall)
        transfer.append(bandit.transfer - default.transfer)
    assert mean(recall) > 0.02
    assert mean(transfer) > 0.02


def test_the_bandit_finds_the_hidden_best_approach_more_often_as_weeks_pass() -> None:
    for seed in SEEDS:
        result = run(SMALL, "bandit", seed)
        early = mean(result.best_share_by_week[:4])
        late = mean(result.best_share_by_week[-4:])
        assert late > early + 0.1, seed
        # Well above picking at random (a quarter), though still short of always.
        assert late > 1 / len(SMALL.approaches) + 0.1, seed


def test_when_approaches_do_not_differ_the_bandit_is_no_worse() -> None:
    same = replace(SMALL, scenario="no-difference")
    for seed in SEEDS:
        default = run(same, "fixed-default", seed)
        bandit = run(same, "bandit", seed)
        assert bandit.delayed_recall == pytest.approx(default.delayed_recall)
        assert bandit.transfer == pytest.approx(default.transfer)


def test_when_the_default_is_best_for_everyone_the_bandit_gives_up_little() -> None:
    world = replace(SMALL, scenario="default-best")
    losses: list[float] = []
    for seed in SEEDS:
        default = run(world, "fixed-default", seed)
        bandit = run(world, "bandit", seed)
        losses.append(default.delayed_recall - bandit.delayed_recall)
    # Trying the other approaches costs something when the usual one was best all along.
    assert 0 <= mean(losses) < 0.12


def test_real_results_do_better_than_stand_ins_alone() -> None:
    """In this world the usual approach feels easier in the lesson than it lasts."""
    gains = [
        run(SMALL, "bandit", seed).delayed_recall
        - run(SMALL, "bandit-stand-ins-only", seed).delayed_recall
        for seed in SEEDS
    ]
    assert mean(gains) > 0.01


def test_similar_learners_help_at_the_start() -> None:
    """A learner's first lessons go better when earlier learners' results are used."""
    gains = [
        run(SMALL, "bandit", seed).best_share_first_lessons
        - run(SMALL, "bandit-no-similar", seed).best_share_first_lessons
        for seed in SEEDS
    ]
    assert mean(gains) > 0.03


# ----------------------------------------------- the chooser is the engine's


def test_the_simulated_chooser_believes_what_the_engine_would(
    client: TestClient, engine: Engine
) -> None:
    """The same history, held by the simulation and by the engine, gives the same beliefs."""
    settings = EngineSettings()
    ledger = Ledger((SOCRATIC, WORKED), WORKED, settings)
    wanted = {"prefers_guiding_questions": SOCRATIC, "no_interest_analogies": WORKED}
    results = [
        ("prefers_guiding_questions", 1.0, 1.0, 0.0),
        ("prefers_guiding_questions", 1.0, 0.0, 0.5),
        ("no_interest_analogies", 0.0, 0.0, 1.0),
        ("prefers_guiding_questions", 1.0, 1.0, 0.0),
        ("no_interest_analogies", 1.0, 0.0, 0.0),
        ("prefers_guiding_questions", 0.0, 1.0, 0.5),
    ]
    for number, (preference, recall, transfer, hint_use) in enumerate(results):
        learner_id = new_learner(client, age_band="Age18Plus")
        client.patch(
            f"/learners/{learner_id}/profile",
            json={"kind": "preference", "preference": preference},
        )
        step = next_step(client, learner_id)
        assert step["approach"] == wanted[preference]
        client.post(
            "/rewards",
            json={
                "kind": "delayed_outcome",
                "decision_id": step["decision_id"],
                "delayed_recall": recall,
                "transfer_success": transfer,
                "hint_use": hint_use,
            },
        )
        ledger.real_result(
            learner=number,
            band="Age18Plus",
            context="first",
            decision=0,
            approach=wanted[preference],
            attempts=(),
            recall=recall,
            transfer=transfer,
            hint_use=hint_use,
        )

    newcomer = new_learner(client, age_band="Age18Plus")
    from_engine = engine.approach_beliefs(newcomer)
    from_simulation = ledger.arms(learner=99, band="Age18Plus", context="first")
    assert from_engine.keys() == from_simulation.keys()
    for name, arm in from_engine.items():
        assert isinstance(arm, Arm)
        assert from_simulation[name].alpha == pytest.approx(arm.alpha)
        assert from_simulation[name].beta == pytest.approx(arm.beta)


def test_the_engine_itself_learns_from_delayed_results(client: TestClient) -> None:
    """Through the API alone: one approach always lasts, the usual one never does."""
    learner_id = new_learner(client, age_band="Age18Plus")
    chosen: list[str] = []
    for _ in range(30):
        step = next_step(client, learner_id)
        good = 1.0 if step["approach"] == SOCRATIC else 0.0
        client.post(
            "/rewards",
            json={
                "kind": "delayed_outcome",
                "decision_id": step["decision_id"],
                "delayed_recall": good,
                "transfer_success": good,
                "hint_use": 1.0 - good,
            },
        )
        chosen.append(step["approach"])
    assert chosen[-10:].count(SOCRATIC) >= 9
    assert WORKED in chosen  # it began with the usual approach's head start


# ---------------------------------------------------------- forgetting rates


@functools.cache
def the_forgetting_study() -> ForgettingStudy:
    return forgetting_study(World(learners_per_band=10, weeks=16), seed=1)


def test_the_fitted_speed_moves_towards_each_learners_forgetting_rate() -> None:
    study = the_forgetting_study()
    # Before any reviews every learner is taken to be the usual learner (speed 1).
    assert study.error_by_week[0] == pytest.approx(study.error_if_never_fitted)
    # The fit is slow: the forgetting curve is flat, so one review says little.
    assert study.error_by_week[-1] < 0.85 * study.error_if_never_fitted
    assert study.error_by_week[-1] < study.error_by_week[3]
    # Those who forget fast are found to be fast, and the slow slow.
    assert study.rank_agreement > 0.5


def test_reviews_scheduled_from_the_fit_land_nearer_the_target() -> None:
    study = the_forgetting_study()
    assert study.reviews_fitted > 200 and study.reviews_unfitted > 200
    assert study.target_miss_fitted < study.target_miss_unfitted
