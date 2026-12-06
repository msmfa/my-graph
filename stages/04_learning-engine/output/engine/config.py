"""Every number and name the engine can be tuned with, in one place."""

from __future__ import annotations

from dataclasses import dataclass, field

from engine.bandit import RewardWeights
from engine.bkt import BktSettings
from engine.diagnostic import DiagnosticLimits


@dataclass(frozen=True)
class EngineSettings:
    base: str = "https://learning-platform.example/"
    """The base address of the data model. A placeholder until a domain is chosen."""
    bkt: BktSettings = field(default_factory=BktSettings)
    weights: RewardWeights = field(default_factory=RewardWeights)
    diagnostic: DiagnosticLimits = field(default_factory=DiagnosticLimits)
    desired_retention: float = 0.9
    """A review is due when predicted recall has fallen to this."""
    apply_threshold: float = 0.95
    """Belief needed, with an unaided right answer, to say the learner can apply a concept."""
    build_on_threshold: float = 0.85
    """Belief needed in every prerequisite before the engine moves on to a concept."""
    explain_threshold: float = 0.7
    """Self-explanation grade needed to say the learner can explain a concept."""
    retain_gap_days: float = 1.0
    """An unaided right answer this long after the one before shows retention."""
    knows_this_belief: float = 0.9
    does_not_know_belief: float = 0.2
    """Where "I know this" and "I don't know this" move the estimate to."""
    reviews_first_at: int = 3
    """With this many reviews due, the next step is to review."""
    default_approach: str = "worked-example-first"
    """The usual starting approach, by the last part of its address."""
    prior_strength: float = 4.0
    """How many results the experience of similar learners counts for, at most."""
    least_similar_learners: int = 5
    """Similar learners' results are used only when at least this many have some.
    This is a head count and no more: it keeps a starting point from resting on
    one or two people, but someone who can watch a starting point before and
    after one learner's result arrives can still tell which way it went."""
    clock_allowance_seconds: float = 300.0
    """An answer may be timed this far ahead of the engine's clock, and no further."""
    oldest_answer_days: float = 366.0
    """An answer timed longer ago than this is refused."""
    recent_whys: int = 5
    similar_learners_cache_seconds: float = 60.0
