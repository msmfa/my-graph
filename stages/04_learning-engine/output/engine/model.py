"""Reading and writing the data model: packs, approaches and learner records.

This is the only module that knows the vocabulary of stage 02. Everything
it hands the rest of the engine is a plain value, and everything it writes
follows named-graphs.md: plain decimals, times with a zone, records
numbered by counting, and every record stamped with the pack version it
was written against.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import PROV, RDF, SKOS, XSD
from rdflib.term import Node

from engine.bkt import ConceptGraph
from engine.fsrs import Memory

XAPI = Namespace("https://w3id.org/xapi/ontology#")
LEARNER_ID = re.compile(r"l_[a-z0-9]{8,32}")
NAME = r"[a-z0-9]+(?:-[a-z0-9]+)*"


class Vocabulary:
    """Addresses of the data model, built on one base address."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.lp = Namespace(base + "ontology#")
        self.approaches_graph = base + "graph/approaches"
        self.catalog_graph = base + "graph/catalog"
        self.learner_graphs = base + "graph/learner/"
        self._content = re.compile(
            rf"{re.escape(base)}pack/({NAME})/(concept|question|misconception)/{NAME}"
        )

    def learner(self, learner_id: str) -> URIRef:
        return URIRef(f"{self.base}learner/{learner_id}")

    def learner_graph(self, learner_id: str) -> str:
        return self.learner_graphs + learner_id

    def pack(self, slug: str) -> URIRef:
        return URIRef(f"{self.base}pack/{slug}")

    def slug_of(self, content: str, kind: str) -> str | None:
        """The pack a concept's, question's or misconception's address belongs to."""
        match = self._content.fullmatch(content)
        return match.group(1) if match and match.group(2) == kind else None

    def local(self, term: Node | None) -> str:
        """The name of one of our own terms, without the namespace."""
        return str(term).removeprefix(str(self.lp))


# --------------------------------------------------------------------------
# Plain values
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class QuestionInfo:
    concepts: tuple[str, ...]
    difficulty: int
    kind: str
    """Recall, Apply, Transfer or Explain."""
    wrong_answers: dict[str, str]
    """The text of each known wrong answer, and the misconception it reveals."""


@dataclass(frozen=True)
class ApproachInfo:
    label: str
    uses_interest_analogies: bool
    dialogue_style: str
    session_length: str


@dataclass(frozen=True)
class Pack:
    """One published version of a subject pack, as the engine needs it."""

    slug: str
    version: str
    graph: str
    labels: dict[str, str]
    topics: dict[str, str]
    concepts: ConceptGraph
    questions: dict[str, QuestionInfo]
    misconceptions: dict[str, str]
    """Each misconception and the concept it belongs to."""

    def questions_on(self, concept: str) -> list[str]:
        return sorted(
            q for q, info in self.questions.items() if concept in info.concepts
        )


@dataclass(frozen=True)
class AttemptRecord:
    iri: str
    number: int
    question: str
    decision: str | None
    at: datetime
    success: bool
    hints: int
    confidence: float | None
    explanation_score: float | None


@dataclass(frozen=True)
class DecisionRecord:
    iri: str
    number: int
    concept: str
    approach: str
    alternatives: tuple[str, ...]
    propensity: float | None
    why: str
    reward: float | None
    at: datetime


@dataclass(frozen=True)
class CorrectionRecord:
    iri: str
    number: int
    kind: str
    """KnowsThis, DoesNotKnowThis or PreferenceChange."""
    concept: str | None
    statement: str
    at: datetime


@dataclass(frozen=True)
class AccommodationRecord:
    kind: str
    set_by: str
    set_at: datetime


@dataclass(frozen=True)
class Estimate:
    concept: str
    probability: float
    can_explain: bool
    can_apply: bool
    can_retain: bool
    estimated_at: datetime
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class MemoryRecord:
    concept: str
    memory: Memory
    last_reviewed_at: datetime | None
    next_review_at: datetime


@dataclass(frozen=True)
class LearnerRecords:
    """Everything in one learner's graph, as plain values."""

    learner_id: str
    age_band: str
    interests: tuple[str, ...]
    accommodations: tuple[AccommodationRecord, ...]
    attempts: tuple[AttemptRecord, ...]
    decisions: tuple[DecisionRecord, ...]
    corrections: tuple[CorrectionRecord, ...]
    estimates: dict[str, Estimate]
    memory: dict[str, MemoryRecord]


# --------------------------------------------------------------------------
# Values in and out of RDF
# --------------------------------------------------------------------------


def as_utc(when: datetime) -> datetime:
    if when.tzinfo is None:
        raise ValueError("a time must carry its time zone")
    return when.astimezone(UTC)


def decimal(value: float, places: int = 4) -> Literal:
    """A plain decimal, never a float: the shapes refuse doubles."""
    return Literal(Decimal(f"{value:.{places}f}"))


def time(when: datetime) -> Literal:
    return Literal(as_utc(when).isoformat(), datatype=XSD.dateTime)


def _text(graph: Graph, subject: Node, predicate: URIRef) -> str | None:
    value = graph.value(subject, predicate)
    return None if value is None else str(value)


def _number(graph: Graph, subject: Node, predicate: URIRef) -> float | None:
    value = graph.value(subject, predicate)
    return None if value is None else float(str(value))


def _when(graph: Graph, subject: Node, predicate: URIRef) -> datetime | None:
    value = graph.value(subject, predicate)
    if not isinstance(value, Literal):
        return None
    parsed = value.toPython()
    return as_utc(parsed) if isinstance(parsed, datetime) else None


def _required_when(graph: Graph, subject: Node, predicate: URIRef) -> datetime:
    found = _when(graph, subject, predicate)
    if found is None:
        raise ValueError(f"{subject} has no usable {predicate}")
    return found


def _flag(graph: Graph, subject: Node, predicate: URIRef) -> bool:
    return str(graph.value(subject, predicate)).lower() == "true"


def _numbered(iri: Node) -> int:
    return int(str(iri).rsplit("/", 1)[-1])


# --------------------------------------------------------------------------
# Packs and approaches
# --------------------------------------------------------------------------


def read_pack(vocabulary: Vocabulary, graph_name: str, graph: Graph) -> Pack | None:
    lp = vocabulary.lp
    node = graph.value(predicate=RDF.type, object=lp.SubjectPack)
    if node is None:
        return None
    requires: dict[str, frozenset[str]] = {}
    labels: dict[str, str] = {}
    topics: dict[str, str] = {}
    for concept in graph.subjects(RDF.type, lp.Concept):
        requires[str(concept)] = frozenset(
            str(o) for o in graph.objects(concept, lp.requires)
        )
        labels[str(concept)] = _text(graph, concept, SKOS.prefLabel) or str(concept)
        topic = graph.value(concept, SKOS.broader)
        topics[str(concept)] = "" if topic is None else str(topic)
    questions: dict[str, QuestionInfo] = {}
    for question in graph.subjects(RDF.type, lp.Question):
        wrong: dict[str, str] = {}
        for answer in graph.objects(question, lp.hasWrongAnswer):
            revealed = graph.value(answer, lp.reveals)
            text = _text(graph, answer, lp.answerText)
            if revealed is not None and text is not None:
                wrong[text] = str(revealed)
        questions[str(question)] = QuestionInfo(
            concepts=tuple(
                sorted(str(o) for o in graph.objects(question, lp.assesses))
            ),
            difficulty=int(_number(graph, question, lp.difficulty) or 3),
            kind=vocabulary.local(graph.value(question, lp.questionType)),
            wrong_answers=wrong,
        )
    misconceptions = {
        str(misconception): str(graph.value(misconception, lp.misconceptionOf))
        for misconception in graph.subjects(RDF.type, lp.Misconception)
    }
    return Pack(
        slug=str(graph.value(node, lp.slug)),
        version=str(graph.value(node, lp.version)),
        graph=graph_name,
        labels=labels,
        topics=topics,
        concepts=ConceptGraph(requires),
        questions=questions,
        misconceptions=misconceptions,
    )


def read_approaches(vocabulary: Vocabulary, graph: Graph) -> dict[str, ApproachInfo]:
    lp = vocabulary.lp
    found: dict[str, ApproachInfo] = {}
    for approach in graph.subjects(RDF.type, lp.TeachingApproach):
        found[str(approach)] = ApproachInfo(
            label=_text(graph, approach, SKOS.prefLabel) or str(approach),
            uses_interest_analogies=_flag(graph, approach, lp.usesInterestAnalogies),
            dialogue_style=vocabulary.local(graph.value(approach, lp.dialogueStyle)),
            session_length=vocabulary.local(graph.value(approach, lp.sessionLength)),
        )
    return found


def live_graph(vocabulary: Vocabulary, catalog: Graph, slug: str) -> str | None:
    found = catalog.value(vocabulary.pack(slug), vocabulary.lp.liveGraph)
    return None if found is None else str(found)


# --------------------------------------------------------------------------
# A learner's records
# --------------------------------------------------------------------------


def read_learner(
    vocabulary: Vocabulary, learner_id: str, graph: Graph
) -> LearnerRecords | None:
    lp = vocabulary.lp
    learner = vocabulary.learner(learner_id)
    if (learner, RDF.type, lp.Learner) not in graph:
        return None
    accommodations = tuple(
        AccommodationRecord(
            kind=vocabulary.local(graph.value(node, lp.accommodationType)),
            set_by=vocabulary.local(graph.value(node, lp.setBy)),
            set_at=_required_when(graph, node, lp.setAt),
        )
        for node in sorted(graph.subjects(RDF.type, lp.Accommodation), key=_numbered)
    )
    attempts = tuple(
        AttemptRecord(
            iri=str(node),
            number=_numbered(node),
            question=str(graph.value(node, lp.about)),
            decision=_text(graph, node, lp.during),
            at=_required_when(graph, node, XAPI.timeStamp),
            success=_flag(graph, node, XAPI.success),
            hints=int(_number(graph, node, lp.hintsUsed) or 0),
            confidence=_number(graph, node, lp.confidence),
            explanation_score=_number(graph, node, lp.explanationScore),
        )
        for node in sorted(graph.subjects(RDF.type, lp.Attempt), key=_numbered)
    )
    decisions = tuple(
        DecisionRecord(
            iri=str(node),
            number=_numbered(node),
            concept=str(graph.value(node, lp.forConcept)),
            approach=str(graph.value(node, lp.chosenApproach)),
            alternatives=tuple(
                sorted(str(o) for o in graph.objects(node, lp.alternative))
            ),
            propensity=_number(graph, node, lp.propensity),
            why=_text(graph, node, lp.why) or "",
            reward=_number(graph, node, lp.reward),
            at=_required_when(graph, node, PROV.endedAtTime),
        )
        for node in sorted(graph.subjects(RDF.type, lp.Decision), key=_numbered)
    )
    corrections = tuple(
        CorrectionRecord(
            iri=str(node),
            number=_numbered(node),
            kind=vocabulary.local(graph.value(node, lp.correctionKind)),
            concept=_text(graph, node, lp.forConcept),
            statement=_text(graph, node, lp.statement) or "",
            at=_required_when(graph, node, lp.correctedAt),
        )
        for node in sorted(
            graph.subjects(RDF.type, lp.ProfileCorrection), key=_numbered
        )
    )
    estimates: dict[str, Estimate] = {}
    for node in graph.subjects(RDF.type, lp.MasteryEstimate):
        concept = str(graph.value(node, lp.forConcept))
        estimates[concept] = Estimate(
            concept=concept,
            probability=_number(graph, node, lp.probability) or 0.0,
            can_explain=_flag(graph, node, lp.canExplain),
            can_apply=_flag(graph, node, lp.canApply),
            can_retain=_flag(graph, node, lp.canRetain),
            estimated_at=_required_when(graph, node, lp.estimatedAt),
            evidence=tuple(sorted(str(o) for o in graph.objects(node, lp.evidence))),
        )
    memory: dict[str, MemoryRecord] = {}
    for node in graph.subjects(RDF.type, lp.MemoryState):
        concept = str(graph.value(node, lp.forConcept))
        memory[concept] = MemoryRecord(
            concept=concept,
            memory=Memory(
                stability=_number(graph, node, lp.stability) or 0.001,
                difficulty=_number(graph, node, lp.memoryDifficulty) or 5.0,
            ),
            last_reviewed_at=_when(graph, node, lp.lastReviewedAt),
            next_review_at=_required_when(graph, node, lp.nextReviewAt),
        )
    return LearnerRecords(
        learner_id=learner_id,
        age_band=vocabulary.local(graph.value(learner, lp.ageBand)),
        interests=tuple(
            sorted(str(o) for o in graph.objects(learner, lp.statedInterest))
        ),
        accommodations=accommodations,
        attempts=attempts,
        decisions=decisions,
        corrections=corrections,
        estimates=estimates,
        memory=memory,
    )


def next_number(graph: Graph, kind: URIRef) -> int:
    """Records are numbered by counting: one more than the highest so far."""
    return (
        max((_numbered(node) for node in graph.subjects(RDF.type, kind)), default=0) + 1
    )


def new_learner_graph(
    vocabulary: Vocabulary,
    learner_id: str,
    age_band: str,
    interests: Iterable[str],
    accommodations: Iterable[tuple[str, str]],
    now: datetime,
) -> Graph:
    lp = vocabulary.lp
    graph = Graph()
    learner = vocabulary.learner(learner_id)
    graph.add((learner, RDF.type, lp.Learner))
    graph.add((learner, lp.pseudonymousId, Literal(learner_id)))
    graph.add((learner, lp.ageBand, lp[age_band]))
    for interest in interests:
        graph.add((learner, lp.statedInterest, Literal(interest)))
    for number, (kind, set_by) in enumerate(accommodations, start=1):
        node = URIRef(f"{learner}/accommodation/{number}")
        graph.add((learner, lp.accommodation, node))
        graph.add((node, RDF.type, lp.Accommodation))
        graph.add((node, lp.accommodationType, lp[kind]))
        graph.add((node, lp.setBy, lp[set_by]))
        graph.add((node, lp.setAt, time(now)))
    return graph


def add_attempt(
    vocabulary: Vocabulary,
    graph: Graph,
    learner_id: str,
    *,
    pack_graph: str,
    question: str,
    decision: str | None,
    at: datetime,
    response: str,
    success: bool,
    duration_seconds: float,
    hints: int,
    confidence: float | None,
    explanation_score: float | None,
    error_type: str | None,
    misconception: str | None,
) -> URIRef:
    lp = vocabulary.lp
    learner = vocabulary.learner(learner_id)
    node = URIRef(f"{learner}/attempt/{next_number(graph, lp.Attempt)}")
    graph.add((node, RDF.type, lp.Attempt))
    graph.add((node, lp.packGraph, URIRef(pack_graph)))
    graph.add((node, lp.by, learner))
    graph.add((node, lp.about, URIRef(question)))
    if decision is not None:
        graph.add((node, lp.during, URIRef(decision)))
    graph.add((node, XAPI.timeStamp, time(at)))
    graph.add((node, XAPI.response, Literal(response)))
    graph.add((node, XAPI.success, Literal(success)))
    graph.add(
        (
            node,
            XAPI.duration,
            Literal(f"PT{duration_seconds:.3f}S", datatype=XSD.duration),
        )
    )
    graph.add((node, lp.hintsUsed, Literal(hints)))
    if confidence is not None:
        graph.add((node, lp.confidence, decimal(confidence)))
    if explanation_score is not None:
        graph.add((node, lp.explanationScore, decimal(explanation_score)))
    if error_type is not None:
        graph.add((node, lp.errorType, lp[error_type]))
    if misconception is not None:
        graph.add((node, lp.showedMisconception, URIRef(misconception)))
    return node


def add_decision(
    vocabulary: Vocabulary,
    graph: Graph,
    learner_id: str,
    *,
    pack_graph: str,
    concept: str,
    approach: str,
    alternatives: Iterable[str],
    propensity: float,
    why: str,
    at: datetime,
) -> URIRef:
    lp = vocabulary.lp
    learner = vocabulary.learner(learner_id)
    node = URIRef(f"{learner}/decision/{next_number(graph, lp.Decision)}")
    graph.add((node, RDF.type, lp.Decision))
    graph.add((node, lp.packGraph, URIRef(pack_graph)))
    graph.add((node, lp.forLearner, learner))
    graph.add((node, lp.forConcept, URIRef(concept)))
    graph.add((node, lp.chosenApproach, URIRef(approach)))
    for alternative in alternatives:
        graph.add((node, lp.alternative, URIRef(alternative)))
    graph.add((node, lp.propensity, decimal(propensity, places=3)))
    graph.add((node, lp.why, Literal(why)))
    graph.add((node, PROV.endedAtTime, time(at)))
    return node


def add_correction(
    vocabulary: Vocabulary,
    graph: Graph,
    learner_id: str,
    *,
    kind: str,
    concept: str | None,
    pack_graph: str | None,
    statement: str,
    at: datetime,
) -> URIRef:
    lp = vocabulary.lp
    learner = vocabulary.learner(learner_id)
    node = URIRef(f"{learner}/correction/{next_number(graph, lp.ProfileCorrection)}")
    graph.add((node, RDF.type, lp.ProfileCorrection))
    graph.add((node, lp.forLearner, learner))
    graph.add((node, lp.correctionKind, lp[kind]))
    if concept is not None and pack_graph is not None:
        graph.add((node, lp.forConcept, URIRef(concept)))
        graph.add((node, lp.packGraph, URIRef(pack_graph)))
    graph.add((node, lp.statement, Literal(statement)))
    graph.add((node, lp.correctedAt, time(at)))
    return node


def replace_state(
    vocabulary: Vocabulary,
    graph: Graph,
    learner_id: str,
    pack: Pack,
    estimates: Iterable[Estimate],
    memory: Iterable[MemoryRecord],
) -> None:
    """Rewrite the learner's estimates and memory states for one pack.

    Both are worked out again from the learner's whole history each time,
    and stamped with the pack version they were worked out against.
    """
    lp = vocabulary.lp
    learner = vocabulary.learner(learner_id)
    in_pack = f"{vocabulary.pack(pack.slug)}/concept/"
    for kind in (lp.MasteryEstimate, lp.MemoryState):
        for node in list(graph.subjects(RDF.type, kind)):
            if str(graph.value(node, lp.forConcept)).startswith(in_pack):
                graph.remove((node, None, None))
    for estimate in estimates:
        name = estimate.concept.removeprefix(in_pack)
        node = URIRef(f"{learner}/mastery/{pack.slug}/{name}")
        graph.add((node, RDF.type, lp.MasteryEstimate))
        graph.add((node, lp.packGraph, URIRef(pack.graph)))
        graph.add((node, lp.forLearner, learner))
        graph.add((node, lp.forConcept, URIRef(estimate.concept)))
        graph.add((node, lp.probability, decimal(estimate.probability)))
        graph.add((node, lp.canExplain, Literal(estimate.can_explain)))
        graph.add((node, lp.canApply, Literal(estimate.can_apply)))
        graph.add((node, lp.canRetain, Literal(estimate.can_retain)))
        graph.add((node, lp.estimatedAt, time(estimate.estimated_at)))
        for evidence in estimate.evidence:
            graph.add((node, lp.evidence, URIRef(evidence)))
    for record in memory:
        name = record.concept.removeprefix(in_pack)
        node = URIRef(f"{learner}/memory/{pack.slug}/{name}")
        graph.add((node, RDF.type, lp.MemoryState))
        graph.add((node, lp.packGraph, URIRef(pack.graph)))
        graph.add((node, lp.forLearner, learner))
        graph.add((node, lp.forConcept, URIRef(record.concept)))
        graph.add((node, lp.stability, decimal(max(record.memory.stability, 0.0001))))
        graph.add((node, lp.memoryDifficulty, decimal(record.memory.difficulty)))
        if record.last_reviewed_at is not None:
            graph.add((node, lp.lastReviewedAt, time(record.last_reviewed_at)))
        graph.add((node, lp.nextReviewAt, time(record.next_review_at)))
