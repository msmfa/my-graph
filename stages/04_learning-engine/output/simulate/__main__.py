"""Run the simulation the report is written from.

    uv run python -m simulate            # the report's numbers, as JSON
    uv run python -m simulate --quick    # a smaller world, to try it out

Run from ``stages/04_learning-engine/output`` (or with it on PYTHONPATH).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, replace
from typing import Any

from engine.config import EngineSettings
from simulate.choosing import POLICIES, Result, run
from simulate.forgetting import forgetting_study
from simulate.world import Scenario, World

SCENARIOS: tuple[Scenario, ...] = (
    "varied",
    "one-best",
    "default-best",
    "no-difference",
)
MEASURES = ("delayed_recall", "transfer", "hint_use", "reward", "best_share")
STRENGTHS = (0.0, 4.0, 10.0, 30.0)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _spread(values: list[float]) -> float:
    """The standard error of the mean over the seeds."""
    if len(values) < 2:
        return 0.0
    mean = _mean(values)
    return math.sqrt(
        sum((v - mean) ** 2 for v in values) / (len(values) - 1) / len(values)
    )


def _summary(values: list[float]) -> dict[str, float]:
    return {
        "mean": round(_mean(values), 4),
        "standard_error": round(_spread(values), 4),
    }


def _against(results: list[Result], baseline: list[Result]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for measure in MEASURES:
        values = [float(getattr(r, measure)) for r in results]
        gains = [
            float(getattr(r, measure)) - float(getattr(b, measure))
            for r, b in zip(results, baseline, strict=True)
        ]
        found[measure] = {
            **_summary(values),
            "gain_over_fixed_default": _summary(gains),
            "seeds_ahead": sum(1 for gain in gains if gain > 0),
        }
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--seeds", type=int, default=10)
    arguments = parser.parse_args()

    world = World(learners_per_band=20, weeks=12) if arguments.quick else World()
    seeds = list(range(1, (3 if arguments.quick else arguments.seeds) + 1))
    report: dict[str, Any] = {
        "world": asdict(world),
        "seeds": seeds,
        "learners": world.learners_per_band * len(world.bands),
        "scenarios": {},
    }

    for scenario in SCENARIOS:
        there = replace(world, scenario=scenario)
        baseline = [run(there, "fixed-default", seed) for seed in seeds]
        by_policy: dict[str, Any] = {}
        for policy in POLICIES:
            results = (
                baseline
                if policy == "fixed-default"
                else [run(there, policy, seed) for seed in seeds]
            )
            by_policy[policy] = _against(results, baseline)
            by_policy[policy]["tests_per_run"] = results[0].tests
            by_policy[policy]["best_share_first_lessons"] = _summary(
                [r.best_share_first_lessons for r in results]
            )
            by_policy[policy]["best_share_by_week"] = [
                round(_mean([r.best_share_by_week[week] for r in results]), 3)
                for week in range(there.weeks)
            ]
        by_strength: dict[str, Any] = {}
        for strength in STRENGTHS:
            settings = replace(EngineSettings(), prior_strength=strength)
            results = [run(there, "bandit", seed, settings) for seed in seeds]
            by_strength[str(strength)] = _against(results, baseline)
        report["scenarios"][scenario] = {
            "policies": by_policy,
            "prior_strength": by_strength,
        }
        print(f"done: {scenario}", file=sys.stderr)

    study_world = replace(
        world, learners_per_band=max(10, world.learners_per_band // 3)
    )
    study = forgetting_study(study_world, seed=1)
    report["forgetting"] = {
        "learners": study.learners,
        "weeks": study_world.weeks,
        "error_if_never_fitted": round(study.error_if_never_fitted, 4),
        "error_by_week": [round(error, 4) for error in study.error_by_week],
        "rank_agreement": round(study.rank_agreement, 4),
        "reviews_fitted": study.reviews_fitted,
        "reviews_unfitted": study.reviews_unfitted,
        "recall_at_review_fitted": round(study.recall_at_review_fitted, 4),
        "recall_at_review_unfitted": round(study.recall_at_review_unfitted, 4),
        "target_miss_fitted": round(study.target_miss_fitted, 4),
        "target_miss_unfitted": round(study.target_miss_unfitted, 4),
    }
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
