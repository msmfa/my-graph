"""Graph-aware Bayesian Knowledge Tracing.

For each concept the engine keeps one number: how likely it is that the
learner knows it. An answer moves that number by Bayes' rule, and a share
of the same evidence flows along prerequisite links:

* a wrong answer lowers belief in the concept's prerequisites a little, and
  in the concepts that build on it;
* a right answer raises belief in its prerequisites a little. It says
  nothing about what builds on the concept.

Everything here is plain arithmetic on plain values, so the simulation can
use it without a graph store.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class BktSettings:
    """The numbers BKT runs on. All are first guesses, to be fitted on study data."""

    prior: float = 0.2
    """Belief in a concept before any evidence."""
    learn: float = 0.15
    """Chance that one taught attempt turns "does not know" into "knows"."""
    slip_base: float = 0.05
    slip_per_level: float = 0.04
    """Chance of a wrong answer despite knowing: 0.05 at difficulty 1, more per level."""
    guess_base: float = 0.25
    guess_per_level: float = 0.03
    """Chance of a right answer without knowing: 0.25 at difficulty 1, less per level."""
    guess_per_hint: float = 0.10
    guess_ceiling: float = 0.60
    """Each hint makes a right answer weaker evidence, up to a ceiling."""
    flow_to_prerequisites: float = 0.3
    """Share of the evidence passed to each prerequisite, per link."""
    flow_to_dependents: float = 0.3
    """Share of a wrong answer passed to each concept that builds on this one."""
    least_flow: float = 0.05
    """Evidence weaker than this is not passed on (two links, at the defaults)."""
    floor: float = 0.01
    ceiling: float = 0.99
    """Belief never reaches certainty, so new evidence can always move it."""
    challenge_low: float = 0.70
    challenge_high: float = 0.85
    """Practice is pitched so the learner gets this share right."""


@dataclass(frozen=True)
class Observation:
    """One answer: which concept, right or wrong, and how it was asked."""

    concept: str
    correct: bool
    difficulty: int = 3
    hints: int = 0
    taught: bool = False
    """True when the answer came while the concept was being taught."""


class ConceptGraph:
    """Which concepts each concept directly builds on."""

    def __init__(self, requires: Mapping[str, frozenset[str]]) -> None:
        self.requires: dict[str, frozenset[str]] = dict(requires)
        for prerequisites in list(self.requires.values()):
            for prerequisite in prerequisites:
                self.requires.setdefault(prerequisite, frozenset())
        dependents: dict[str, set[str]] = {name: set() for name in self.requires}
        for name, prerequisites in self.requires.items():
            for prerequisite in prerequisites:
                dependents[prerequisite].add(name)
        self.dependents: dict[str, frozenset[str]] = {
            name: frozenset(found) for name, found in dependents.items()
        }
        self.concepts: tuple[str, ...] = tuple(sorted(self.requires))

    def within(
        self, start: str, links: Mapping[str, frozenset[str]], flow: float, least: float
    ) -> dict[str, float]:
        """Concepts reachable from start along links, with the share each receives.

        The share falls by ``flow`` per link. A concept reached by two routes
        is counted once, by its shortest route.
        """
        shares: dict[str, float] = {}
        frontier = [start]
        share = flow
        seen = {start}
        while frontier and share >= least and share > 0:
            following: list[str] = []
            for name in frontier:
                for neighbour in sorted(links.get(name, frozenset())):
                    if neighbour not in seen:
                        seen.add(neighbour)
                        shares[neighbour] = share
                        following.append(neighbour)
            frontier = following
            share *= flow
        return shares


def slip_chance(settings: BktSettings, difficulty: int) -> float:
    return settings.slip_base + settings.slip_per_level * (difficulty - 1)


def guess_chance(settings: BktSettings, difficulty: int, *, hints: int) -> float:
    unaided = settings.guess_base - settings.guess_per_level * (difficulty - 1)
    return min(settings.guess_ceiling, unaided + settings.guess_per_hint * hints)


def posterior(belief: float, *, correct: bool, slip: float, guess: float) -> float:
    """Bayes' rule: belief that the learner knows the concept, given one answer."""
    if correct:
        knows, does_not = belief * (1 - slip), (1 - belief) * guess
    else:
        knows, does_not = belief * slip, (1 - belief) * (1 - guess)
    return knows / (knows + does_not)


def predict_correct(belief: float, *, slip: float, guess: float) -> float:
    """Chance of a right answer on a question with this slip and guess."""
    return belief * (1 - slip) + (1 - belief) * guess


def target_difficulty(belief: float, settings: BktSettings) -> int:
    """The difficulty (1 to 5) whose predicted success is nearest the challenge target."""
    middle = (settings.challenge_low + settings.challenge_high) / 2

    def distance(level: int) -> float:
        predicted = predict_correct(
            belief,
            slip=slip_chance(settings, level),
            guess=guess_chance(settings, level, hints=0),
        )
        return abs(predicted - middle)

    return min(range(1, 6), key=distance)


def update(
    beliefs: Mapping[str, float],
    observation: Observation,
    graph: ConceptGraph,
    settings: BktSettings,
) -> dict[str, float]:
    """Beliefs after one answer. The input is left as it was."""

    def clamp(value: float) -> float:
        return min(settings.ceiling, max(settings.floor, value))

    slip = slip_chance(settings, observation.difficulty)
    guess = guess_chance(settings, observation.difficulty, hints=observation.hints)
    after = dict(beliefs)

    def judged(name: str) -> float:
        """What the answer alone would make of this concept."""
        return posterior(
            beliefs.get(name, settings.prior),
            correct=observation.correct,
            slip=slip,
            guess=guess,
        )

    own = judged(observation.concept)
    if observation.taught:
        own = own + (1 - own) * settings.learn
    after[observation.concept] = clamp(own)

    shares = graph.within(
        observation.concept,
        graph.requires,
        settings.flow_to_prerequisites,
        settings.least_flow,
    )
    if not observation.correct:
        towards_dependents = graph.within(
            observation.concept,
            graph.dependents,
            settings.flow_to_dependents,
            settings.least_flow,
        )
        shares = {**towards_dependents, **shares}
    for name, share in shares.items():
        before = beliefs.get(name, settings.prior)
        after[name] = clamp(before + share * (judged(name) - before))
    return after
