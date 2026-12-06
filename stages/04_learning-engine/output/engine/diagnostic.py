"""The diagnostic: place a new learner on the map in a few questions.

Each question is chosen to reduce uncertainty about the whole map the most.
Uncertainty is measured as entropy, in bits: a concept we are 50:50 about
carries one bit, a concept we are sure about carries none. Because evidence
flows along prerequisite links (see ``bkt``), one well-chosen question
settles several concepts at once.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass

from engine.bkt import (
    BktSettings,
    ConceptGraph,
    Observation,
    guess_chance,
    predict_correct,
    slip_chance,
    update,
)


@dataclass(frozen=True)
class Candidate:
    """A question the diagnostic could ask."""

    question: str
    concept: str
    difficulty: int


@dataclass(frozen=True)
class DiagnosticLimits:
    most_questions: int = 15
    """Placement never takes more questions than this."""
    least_gain: float = 0.05
    """Stop when no question is expected to remove at least this many bits."""


def entropy(belief: float) -> float:
    """Uncertainty about one yes-or-no fact, in bits."""
    if belief <= 0.0 or belief >= 1.0:
        return 0.0
    return -(belief * math.log2(belief) + (1 - belief) * math.log2(1 - belief))


def total_entropy(
    beliefs: Mapping[str, float], concepts: Iterable[str], settings: BktSettings
) -> float:
    return sum(entropy(beliefs.get(name, settings.prior)) for name in concepts)


def expected_gain(
    beliefs: Mapping[str, float],
    candidate: Candidate,
    graph: ConceptGraph,
    settings: BktSettings,
) -> float:
    """Bits of uncertainty this question is expected to remove from the map."""
    slip = slip_chance(settings, candidate.difficulty)
    guess = guess_chance(settings, candidate.difficulty, hints=0)
    right = predict_correct(
        beliefs.get(candidate.concept, settings.prior), slip=slip, guess=guess
    )
    before = total_entropy(beliefs, graph.concepts, settings)
    gain = 0.0
    for correct, chance in ((True, right), (False, 1 - right)):
        after = update(
            beliefs,
            Observation(candidate.concept, correct, candidate.difficulty),
            graph,
            settings,
        )
        gain += chance * (before - total_entropy(after, graph.concepts, settings))
    return gain


def next_question(
    beliefs: Mapping[str, float],
    candidates: Sequence[Candidate],
    asked: AbstractSet[str],
    graph: ConceptGraph,
    settings: BktSettings,
    limits: DiagnosticLimits,
) -> Candidate | None:
    """The most informative question not yet asked, or None when placement is done."""
    if len(asked) >= limits.most_questions:
        return None
    best: Candidate | None = None
    best_gain = limits.least_gain
    for candidate in sorted(candidates, key=lambda c: c.question):
        if candidate.question in asked:
            continue
        gain = expected_gain(beliefs, candidate, graph, settings)
        if gain > best_gain:
            best, best_gain = candidate, gain
    return best
