"""Working out what a learner knows and remembers from their whole history.

Estimates and memory states are never patched in place. After every event
they are worked out again from the learner's attempts and corrections, in
the order they happened. So an amended attempt (a late self-explanation
grade, say) or a republished pack needs no special handling, and what is
stored can always be explained from the records beside it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from engine import fsrs
from engine.bkt import Observation, update
from engine.config import EngineSettings
from engine.fsrs import Memory, PastReview
from engine.model import (
    AttemptRecord,
    CorrectionRecord,
    Estimate,
    LearnerRecords,
    MemoryRecord,
    Pack,
)

APPLIED_KINDS = frozenset({"Apply", "Transfer"})


@dataclass(frozen=True)
class Traced:
    """A learner's state for one pack, worked out from their history."""

    estimates: dict[str, Estimate]
    memory: dict[str, MemoryRecord]
    speed: float
    """How long this learner's memories last, next to the usual learner's (1.0)."""


def _events(
    records: LearnerRecords, pack: Pack
) -> list[AttemptRecord | CorrectionRecord]:
    events: list[AttemptRecord | CorrectionRecord] = [
        attempt for attempt in records.attempts if attempt.question in pack.questions
    ]
    events += [
        correction
        for correction in records.corrections
        if correction.concept is not None and correction.concept in pack.labels
    ]
    # At the very same instant, what the learner says about themselves comes
    # after their answers: it is the later word on the matter.
    return sorted(
        events, key=lambda e: (e.at, isinstance(e, CorrectionRecord), e.number)
    )


def replay_memory(
    attempts: list[AttemptRecord], pack: Pack, speed: float
) -> tuple[dict[str, tuple[Memory, datetime]], list[PastReview]]:
    """Each concept's memory after the attempts, and the reviews along the way."""
    memories: dict[str, tuple[Memory, datetime]] = {}
    reviews: list[PastReview] = []
    for attempt in attempts:
        rating = fsrs.rate(
            correct=attempt.success, hints=attempt.hints, confidence=attempt.confidence
        )
        for concept in pack.questions[attempt.question].concepts:
            earlier = memories.get(concept)
            if earlier is None:
                memories[concept] = (fsrs.first_review(rating), attempt.at)
                continue
            memory, last = earlier
            elapsed = max(0.0, (attempt.at - last).total_seconds() / 86400)
            reviews.append(PastReview(elapsed, memory.stability, attempt.success))
            memories[concept] = (
                fsrs.review(memory, rating, elapsed_days=elapsed, speed=speed),
                attempt.at,
            )
    return memories, reviews


def trace(records: LearnerRecords, pack: Pack, settings: EngineSettings) -> Traced:
    events = _events(records, pack)
    attempts = [event for event in events if isinstance(event, AttemptRecord)]

    # Memory: once at the usual speed to see the learner's reviews, then
    # again at the speed that best explains them.
    _, reviews = replay_memory(attempts, pack, speed=1.0)
    speed = fsrs.fit_speed(reviews)
    memories, _ = replay_memory(attempts, pack, speed=speed)

    beliefs: dict[str, float] = {}
    changed_at: dict[str, datetime] = {}
    evidence: dict[str, list[str]] = {}
    explained: dict[str, float] = {}
    applied: set[str] = set()
    retained: set[str] = set()
    last_attempt: dict[str, datetime] = {}

    for event in events:
        before = dict(beliefs)
        if isinstance(event, CorrectionRecord):
            concept = event.concept
            assert concept is not None
            current = beliefs.get(concept, settings.bkt.prior)
            if event.kind == "KnowsThis":
                beliefs[concept] = max(current, settings.knows_this_belief)
            elif event.kind == "DoesNotKnowThis":
                beliefs[concept] = min(current, settings.does_not_know_belief)
                applied.discard(concept)
                retained.discard(concept)
                explained.pop(concept, None)
            evidence.setdefault(concept, []).append(event.iri)
            changed_at[concept] = event.at
        else:
            info = pack.questions[event.question]
            for concept in info.concepts:
                beliefs = update(
                    beliefs,
                    Observation(
                        concept,
                        event.success,
                        info.difficulty,
                        hints=event.hints,
                        taught=event.decision is not None,
                    ),
                    pack.concepts,
                    settings.bkt,
                )
                evidence.setdefault(concept, []).append(event.iri)
                unaided = event.success and event.hints == 0
                kinds_on_offer = {
                    pack.questions[q].kind for q in pack.questions_on(concept)
                }
                if unaided and (
                    info.kind in APPLIED_KINDS or not kinds_on_offer & APPLIED_KINDS
                ):
                    applied.add(concept)
                previous = last_attempt.get(concept)
                if (
                    unaided
                    and previous is not None
                    and event.at - previous >= timedelta(days=settings.retain_gap_days)
                ):
                    retained.add(concept)
                if event.explanation_score is not None:
                    explained[concept] = event.explanation_score
                last_attempt[concept] = event.at
        for concept, belief in beliefs.items():
            if before.get(concept) != belief:
                changed_at[concept] = event.at

    estimates = {
        concept: Estimate(
            concept=concept,
            probability=belief,
            can_explain=explained.get(concept, 0.0) >= settings.explain_threshold,
            can_apply=concept in applied and belief >= settings.apply_threshold,
            can_retain=concept in retained,
            estimated_at=changed_at[concept],
            evidence=tuple(evidence.get(concept, ())),
        )
        for concept, belief in beliefs.items()
        if concept in pack.labels
    }
    memory = {
        concept: MemoryRecord(
            concept=concept,
            memory=found,
            last_reviewed_at=last,
            next_review_at=last
            + timedelta(
                days=fsrs.interval_days(
                    found.stability, settings.desired_retention, speed=speed
                )
            ),
        )
        for concept, (found, last) in memories.items()
    }
    return Traced(estimates=estimates, memory=memory, speed=speed)
