"""The approach chooser: a bandit over a small set of named teaching approaches.

For each approach the chooser keeps a belief about how well it works for
this learner, as a Beta distribution: ``alpha`` counts good results and
``beta`` poor ones, in fractions. To choose, it draws one sample from each
belief and takes the highest (Thompson sampling). An approach is therefore
tried about as often as it is likely to be the best: mostly the proven one,
sometimes another, less and less as evidence builds up.

The reward is durable learning, known only weeks later. Until it arrives,
a short-term stand-in is used at a lower weight; when the real result
arrives it replaces the stand-in.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

LEAST_PROPENSITY = 0.001
_PROPENSITY_DRAWS = 2000


@dataclass(frozen=True)
class RewardWeights:
    """Set by hand at first, to be tuned in the validation study."""

    recall: float = 0.6
    transfer: float = 0.4
    hint_use: float = 0.2
    stand_in: float = 0.3
    """What a short-term result counts for, next to a real one at 1."""


@dataclass(frozen=True)
class Arm:
    """Belief about one approach: good results and poor ones so far, plus one each."""

    alpha: float
    beta: float

    @property
    def mean(self) -> float:
        return self.alpha / (self.alpha + self.beta)

    @property
    def evidence(self) -> float:
        """How many results the belief rests on, beyond the starting one each."""
        return self.alpha + self.beta - 2.0


@dataclass(frozen=True)
class Outcome:
    """How one use of an approach turned out, from 0 to 1, and what it counts for."""

    approach: str
    value: float
    weight: float


@dataclass(frozen=True)
class AttemptSummary:
    """What the stand-in reads from one answer."""

    success: bool
    hints: int
    explanation_score: float | None


@dataclass(frozen=True)
class Choice:
    approach: str
    propensity: float
    """The chance the chooser had of picking this approach."""
    alternatives: tuple[str, ...]
    exploring: bool
    """True when the pick is not the approach with the best record so far."""


def reward(
    delayed_recall: float,
    transfer_success: float,
    hint_use: float,
    weights: RewardWeights,
) -> float:
    """reward = w1 * delayed recall + w2 * transfer success - w3 * hint use."""
    return (
        weights.recall * delayed_recall
        + weights.transfer * transfer_success
        - weights.hint_use * hint_use
    )


def normalise_reward(value: float, weights: RewardWeights) -> float:
    """A reward on a scale from 0 (the worst possible) to 1 (the best)."""
    worst = -weights.hint_use
    best = weights.recall + weights.transfer
    return min(1.0, max(0.0, (value - worst) / (best - worst)))


def proxy_value(attempts: Sequence[AttemptSummary]) -> float:
    """The short-term stand-in for a reward, from 0 to 1.

    Half is whether the answers were right, three tenths how well the
    learner explained them (or, ungraded, whether they were right), and two
    tenths how few hints were needed, counting up to three per answer.
    """
    total = 0.0
    for attempt in attempts:
        right = 1.0 if attempt.success else 0.0
        explained = (
            right if attempt.explanation_score is None else attempt.explanation_score
        )
        unaided = 1.0 - min(attempt.hints, 3) / 3
        total += 0.5 * right + 0.3 * explained + 0.2 * unaided
    return total / len(attempts)


def outcome_of(
    approach: str,
    recorded_reward: float | None,
    attempts: Sequence[AttemptSummary],
    weights: RewardWeights,
) -> Outcome | None:
    """What one decision counts for: the real result if it is in, else the stand-in."""
    if recorded_reward is not None:
        return Outcome(approach, normalise_reward(recorded_reward, weights), 1.0)
    if attempts:
        return Outcome(approach, proxy_value(attempts), weights.stand_in)
    return None


def prior_from_similar(
    approaches: Sequence[str],
    similar: Iterable[Outcome],
    *,
    default: str,
    strength: float = 4.0,
) -> dict[str, Arm]:
    """Starting beliefs for a learner, from the results of learners like them.

    However many results similar learners have for an approach, together
    they count for at most ``strength`` results, so the learner's own
    evidence soon outweighs them. With no such results at all, the default
    approach gets a head start of one good result.
    """
    good = {name: 0.0 for name in approaches}
    poor = {name: 0.0 for name in approaches}
    for outcome in similar:
        if outcome.approach in good:
            good[outcome.approach] += outcome.weight * outcome.value
            poor[outcome.approach] += outcome.weight * (1 - outcome.value)
    arms: dict[str, Arm] = {}
    informed = any(good[name] + poor[name] > 0 for name in approaches)
    for name in approaches:
        total = good[name] + poor[name]
        scale = min(1.0, strength / total) if total > 0 else 0.0
        head_start = 1.0 if (name == default and not informed) else 0.0
        arms[name] = Arm(
            1.0 + scale * good[name] + head_start, 1.0 + scale * poor[name]
        )
    return arms


def posterior(prior: Mapping[str, Arm], own: Iterable[Outcome]) -> dict[str, Arm]:
    """Beliefs after the learner's own results are added to the starting ones."""
    alpha = {name: arm.alpha for name, arm in prior.items()}
    beta = {name: arm.beta for name, arm in prior.items()}
    for outcome in own:
        if outcome.approach in alpha:
            alpha[outcome.approach] += outcome.weight * outcome.value
            beta[outcome.approach] += outcome.weight * (1 - outcome.value)
    return {name: Arm(alpha[name], beta[name]) for name in prior}


def _draw(names: Sequence[str], arms: Mapping[str, Arm], rng: random.Random) -> str:
    best, highest = names[0], -1.0
    for name in names:
        arm = arms[name]
        drawn = rng.betavariate(arm.alpha, arm.beta)
        if drawn > highest:
            best, highest = name, drawn
    return best


def sample(arms: Mapping[str, Arm], rng: random.Random) -> str:
    """One Thompson draw: sample every belief once and take the highest."""
    return _draw(sorted(arms), arms, rng)


def choose(arms: Mapping[str, Arm], rng: random.Random) -> Choice:
    """Pick an approach by Thompson sampling, and record the chance it had."""
    names = sorted(arms)
    if len(names) == 1:
        return Choice(names[0], 1.0, (), False)

    def best_of_a_draw() -> str:
        return _draw(names, arms, rng)

    picked = best_of_a_draw()
    wins = sum(1 for _ in range(_PROPENSITY_DRAWS) if best_of_a_draw() == picked)
    propensity = min(1.0, max(LEAST_PROPENSITY, wins / _PROPENSITY_DRAWS))
    best_record = max(names, key=lambda name: arms[name].mean)
    return Choice(
        approach=picked,
        propensity=propensity,
        alternatives=tuple(name for name in names if name != picked),
        exploring=picked != best_record,
    )
