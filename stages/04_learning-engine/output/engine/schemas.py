"""Every body that crosses the API, as a tagged union.

Each request and response carries a ``kind`` field, so new kinds of event or
answer can be added without breaking old clients. The TypeScript server's
types are generated from the OpenAPI description of these models.

Content (a concept, a question, an approach) is named by its address in the
graph. Learner records have short ids: ``l_7f3k9q2m.decision.3``.
"""

from __future__ import annotations

import unicodedata
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer


def _zulu(when: datetime) -> str:
    return when.astimezone(UTC).isoformat().replace("+00:00", "Z")


When = Annotated[datetime, PlainSerializer(_zulu, return_type=str)]
Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
"""A number from 0 to 1."""


def _readable(text: str) -> str:
    """Refuse text no store can hold, such as half of a two-part character."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("this is not readable text") from None
    return text


_DRAWN_BLANK = frozenset("\u115f\u1160\u2800\u3164\uffa0")
"""Letters and symbols that are drawn as nothing: Hangul fillers and the blank Braille cell."""


def _says_something(text: str) -> str:
    """Refuse text that is nothing but spaces or characters that do not show.

    Something shows if it is a letter, digit, punctuation mark or symbol,
    and is not one of the few of those that are drawn as a blank. A mark
    that only sits on another character does not show by itself.
    """
    if not any(
        unicodedata.category(ch)[0] in "LNPS" and ch not in _DRAWN_BLANK for ch in text
    ):
        raise ValueError("this is blank")
    return text


def _nought(value: float) -> float:
    """Minus nought is nought."""
    return value + 0.0


Readable = Annotated[str, AfterValidator(_readable)]
Address = Annotated[str, AfterValidator(_readable), Field(max_length=500)]
"""The address or id of something in the graph."""
Statement = Annotated[
    str,
    AfterValidator(_readable),
    AfterValidator(_says_something),
    Field(min_length=1, max_length=400),
]
"""Something in the learner's own words."""

AgeBand = Literal["Age13to15", "Age16to17", "Age18Plus"]
AccommodationType = Literal[
    "ShorterSessions",
    "FrequentBreaks",
    "ExtraTime",
    "ReducedTextDensity",
    "ReadAloud",
    "LowDistractionLayout",
]
AccommodationSetter = Literal["SetByLearner", "SetByParent", "SetByTeacher"]
Preference = Literal[
    "no_interest_analogies",
    "prefers_direct_explanations",
    "prefers_guiding_questions",
    "other",
]
Activity = Literal["learn", "practise", "explain"]
ErrorType = Literal["ConceptualError", "Slip", "Unclassified"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ learners


class NewAccommodation(Body):
    type: AccommodationType
    set_by: AccommodationSetter


class NewLearner(Body):
    kind: Literal["new_learner"]
    age_band: AgeBand
    interests: Annotated[
        list[
            Annotated[
                Readable,
                AfterValidator(_says_something),
                Field(min_length=1, max_length=60),
            ]
        ],
        Field(max_length=20),
    ] = []
    accommodations: Annotated[list[NewAccommodation], Field(max_length=12)] = []


class LearnerCreated(Body):
    kind: Literal["learner_created"] = "learner_created"
    learner_id: str


class LearnerDeleted(Body):
    kind: Literal["learner_deleted"] = "learner_deleted"
    learner_id: str


# ------------------------------------------------------------------- profile


class AccommodationView(Body):
    type: str
    set_by: str
    set_at: When


class MasteryView(Body):
    concept: str
    label: str
    probability: float
    can_explain: bool
    can_apply: bool
    can_retain: bool
    estimated_at: When


class MemoryView(Body):
    concept: str
    label: str
    stability_days: float
    difficulty: float
    last_reviewed_at: When | None
    next_review_at: When


class CorrectionView(Body):
    kind: Literal["knows_this", "does_not_know_this", "preference"]
    concept: str | None
    statement: str
    corrected_at: When


class WhyView(Body):
    decision_id: str
    why: str
    decided_at: When


class Profile(Body):
    kind: Literal["profile"] = "profile"
    learner_id: str
    age_band: str
    interests: list[str]
    accommodations: list[AccommodationView]
    mastery: list[MasteryView]
    memory: list[MemoryView]
    corrections: list[CorrectionView]
    recent_whys: list[WhyView]


class KnowsThis(Body):
    kind: Literal["knows_this"]
    pack: Address
    concept: Address
    statement: Statement = "I know this."


class DoesNotKnowThis(Body):
    kind: Literal["does_not_know_this"]
    pack: Address
    concept: Address
    statement: Statement = "I don't know this."


class PreferenceChange(Body):
    kind: Literal["preference"]
    preference: Preference
    statement: Statement | None = None
    """The learner's own words. Needed when the preference is "other"."""


Correction = Annotated[
    KnowsThis | DoesNotKnowThis | PreferenceChange, Field(discriminator="kind")
]


# ---------------------------------------------------------------- diagnostic


class DiagnosticRequest(Body):
    kind: Literal["diagnostic_request"]
    learner_id: Address
    pack: Address


class DiagnosticQuestion(Body):
    kind: Literal["diagnostic_question"] = "diagnostic_question"
    question: str
    concept: str
    asked_so_far: int
    why: str


class Placed(Body):
    concept: str
    label: str
    probability: float


class DiagnosticDone(Body):
    kind: Literal["diagnostic_done"] = "diagnostic_done"
    questions_asked: int
    placement: list[Placed]
    ready: list[str]
    """Concepts the learner can start on."""


DiagnosticAnswer = Annotated[
    DiagnosticQuestion | DiagnosticDone, Field(discriminator="kind")
]


# ----------------------------------------------------------------------- map


class MapConcept(Body):
    concept: str
    label: str
    mastery: float | None
    mastered: bool
    ready: bool
    next_review_at: When | None


class MapLink(Body):
    concept: str
    prerequisite: str


class LearnerMap(Body):
    kind: Literal["map"] = "map"
    learner_id: str
    pack: str
    version: str
    concepts: list[MapConcept]
    requires: list[MapLink]


# ----------------------------------------------------------------- next step


class NextStepRequest(Body):
    kind: Literal["next_step_request"]
    learner_id: Address
    pack: Address


class Decision(Body):
    kind: Literal["decision"] = "decision"
    decision_id: str
    session_id: str
    concept: str
    activity: Activity
    approach: str
    alternatives: list[str]
    propensity: float
    question: str | None
    target_difficulty: int
    why: str
    decided_at: When


class ReviewsFirst(Body):
    kind: Literal["reviews_first"] = "reviews_first"
    due: int
    why: str


class PackComplete(Body):
    kind: Literal["pack_complete"] = "pack_complete"
    why: str


NextStep = Annotated[
    Decision | ReviewsFirst | PackComplete, Field(discriminator="kind")
]


# -------------------------------------------------------------------- events


class AttemptEvent(Body):
    kind: Literal["attempt"]
    learner_id: Address
    question: Address
    decision_id: Address | None = None
    """The decision the answer was made under. Leave out for a diagnostic or a review."""
    response: Annotated[Readable, Field(max_length=4000)]
    success: bool
    duration_seconds: Annotated[
        float, Field(ge=0, le=86400, allow_inf_nan=False), AfterValidator(_nought)
    ]
    """How long the answer took. No answer takes longer than a day."""
    hints_used: Annotated[int, Field(ge=0, le=1000)] = 0
    confidence: Share | None = None
    explanation_score: Share | None = None
    error_type: ErrorType | None = None
    misconception: Address | None = None
    at: Annotated[
        datetime | None,
        Field(
            description=(
                "When the answer was given. It needs a time zone, and must lie "
                "between 366 days ago and 5 minutes ahead of the engine's clock. "
                "Now, if left out."
            )
        ),
    ] = None


class HintEvent(Body):
    kind: Literal["hint"]
    attempt_id: Address


class SelfExplanationGrade(Body):
    kind: Literal["self_explanation_grade"]
    attempt_id: Address
    score: Share


class ConfidenceRating(Body):
    kind: Literal["confidence_rating"]
    attempt_id: Address
    confidence: Share


Event = Annotated[
    AttemptEvent | HintEvent | SelfExplanationGrade | ConfidenceRating,
    Field(discriminator="kind"),
]


class EstimatesUpdated(Body):
    kind: Literal["estimates_updated"] = "estimates_updated"
    attempt_id: str
    estimates: list[MasteryView]
    memory: list[MemoryView]


# ------------------------------------------------------------------- reviews


class DueReview(Body):
    concept: str
    label: str
    topic: str
    question: str | None
    due_since: When
    retrievability: float
    """The chance, as predicted now, that the learner still recalls it."""


class ReviewQueue(Body):
    kind: Literal["review_queue"] = "review_queue"
    learner_id: str
    reviews: list[DueReview]


# ------------------------------------------------------- rewards, decisions


class DelayedOutcome(Body):
    kind: Literal["delayed_outcome"]
    decision_id: Address
    delayed_recall: Share
    transfer_success: Share
    hint_use: Share


class RewardRecorded(Body):
    kind: Literal["reward_recorded"] = "reward_recorded"
    decision_id: str
    reward: float


class DecisionRecordView(Body):
    kind: Literal["decision_record"] = "decision_record"
    decision_id: str
    learner_id: str
    concept: str
    approach: str
    alternatives: list[str]
    propensity: float | None
    why: str
    reward: float | None
    decided_at: When


# -------------------------------------------------------------------- errors


class Error(Body):
    kind: Literal["error"] = "error"
    code: Literal["not_found", "invalid", "store_unavailable", "internal"]
    message: str
