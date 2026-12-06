"""The engine: one method for each endpoint of the API.

The engine is subject-agnostic. It reads a pack as a map of concepts,
questions and misconceptions, and never looks inside a question. Every
change to a learner follows the same path: read their graph, change it in
memory, work their estimates out again, validate, write.
"""

from __future__ import annotations

import random
import re
import secrets
import string
import threading
import time as monotonic_clock
from collections import defaultdict
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from rdflib import Graph, URIRef
from rdflib.namespace import RDF

from engine import bandit, fsrs, model, schemas
from engine.bandit import Arm, Outcome
from engine.bkt import target_difficulty
from engine.config import EngineSettings
from engine.diagnostic import Candidate, next_question
from engine.model import (
    ApproachInfo,
    DecisionRecord,
    Estimate,
    LearnerRecords,
    MemoryRecord,
    Pack,
    Vocabulary,
)
from engine.store import GraphStore, StoreError
from engine.tracing import trace
from engine.validation import InvalidGraph, Validator


class NotFound(Exception):
    """There is no such learner, pack, attempt or decision."""


class Invalid(Exception):
    """The request is well formed but does not fit the data."""


RECORD_ID = re.compile(r"(l_[a-z0-9]{8,32})\.(decision|attempt)\.([0-9]+)")
_ID_ALPHABET = string.ascii_lowercase + string.digits

CORRECTION_KINDS = {
    "KnowsThis": "knows_this",
    "DoesNotKnowThis": "does_not_know_this",
    "PreferenceChange": "preference",
}
# A preference the engine can act on is stored as one of these sentences.
# The data model holds a preference as free text; until it has a field of
# its own, the sentence is how the engine recognises it again.
PREFERENCE_SENTENCES: dict[str, str] = {
    "no_interest_analogies": "No analogies based on my interests.",
    "prefers_direct_explanations": "I prefer things explained directly.",
    "prefers_guiding_questions": "I prefer to be asked guiding questions.",
}
OWN_WORDS = "In my own words:"
"""What comes before anything the learner wrote themselves."""


@dataclass(frozen=True)
class _Wish:
    """One thing on a learner's profile that rules approaches out."""

    rules_out: Callable[[ApproachInfo], bool]
    left_out: str
    """Said when it rules something out."""
    set_aside: str
    """What is said to give way when no approach fits everything."""


@dataclass
class _Rebuild:
    """What changed while everyone's results were being read afresh."""

    forgotten: set[str] = field(default_factory=lambda: set[str]())
    remembered: dict[str, dict[str, list[Outcome]]] = field(
        default_factory=lambda: dict[str, dict[str, list[Outcome]]]()
    )


def why_reviews_first(due: int) -> str:
    """What a learner is told when reviews come before anything new."""
    if due == 1:
        return (
            "1 topic is due for review, and going over it before it fades comes first."
        )
    return (
        f"{due} topics are due for review, and going over them before they fade "
        "comes first."
    )


def why_this_concept(
    label: str, reason: str, *, builds_on_something: bool, ready: bool
) -> str:
    """The first sentence of a why: which concept, and the true reason for it.

    Nothing is said of what the learner was doing just before ("carrying
    on", "returning"). Not every step the engine gives is kept: "reviews
    first" and "you have finished" leave no record, so it cannot know.
    """
    if reason == "more":
        return (
            f"Next is {label}, because you have started it and there is more to do "
            "on it."
        )
    if reason == "back":
        # Nothing is said of how secure it looks, or of its never having been
        # finished: belief in it can be high while it is unfinished, and it can
        # have been finished once and slipped since.
        return (
            f"Going back to {label}, because there is more to do on it and later "
            "topics build on it."
        )
    if not builds_on_something:
        return (
            f"Starting with {label}, because nothing else in this subject comes "
            "before it."
        )
    if ready:
        return f"Next is {label}, because you are secure on everything it builds on."
    return f"Next is {label}, because it is the earliest topic that is not yet secure."


LEVEL = 0.01
"""Results no further apart than this are called level, not better or worse."""
WENT_WELL = 0.5
"""A result from here up is said to have gone well."""


def why_this_approach(
    chosen: str,
    *,
    allowed: int,
    left_out: bool,
    went: Mapping[str, float],
    theirs: Mapping[str, float],
    context: str,
    usual: bool,
) -> str:
    """Why this approach, said only from what has really happened.

    ``went`` is how each approach open to the chooser has gone for this
    learner in this context (the first step on a topic and the later ones
    are judged apart), from 0 to 1; ``theirs`` the same for learners like
    them. ``allowed`` is how many approaches were open to the chooser,
    ``left_out`` whether any were ruled out, and ``usual`` whether the
    chosen one is the default.

    "Best" and "better" are said only of a clear lead, and "worked" or
    "gone well" only of a result that was good. Every sentence about
    results names the part of a topic they come from, since a learner
    would read it as everything tried with them. When some approaches are
    left out, a comparison speaks only of those that can still be used,
    since one left out may have gone better than any of them. Of an
    approach with no results yet, only that is said: nothing about the
    others.
    """
    if allowed == 1:
        if left_out:
            return "it is the only approach left once the rest are left out"
        return "it is the only approach there is for now"
    where = (
        "once a topic is under way" if context == "later" else "at the start of a topic"
    )
    usable = " we can still use" if left_out else ""
    if chosen in went and len(went) > 1:
        mine = went[chosen]
        rest = max(value for name, value in went.items() if name != chosen)
        if mine > rest + LEVEL:
            if mine >= WENT_WELL:
                best = f"{where} it has worked best for you so far"
                return f"{best}, out of the approaches{usable}" if left_out else best
            return (
                f"{where} no approach{usable} has gone well for you yet, and this "
                "one has gone least badly"
            )
        if mine < rest - LEVEL:
            return (
                "we are checking it once more against an approach that has gone "
                f"better for you {where}"
            )
        if max(mine, rest) >= WENT_WELL:
            return f"{where} it has gone as well for you so far as any approach{usable}"
        return (
            f"{where} no approach{usable} has gone well for you yet, and one more "
            "try of this one will help tell them apart"
        )
    if chosen in went:
        if went[chosen] >= WENT_WELL:
            return f"it has gone well for you so far {where}"
        return (
            f"it has not gone well for you so far {where}, and one more try will "
            "show whether that was chance"
        )
    if not went and chosen in theirs and theirs[chosen] >= WENT_WELL:
        return f"it has worked well {where} for learners like you"
    unknown = f"we do not yet know how well it suits you {where}"
    if usual:
        return f"{unknown}, and it is our usual starting point"
    return f"{unknown}, and trying it will help us find out"


@dataclass
class _Turn:
    """The lock for one learner, and how many requests hold it or wait for it."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    users: int = 0


class Engine:
    def __init__(
        self,
        *,
        store: GraphStore,
        validator: Validator,
        settings: EngineSettings,
        clock: Callable[[], datetime],
        rng: random.Random,
    ) -> None:
        self._store = store
        self._validator = validator
        self._settings = settings
        self._clock = clock
        self._rng = rng
        self._v = Vocabulary(settings.base)
        self._packs: dict[str, tuple[Graph, Pack]] = {}
        self._locks: dict[str, _Turn] = {}
        self._locks_guard = threading.Lock()
        self._similar_lock = threading.RLock()
        self._similar: dict[str, tuple[float, dict[str, dict[str, list[Outcome]]]]] = {}
        self._rebuilding: dict[str, _Rebuild] = {}
        self._rebuild_turns: dict[str, threading.Lock] = {}

    # ------------------------------------------------------------ reading

    def _pack_at(self, graph_name: str) -> tuple[Graph, Pack] | None:
        """A published pack version. Versions never change, so they are kept."""
        if graph_name not in self._packs:
            graph = self._store.read(graph_name)
            pack = model.read_pack(self._v, graph_name, graph)
            if pack is None:
                return None
            self._packs[graph_name] = (graph, pack)
        return self._packs[graph_name]

    def _pack(self, slug: str) -> Pack:
        catalog = self._store.read(self._v.catalog_graph)
        live = (
            model.live_graph(self._v, catalog, slug)
            if re.fullmatch(model.NAME, slug)
            else None
        )
        found = self._pack_at(live) if live is not None else None
        if found is None:
            raise NotFound(f"there is no published pack called {slug}")
        return found[1]

    def _read_for_checks(self, graph_name: str) -> Graph:
        if graph_name.startswith(self._v.base + "graph/pack/"):
            found = self._pack_at(graph_name)
            return found[0] if found is not None else Graph()
        return self._store.read(graph_name)

    def _approaches(self) -> dict[str, ApproachInfo]:
        found = model.read_approaches(
            self._v, self._store.read(self._v.approaches_graph)
        )
        if not found:
            raise Invalid("no teaching approaches have been published")
        return found

    def _load(self, learner_id: str) -> tuple[Graph, LearnerRecords]:
        if not model.LEARNER_ID.fullmatch(learner_id):
            raise NotFound("there is no such learner")
        graph = self._store.read(self._v.learner_graph(learner_id))
        records = model.read_learner(self._v, learner_id, graph)
        if records is None:
            raise NotFound("there is no such learner")
        return graph, records

    def _records(self, learner_id: str, graph: Graph) -> LearnerRecords:
        records = model.read_learner(self._v, learner_id, graph)
        assert records is not None
        return records

    @contextmanager
    def _changing(self, learner_id: str) -> Generator[None]:
        """One change at a time to any one learner (within this process).

        A lock is kept only while a request holds it or waits for it, so the
        table of locks never outgrows the requests in hand.
        """
        if not model.LEARNER_ID.fullmatch(learner_id):
            raise NotFound("there is no such learner")
        with self._locks_guard:
            turn = self._locks.setdefault(learner_id, _Turn())
            turn.users += 1
        try:
            with turn.lock:
                yield
        finally:
            with self._locks_guard:
                turn.users -= 1
                if turn.users == 0 and self._locks.get(learner_id) is turn:
                    del self._locks[learner_id]

    def locks_held(self) -> int:
        """How many learners have a change in hand right now."""
        with self._locks_guard:
            return len(self._locks)

    def _save(
        self, learner_id: str, graph: Graph, retrace: Iterable[Pack] = ()
    ) -> None:
        self._ready(learner_id, graph, retrace)
        self._write(learner_id, graph)

    def _ready(
        self, learner_id: str, graph: Graph, retrace: Iterable[Pack] = ()
    ) -> None:
        """Bring a changed graph up to date and check it. Nothing is written yet.

        An answer to the caller that needs the store is built between this and
        ``_write``, so that once the change is written nothing more can fail
        and the caller is never told a saved change was not saved.
        """
        for pack in retrace:
            traced = trace(self._records(learner_id, graph), pack, self._settings)
            model.replace_state(
                self._v,
                graph,
                learner_id,
                pack,
                traced.estimates.values(),
                traced.memory.values(),
            )
        try:
            self._validator.check(learner_id, graph, self._read_for_checks)
        except InvalidGraph as refused:
            checks = sorted({finding.split(":")[0] for finding in refused.findings})
            raise Invalid(
                "that would break the data model's rules (" + ", ".join(checks) + ")"
            ) from refused

    def _write(self, learner_id: str, graph: Graph) -> None:
        """Write a graph that ``_ready`` has passed."""
        self._store.write(self._v.learner_graph(learner_id), graph)
        try:
            self._remember(self._records(learner_id, graph))
        except StoreError:
            # The change is saved. Working out what it adds to similar learners'
            # results reads the store again; if that fails, drop what is held
            # (it is read afresh when next needed) and report the save as done,
            # or the caller would send the change a second time.
            self.forget_similar_learners()

    def _label(self, concept: str) -> str:
        slug = self._v.slug_of(concept, "concept")
        if slug is not None:
            try:
                return self._pack(slug).labels.get(concept, concept.rsplit("/", 1)[-1])
            except NotFound:
                pass
        return concept.rsplit("/", 1)[-1]

    def _parse(self, record_id: str, kind: str) -> tuple[str, int]:
        match = RECORD_ID.fullmatch(record_id)
        if match is None or match.group(2) != kind:
            raise NotFound(f"there is no such {kind}")
        return match.group(1), int(match.group(3))

    def _record_id(self, iri: str) -> str:
        learner_id, kind, number = iri.removeprefix(self._v.base + "learner/").split(
            "/"
        )
        return f"{learner_id}.{kind}.{number}"

    # ----------------------------------------------------------- views

    def _mastery_view(self, estimate: Estimate) -> schemas.MasteryView:
        return schemas.MasteryView(
            concept=estimate.concept,
            label=self._label(estimate.concept),
            probability=estimate.probability,
            can_explain=estimate.can_explain,
            can_apply=estimate.can_apply,
            can_retain=estimate.can_retain,
            estimated_at=estimate.estimated_at,
        )

    def _memory_view(self, record: MemoryRecord) -> schemas.MemoryView:
        return schemas.MemoryView(
            concept=record.concept,
            label=self._label(record.concept),
            stability_days=record.memory.stability,
            difficulty=record.memory.difficulty,
            last_reviewed_at=record.last_reviewed_at,
            next_review_at=record.next_review_at,
        )

    def _profile(self, records: LearnerRecords) -> schemas.Profile:
        decisions = sorted(
            records.decisions, key=lambda d: (d.at, d.number), reverse=True
        )
        corrections = sorted(
            records.corrections, key=lambda c: (c.at, c.number), reverse=True
        )
        return schemas.Profile(
            learner_id=records.learner_id,
            age_band=records.age_band,
            interests=list(records.interests),
            accommodations=[
                schemas.AccommodationView(type=a.kind, set_by=a.set_by, set_at=a.set_at)
                for a in records.accommodations
            ],
            mastery=[
                self._mastery_view(e) for _, e in sorted(records.estimates.items())
            ],
            memory=[self._memory_view(m) for _, m in sorted(records.memory.items())],
            corrections=[
                schemas.CorrectionView(
                    kind=CORRECTION_KINDS[c.kind],  # type: ignore[arg-type]
                    concept=c.concept,
                    statement=c.statement,
                    corrected_at=c.at,
                )
                for c in corrections
            ],
            recent_whys=[
                schemas.WhyView(
                    decision_id=self._record_id(d.iri), why=d.why, decided_at=d.at
                )
                for d in decisions[: self._settings.recent_whys]
            ],
        )

    # -------------------------------------------------------- learners

    def create_learner(self, body: schemas.NewLearner) -> schemas.LearnerCreated:
        while True:
            learner_id = "l_" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(12))
            if len(self._store.read(self._v.learner_graph(learner_id))) == 0:
                break
        graph = model.new_learner_graph(
            self._v,
            learner_id,
            body.age_band,
            sorted(set(body.interests)),
            [(a.type, a.set_by) for a in body.accommodations],
            self._clock(),
        )
        with self._changing(learner_id):
            self._save(learner_id, graph)
        return schemas.LearnerCreated(learner_id=learner_id)

    def profile(self, learner_id: str) -> schemas.Profile:
        return self._profile(self._load(learner_id)[1])

    def correct_profile(
        self, learner_id: str, body: schemas.Correction
    ) -> schemas.Profile:
        with self._changing(learner_id):
            graph, _ = self._load(learner_id)
            retrace: list[Pack] = []
            if isinstance(body, schemas.PreferenceChange):
                sentence = PREFERENCE_SENTENCES.get(body.preference)
                if sentence is None:
                    if body.statement is None:
                        raise Invalid(
                            'a preference of kind "other" needs the learner\'s words'
                        )
                    # Marked as the learner's own words, so that words which
                    # happen to open like a setting are never read as one.
                    statement = f"{OWN_WORDS} {body.statement}"
                elif body.statement is not None:
                    statement = f"{sentence} {OWN_WORDS} {body.statement}"
                else:
                    statement = sentence
                model.add_correction(
                    self._v,
                    graph,
                    learner_id,
                    kind="PreferenceChange",
                    concept=None,
                    pack_graph=None,
                    statement=statement,
                    at=self._clock(),
                )
            else:
                try:
                    pack = self._pack(body.pack)
                except NotFound as missing:
                    raise Invalid(str(missing)) from missing
                if body.concept not in pack.labels:
                    raise Invalid("that concept is not in the pack")
                model.add_correction(
                    self._v,
                    graph,
                    learner_id,
                    kind="KnowsThis"
                    if isinstance(body, schemas.KnowsThis)
                    else "DoesNotKnowThis",
                    concept=body.concept,
                    pack_graph=pack.graph,
                    statement=body.statement,
                    at=self._clock(),
                )
                retrace.append(pack)
            self._ready(learner_id, graph, retrace)
            profile = self._profile(self._records(learner_id, graph))
            self._write(learner_id, graph)
            return profile

    def delete_learner(self, learner_id: str) -> schemas.LearnerDeleted:
        with self._changing(learner_id):
            self._load(learner_id)
            try:
                self._store.drop(self._v.learner_graph(learner_id))
            except StoreError:
                # The graph may or may not have gone. Hold nothing about anyone
                # until it is read afresh, so that a learner who did go is not
                # still counted.
                # A reading under way may already have passed them by, so they
                # are marked as gone for it too. If their graph is in fact still
                # there, the next reading after this one finds them again.
                self.forget_similar_learners()
                self._forget(learner_id)
                raise
            self._forget(learner_id)
        return schemas.LearnerDeleted(learner_id=learner_id)

    # ------------------------------------------------------ where a learner is

    def _claims_to_know(self, records: LearnerRecords, concept: str) -> bool:
        about = [c for c in records.corrections if c.concept == concept]
        return (
            bool(about)
            and max(about, key=lambda c: (c.at, c.number)).kind == "KnowsThis"
        )

    def _secure(self, records: LearnerRecords, concept: str) -> bool:
        estimate = records.estimates.get(concept)
        return (
            estimate is not None
            and estimate.probability >= self._settings.build_on_threshold
        )

    def _finished(self, records: LearnerRecords, concept: str) -> bool:
        estimate = records.estimates.get(concept)
        if estimate is None:
            return False
        if self._claims_to_know(records, concept) and self._secure(records, concept):
            return True
        return estimate.can_apply and estimate.can_explain

    def _open(self, records: LearnerRecords, pack: Pack) -> list[str]:
        """Concepts not finished whose prerequisites are all secure."""
        return [
            concept
            for concept in pack.concepts.concepts
            if not self._finished(records, concept)
            and all(self._secure(records, p) for p in pack.concepts.requires[concept])
        ]

    def _belief(self, records: LearnerRecords, concept: str) -> float:
        estimate = records.estimates.get(concept)
        return self._settings.bkt.prior if estimate is None else estimate.probability

    # ----------------------------------------------------------- diagnostic

    def diagnostic_next(
        self, body: schemas.DiagnosticRequest
    ) -> schemas.DiagnosticAnswer:
        _, records = self._load(body.learner_id)
        pack = self._pack(body.pack)
        beliefs = {
            concept: estimate.probability
            for concept, estimate in records.estimates.items()
            if concept in pack.labels
        }
        candidates = [
            Candidate(question, info.concepts[0], info.difficulty)
            for question, info in pack.questions.items()
            if len(info.concepts) == 1
        ]
        asked = {
            a.question
            for a in records.attempts
            if a.decision is None and a.question in pack.questions
        }
        chosen = next_question(
            beliefs,
            candidates,
            asked,
            pack.concepts,
            self._settings.bkt,
            self._settings.diagnostic,
        )
        if chosen is None:
            return schemas.DiagnosticDone(
                questions_asked=len(asked),
                placement=[
                    schemas.Placed(
                        concept=concept,
                        label=pack.labels[concept],
                        probability=self._belief(records, concept),
                    )
                    for concept in pack.concepts.concepts
                ],
                ready=self._open(records, pack),
            )
        return schemas.DiagnosticQuestion(
            question=chosen.question,
            concept=chosen.concept,
            asked_so_far=len(asked),
            why=(
                f"Asking about {pack.labels[chosen.concept]}, because your answer "
                "tells us the most about where to start you."
            ),
        )

    # ------------------------------------------------------------------ map

    def learner_map(self, learner_id: str, pack_slug: str) -> schemas.LearnerMap:
        self._load(learner_id)
        pack = self._pack(pack_slug)
        rows = self._store.select(
            self._validator.view_queries["learner-map"],
            [pack.graph, self._v.learner_graph(learner_id)],
        )
        learner = str(self._v.learner(learner_id))
        concepts: list[schemas.MapConcept] = []
        try:
            for row in rows:
                if str(row.get("learner")) != learner:
                    continue
                mastery = row.get("mastery")
                review = row.get("nextReviewAt")
                concepts.append(
                    schemas.MapConcept(
                        concept=str(row["concept"]),
                        label=str(row["label"]),
                        mastery=None if mastery is None else float(str(mastery)),
                        mastered=str(row["mastered"]).lower() == "true",
                        ready=str(row["ready"]).lower() == "true",
                        next_review_at=None
                        if review is None
                        else datetime.fromisoformat(str(review)),
                    )
                )
        except (KeyError, ValueError) as unreadable:
            # The rows are the store's answer to a fixed query over checked
            # data: values that cannot be read are the store's failure.
            raise StoreError(
                "the graph store's answer was not a learner's map"
            ) from unreadable
        return schemas.LearnerMap(
            learner_id=learner_id,
            pack=pack.slug,
            version=pack.version,
            concepts=concepts,
            requires=[
                schemas.MapLink(concept=concept, prerequisite=prerequisite)
                for concept in pack.concepts.concepts
                for prerequisite in sorted(pack.concepts.requires[concept])
            ],
        )

    # ------------------------------------------------------------ next step

    def _due(self, records: LearnerRecords, pack: Pack) -> list[MemoryRecord]:
        now = self._clock()
        due = [
            record
            for concept, record in records.memory.items()
            if concept in pack.labels and record.next_review_at <= now
        ]
        return sorted(due, key=lambda record: (record.next_review_at, record.concept))

    def _taught_at(
        self, records: LearnerRecords, pack: Pack
    ) -> dict[str, tuple[datetime, int]]:
        """When each concept was last answered on while being taught.

        With the answer's number, so that two answers at the same instant
        still have an order. An answer in a lesson counts for the concept the
        lesson was on, which the learner's own record holds, and for every
        concept the pack says its question is on. So a lesson stays a lesson
        when its question is later dropped from the pack.
        """
        lesson_on = {decision.iri: decision.concept for decision in records.decisions}
        latest: dict[str, tuple[datetime, int]] = {}
        for attempt in records.attempts:
            if attempt.decision is None:
                continue
            info = pack.questions.get(attempt.question)
            concepts = set(info.concepts) if info is not None else set[str]()
            if attempt.decision in lesson_on:
                concepts.add(lesson_on[attempt.decision])
            when = (attempt.at, attempt.number)
            for concept in concepts:
                latest[concept] = max(when, latest.get(concept, when))
        return latest

    @staticmethod
    def _builds_on(pack: Pack, concept: str) -> set[str]:
        """Every concept that builds on this one, directly or through others."""
        found: set[str] = set()
        frontier = [concept]
        while frontier:
            for dependent in pack.concepts.dependents[frontier.pop()]:
                if dependent not in found:
                    found.add(dependent)
                    frontier.append(dependent)
        return found

    def _reason(self, records: LearnerRecords, pack: Pack, concept: str) -> str:
        """Why this concept, from the steps the learner has been given.

        Only the learner's own record is used: which concept each step was
        on, and which step each answer was given in. So the reason does not
        change when a pack is republished, and an answer counts for the
        topic its step was on, whatever topic the question is filed under.

        A going back if, since the learner last answered in a step on this
        concept (or ever, if they never have), they have been given a step
        on something that builds on it, however far on, or have answered in
        one. Being given the step is enough: to the learner that topic has
        been reached. Otherwise it is a concept they have started if they
        have answered in a step on it.

        An answer is taken to be no earlier than the step it was given in:
        its time comes from the learner's device, whose clock may run slow.
        """
        on = {decision.iri: decision.concept for decision in records.decisions}
        given = {decision.iri: decision.at for decision in records.decisions}
        answered: dict[str, datetime] = {}
        reached: dict[str, datetime] = {}
        for decision in records.decisions:
            reached[decision.concept] = max(
                decision.at, reached.get(decision.concept, decision.at)
            )
        for attempt in records.attempts:
            lesson = on.get(attempt.decision or "")
            if lesson is not None:
                when = max(attempt.at, given[attempt.decision or ""])
                answered[lesson] = max(when, answered.get(lesson, when))
                reached[lesson] = max(when, reached[lesson])
        later = [reached[d] for d in self._builds_on(pack, concept) if d in reached]
        if later and (concept not in answered or max(later) > answered[concept]):
            return "back"
        return "more" if concept in answered else "new"

    def _preferences(self, records: LearnerRecords) -> set[str]:
        """The preferences in force. Of the two about style, the later one wins."""
        held: set[str] = set()
        for correction in sorted(records.corrections, key=lambda c: (c.at, c.number)):
            if correction.kind != "PreferenceChange":
                continue
            for name, sentence in PREFERENCE_SENTENCES.items():
                if correction.statement.startswith(sentence):
                    if name.startswith("prefers_"):
                        held -= {
                            "prefers_direct_explanations",
                            "prefers_guiding_questions",
                        }
                    held.add(name)
        return held

    def _wishes(self, records: LearnerRecords) -> list[_Wish]:
        """What on the profile rules approaches out, the weightiest first.

        An accommodation outranks a preference, and "leave this out" outranks
        "I would rather". The order matters only when no approach fits
        everything: then the weightier wishes are kept first.
        """
        preferences = self._preferences(records)
        wishes: list[_Wish] = []
        if any(a.kind == "ShorterSessions" for a in records.accommodations):
            wishes.append(
                _Wish(
                    lambda info: info.session_length == "LongSession",
                    "Approaches that need long sessions are left out, because "
                    "shorter sessions are set on your profile.",
                    "the setting for shorter sessions",
                )
            )
        if "no_interest_analogies" in preferences:
            wishes.append(
                _Wish(
                    lambda info: info.uses_interest_analogies,
                    "Approaches that use analogies from your interests are left "
                    "out, as you asked.",
                    "leaving out analogies from your interests",
                )
            )
        if "prefers_direct_explanations" in preferences:
            wishes.append(
                _Wish(
                    lambda info: info.dialogue_style == "Socratic",
                    "Approaches built on guiding questions are left out, as you asked.",
                    "your preference for direct explanations",
                )
            )
        if "prefers_guiding_questions" in preferences:
            wishes.append(
                _Wish(
                    lambda info: info.dialogue_style == "Direct",
                    "Approaches that explain everything outright are left out, "
                    "as you asked.",
                    "your preference for guiding questions",
                )
            )
        return wishes

    def _allowed(
        self, records: LearnerRecords, approaches: dict[str, ApproachInfo]
    ) -> tuple[list[str], list[str]]:
        """The approaches that fit this learner, and what the learner is told.

        Wishes are taken in order of weight, and each is kept if some
        approach still fits it together with those already kept. One that
        cannot be kept is set aside, and the learner is told which.
        """

        def fitting(wishes: list[_Wish]) -> list[str]:
            return [
                iri
                for iri, info in sorted(approaches.items())
                if not any(wish.rules_out(info) for wish in wishes)
            ]

        kept: list[_Wish] = []
        aside: list[str] = []
        for wish in self._wishes(records):
            if fitting([*kept, wish]):
                kept.append(wish)
            else:
                aside.append(wish.set_aside)
        notes = [
            wish.left_out
            for wish in kept
            if any(wish.rules_out(info) for info in approaches.values())
        ]
        if aside:
            what = " and ".join(
                [", ".join(aside[:-1]), aside[-1]] if aside[1:] else aside
            )
            verb = "are" if aside[1:] else "is"
            notes.append(
                f"No approach fits everything on your profile, so {what} {verb} set "
                "aside for now."
            )
        return fitting(kept), notes

    def _concepts_of(
        self, question: str, packs: dict[str, Pack | None]
    ) -> tuple[str, ...]:
        """The concepts a question assesses in its pack's live version; none if it has gone."""
        slug = self._v.slug_of(question, "question")
        if slug is None:
            return ()
        if slug not in packs:
            try:
                packs[slug] = self._pack(slug)
            except NotFound:
                packs[slug] = None
        pack = packs[slug]
        info = pack.questions.get(question) if pack is not None else None
        return info.concepts if info is not None else ()

    def _stand_ins(self, records: LearnerRecords) -> dict[str, float | None]:
        """Each decision's short-term stand-in, until its real result arrives.

        The two the spec names: the grades given to explanations made under
        the decision, and whether the concept was recalled unaided the first
        time it came up a day or more after the decision, with no fresh
        teaching of it in between.
        """
        explanations: defaultdict[str, list[float]] = defaultdict(list)
        for attempt in records.attempts:
            if attempt.decision is not None and attempt.explanation_score is not None:
                explanations[attempt.decision].append(attempt.explanation_score)

        taught: defaultdict[str, list[DecisionRecord]] = defaultdict(list)
        for decision in sorted(records.decisions, key=lambda d: (d.at, d.number)):
            taught[decision.concept].append(decision)
        gap = timedelta(days=self._settings.retain_gap_days)
        recalled: dict[str, bool] = {}
        packs: dict[str, Pack | None] = {}
        for attempt in sorted(records.attempts, key=lambda a: (a.at, a.number)):
            for concept in self._concepts_of(attempt.question, packs):
                earlier = [d for d in taught[concept] if d.at <= attempt.at]
                if earlier and earlier[-1].at + gap <= attempt.at:
                    recalled.setdefault(
                        earlier[-1].iri, attempt.success and attempt.hints == 0
                    )
        return {
            decision.iri: bandit.stand_in_value(
                explanations[decision.iri], recalled.get(decision.iri)
            )
            for decision in records.decisions
        }

    def _outcomes(self, records: LearnerRecords) -> dict[str, list[Outcome]]:
        """What each of the learner's decisions counts for, by context."""
        stand_ins = self._stand_ins(records)
        seen: set[str] = set()
        found: dict[str, list[Outcome]] = {"first": [], "later": []}
        for decision in sorted(records.decisions, key=lambda d: d.number):
            context = "later" if decision.concept in seen else "first"
            seen.add(decision.concept)
            outcome = bandit.outcome_of(
                decision.approach,
                decision.reward,
                stand_ins[decision.iri],
                self._settings.weights,
            )
            if outcome is not None:
                found[context].append(outcome)
        return found

    def _similar_outcomes(self, records: LearnerRecords, context: str) -> list[Outcome]:
        """Results of other learners in the same age band, in the same context.

        Used only when at least a set number of other learners have results.
        """
        others = [
            list(by_context[context])
            for other_id, by_context in self._band(records.age_band).items()
            if other_id != records.learner_id and by_context[context]
        ]
        if len(others) < self._settings.least_similar_learners:
            return []
        return [outcome for outcomes in others for outcome in outcomes]

    def _band(self, band: str) -> dict[str, dict[str, list[Outcome]]]:
        """Every learner in an age band and what their decisions count for.

        Held in memory and kept in step by ``_remember`` and ``_forget``. Once
        a minute it is also read afresh from the store. That reading takes
        long with many learners, so it holds no lock that another learner's
        request needs: only the learner whose next step set it off waits. What is saved or deleted in the
        meantime is noted and put right before the fresh reading is used, so
        a learner deleted while everyone is being read is still forgotten.
        While one request reads afresh, others in the band use what is held.
        """
        with self._similar_lock:
            now = monotonic_clock.monotonic()
            cached = self._similar.get(band)
            if cached is not None and (cached[0] > now or band in self._rebuilding):
                return dict(cached[1])
            turn = self._rebuild_turns.setdefault(band, threading.Lock())
        with turn:
            with self._similar_lock:
                now = monotonic_clock.monotonic()
                cached = self._similar.get(band)
                if cached is not None and cached[0] > now:
                    return dict(cached[1])
                changes = self._rebuilding[band] = _Rebuild()
            try:
                learners: dict[str, dict[str, list[Outcome]]] = {}
                for name in self._store.graphs(self._v.learner_graphs):
                    other_id = name.removeprefix(self._v.learner_graphs)
                    other = model.read_learner(
                        self._v, other_id, self._store.read(name)
                    )
                    if other is not None and other.age_band == band:
                        learners[other_id] = self._outcomes(other)
            except BaseException:
                with self._similar_lock:
                    del self._rebuilding[band]
                raise
            with self._similar_lock:
                del self._rebuilding[band]
                for gone in changes.forgotten:
                    learners.pop(gone, None)
                learners.update(changes.remembered)
                until = (
                    monotonic_clock.monotonic()
                    + self._settings.similar_learners_cache_seconds
                )
                self._similar[band] = (until, learners)
                return dict(learners)

    def forget_similar_learners(self) -> None:
        """Drop what is held about similar learners; it is read afresh when next needed."""
        with self._similar_lock:
            self._similar.clear()

    def _forget(self, learner_id: str) -> None:
        with self._similar_lock:
            for _, learners in self._similar.values():
                learners.pop(learner_id, None)
            for changes in self._rebuilding.values():
                changes.remembered.pop(learner_id, None)
                changes.forgotten.add(learner_id)

    def _remember(self, records: LearnerRecords) -> None:
        """Keep what is held about similar learners in step with a change just saved."""
        outcomes = self._outcomes(records)
        with self._similar_lock:
            cached = self._similar.get(records.age_band)
            if cached is not None:
                cached[1][records.learner_id] = outcomes
            changes = self._rebuilding.get(records.age_band)
            if changes is not None:
                changes.forgotten.discard(records.learner_id)
                changes.remembered[records.learner_id] = outcomes

    def approach_beliefs(
        self, learner_id: str, context: str = "first"
    ) -> dict[str, Arm]:
        """What the chooser currently believes about each approach for this learner."""
        _, records = self._load(learner_id)
        return self._arms(records, self._approaches(), context)[0]

    def _arms(
        self, records: LearnerRecords, approaches: dict[str, ApproachInfo], context: str
    ) -> tuple[dict[str, Arm], list[str], list[Outcome], list[Outcome]]:
        """Beliefs about each allowed approach, why any were left out, the results of
        similar learners that informed them, and the learner's own in this context."""
        allowed, notes = self._allowed(records, approaches)
        similar = [
            o for o in self._similar_outcomes(records, context) if o.approach in allowed
        ]
        default = self._v.base + "approach/" + self._settings.default_approach
        prior = bandit.prior_from_similar(
            allowed,
            similar,
            default=default if default in allowed else allowed[0],
            strength=self._settings.prior_strength,
        )
        own = [o for o in self._outcomes(records)[context] if o.approach in allowed]
        return bandit.posterior(prior, own), notes, similar, own

    def next_step(
        self, session_id: str, body: schemas.NextStepRequest
    ) -> schemas.NextStep:
        learner_id = body.learner_id
        with self._changing(learner_id):
            graph, records = self._load(learner_id)
            pack = self._pack(body.pack)
            approaches = self._approaches()

            due = self._due(records, pack)
            if len(due) >= self._settings.reviews_first_at:
                return schemas.ReviewsFirst(
                    due=len(due), why=why_reviews_first(len(due))
                )

            # The second list is a safeguard: as the rules stand, some concept is
            # open whenever any is unfinished, so it is never reached.
            candidates = self._open(records, pack) or [
                c for c in pack.concepts.concepts if not self._secure(records, c)
            ]
            if not candidates:
                why = "You have finished every topic in this pack."
                if any(concept in records.memory for concept in pack.concepts.concepts):
                    why += " Reviews will keep the topics you have practised fresh."
                return schemas.PackComplete(why=why)
            taught = self._taught_at(records, pack)
            in_progress = [c for c in candidates if c in taught]
            if in_progress:
                concept = max(in_progress, key=lambda c: (taught[c], c))
            else:
                concept = min(
                    candidates, key=lambda c: (len(pack.concepts.requires[c]), c)
                )
            reason = self._reason(records, pack, concept)

            estimate = records.estimates.get(concept)
            if estimate is not None and estimate.can_apply and not estimate.can_explain:
                activity: schemas.Activity = "explain"
            elif concept not in taught and not self._secure(records, concept):
                activity = "learn"
            else:
                activity = "practise"

            target = target_difficulty(
                self._belief(records, concept), self._settings.bkt
            )
            question = self._question_for(
                records, pack, concept, activity == "explain", target
            )

            context = (
                "later"
                if any(d.concept == concept for d in records.decisions)
                else "first"
            )
            arms, notes, similar, own = self._arms(records, approaches, context)
            choice = bandit.choose(arms, self._rng)
            why = self._why(
                pack,
                concept,
                reason,
                activity,
                approaches,
                arms,
                choice,
                notes,
                similar,
                own,
                context,
                all(self._secure(records, p) for p in pack.concepts.requires[concept]),
                question is not None,
            )
            now = self._clock()
            node = model.add_decision(
                self._v,
                graph,
                learner_id,
                pack_graph=pack.graph,
                concept=concept,
                approach=choice.approach,
                alternatives=choice.alternatives,
                propensity=choice.propensity,
                why=why,
                at=now,
            )
            self._save(learner_id, graph)
            return schemas.Decision(
                decision_id=self._record_id(str(node)),
                session_id=session_id,
                concept=concept,
                activity=activity,
                approach=choice.approach,
                alternatives=list(choice.alternatives),
                propensity=round(choice.propensity, 3),
                question=question,
                target_difficulty=target,
                why=why,
                decided_at=now,
            )

    def _question_for(
        self,
        records: LearnerRecords,
        pack: Pack,
        concept: str,
        explain: bool,
        target: int,
    ) -> str | None:
        """The question nearest the target difficulty, new ones first."""
        on_concept = pack.questions_on(concept)
        pool = [
            q for q in on_concept if (pack.questions[q].kind == "Explain") == explain
        ]
        pool = pool or on_concept
        done = {a.question for a in records.attempts if a.success and a.hints == 0}
        if not pool:
            return None
        return min(
            pool,
            key=lambda q: (q in done, abs(pack.questions[q].difficulty - target), q),
        )

    def _why(
        self,
        pack: Pack,
        concept: str,
        reason: str,
        activity: str,
        approaches: dict[str, ApproachInfo],
        arms: dict[str, Arm],
        choice: bandit.Choice,
        notes: list[str],
        similar: list[Outcome],
        own: list[Outcome],
        context: str,
        ready: bool,
        has_question: bool,
    ) -> str:
        """The plain-English reason stored with the decision. Every part of it must be true.

        ``context`` is "first" for the first decision on a concept and "later"
        for every one after it, whether the next step of the same lesson or a
        going over again. ``ready`` says whether everything the concept builds
        on is secure.
        """
        first = why_this_concept(
            pack.labels[concept],
            reason,
            builds_on_something=bool(pack.concepts.requires[concept]),
            ready=ready,
        )
        second = {
            "learn": (
                "You have not had a lesson on it yet, so we begin by teaching it."
                if context == "first"
                # A step on it was offered before. What kind of step is not
                # kept, so nothing is said of it: only what is known.
                else "You are not yet secure on it, so this step teaches it."
            ),
            "practise": (
                "Practice is pitched as near as we can to three in four right."
                if has_question
                # A pack can be republished without a topic's questions.
                else "There is no practice question on it at the moment."
            ),
            "explain": "You can do it; the next step is to explain why it works.",
        }[activity]

        third = f'The approach is "{approaches[choice.approach].label}", because '
        left_out = len(arms) < len(approaches)
        third += self._because(arms, choice, similar, own, context, left_out) + "."
        fourth = "".join(f" {note}" for note in notes)
        return f"{first} {second} {third}{fourth}"

    @staticmethod
    def _went(outcomes: list[Outcome]) -> dict[str, float]:
        """How each approach has gone, from 0 to 1, over the results given."""
        good: defaultdict[str, float] = defaultdict(float)
        total: defaultdict[str, float] = defaultdict(float)
        for outcome in outcomes:
            good[outcome.approach] += outcome.weight * outcome.value
            total[outcome.approach] += outcome.weight
        return {name: good[name] / total[name] for name in total if total[name] > 0}

    def _because(
        self,
        arms: dict[str, Arm],
        choice: bandit.Choice,
        similar: list[Outcome],
        own: list[Outcome],
        context: str,
        some_left_out: bool,
    ) -> str:
        """Why this approach: see ``why_this_approach``."""
        usual = self._v.base + "approach/" + self._settings.default_approach
        return why_this_approach(
            choice.approach,
            allowed=len(arms),
            left_out=some_left_out,
            went=self._went(own),
            theirs=self._went(similar),
            context=context,
            usual=choice.approach == usual,
        )

    # --------------------------------------------------------------- events

    def record_event(self, body: schemas.Event) -> schemas.EstimatesUpdated:
        if isinstance(body, schemas.AttemptEvent):
            return self._record_attempt(body)
        learner_id, number = self._parse(body.attempt_id, "attempt")
        lp = self._v.lp
        with self._changing(learner_id):
            graph, records = self._load(learner_id)
            node = URIRef(f"{self._v.learner(learner_id)}/attempt/{number}")
            if (node, RDF.type, lp.Attempt) not in graph:
                raise NotFound("there is no such attempt")
            if isinstance(body, schemas.HintEvent):
                hints = int(str(graph.value(node, lp.hintsUsed) or 0))
                graph.set((node, lp.hintsUsed, model.Literal(hints + 1)))
            elif isinstance(body, schemas.SelfExplanationGrade):
                graph.set((node, lp.explanationScore, model.decimal(body.score)))
            else:
                graph.set((node, lp.confidence, model.decimal(body.confidence)))
            question = str(graph.value(node, lp.about))
            pack = self._pack_of(question)
            return self._saved_estimates(
                learner_id, graph, records, pack, node, question
            )

    def _pack_of(self, question: str) -> Pack:
        slug = self._v.slug_of(question, "question")
        try:
            pack = self._pack(slug) if slug is not None else None
        except NotFound:
            pack = None
        if pack is None or question not in pack.questions:
            raise Invalid("that question is not in a published pack")
        return pack

    def _record_attempt(self, body: schemas.AttemptEvent) -> schemas.EstimatesUpdated:
        learner_id = body.learner_id
        with self._changing(learner_id):
            graph, records = self._load(learner_id)
            pack = self._pack_of(body.question)
            info = pack.questions[body.question]

            decision: str | None = None
            if body.decision_id is not None:
                match = RECORD_ID.fullmatch(body.decision_id)
                mine = {self._record_id(d.iri): d.iri for d in records.decisions}
                if match is None or body.decision_id not in mine:
                    raise Invalid("that decision is not one of this learner's")
                decision = mine[body.decision_id]

            at = self._answered_at(body.at)

            error_type, misconception = body.error_type, body.misconception
            if body.success:
                if error_type is not None or misconception is not None:
                    raise Invalid(
                        "a right answer has no error type and no misconception"
                    )
            elif misconception is not None:
                if misconception not in pack.misconceptions or error_type not in (
                    None,
                    "ConceptualError",
                ):
                    raise Invalid("that misconception does not fit this answer")
                error_type = "ConceptualError"
            elif error_type == "ConceptualError":
                raise Invalid("a conceptual error must name its misconception")
            elif error_type is None:
                # A wrong answer the pack already knows reveals its misconception.
                misconception = info.wrong_answers.get(body.response.strip())
                error_type = "ConceptualError" if misconception else "Unclassified"

            node = model.add_attempt(
                self._v,
                graph,
                learner_id,
                pack_graph=pack.graph,
                question=body.question,
                decision=decision,
                at=at,
                response=body.response,
                success=body.success,
                duration_seconds=body.duration_seconds,
                hints=body.hints_used,
                confidence=body.confidence,
                explanation_score=body.explanation_score,
                error_type=error_type,
                misconception=misconception,
            )
            return self._saved_estimates(
                learner_id, graph, records, pack, node, body.question
            )

    def _answered_at(self, given: datetime | None) -> datetime:
        """When an answer was given: now, or the client's time if it is believable."""
        now = self._clock()
        if given is None:
            return now
        if given.tzinfo is None:
            raise Invalid("a time must carry its time zone")
        try:
            at = model.as_utc(given)
        except (OverflowError, ValueError) as out_of_range:
            raise Invalid("that time is out of range") from out_of_range
        if at > now + timedelta(seconds=self._settings.clock_allowance_seconds):
            raise Invalid("an answer cannot be timed in the future")
        if at < now - timedelta(days=self._settings.oldest_answer_days):
            raise Invalid("that answer is timed too long ago to be recorded")
        return at

    def _saved_estimates(
        self,
        learner_id: str,
        graph: Graph,
        before: LearnerRecords,
        pack: Pack,
        attempt: URIRef,
        question: str,
    ) -> schemas.EstimatesUpdated:
        """Save, and report the estimates and memories the event touched."""
        self._ready(learner_id, graph, [pack])
        after = self._records(learner_id, graph)
        asked_about = set(pack.questions[question].concepts)
        estimates = [
            estimate
            for concept, estimate in sorted(after.estimates.items())
            if concept in asked_about or before.estimates.get(concept) != estimate
        ]
        memory = [
            record
            for concept, record in sorted(after.memory.items())
            if concept in asked_about or before.memory.get(concept) != record
        ]
        updated = schemas.EstimatesUpdated(
            attempt_id=self._record_id(str(attempt)),
            estimates=[self._mastery_view(e) for e in estimates],
            memory=[self._memory_view(m) for m in memory],
        )
        self._write(learner_id, graph)
        return updated

    # -------------------------------------------------------------- reviews

    def reviews_due(self, learner_id: str, pack_slug: str) -> schemas.ReviewQueue:
        _, records = self._load(learner_id)
        pack = self._pack(pack_slug)
        due = self._due(records, pack)
        speed = trace(records, pack, self._settings).speed if due else 1.0
        now = self._clock()

        # Interleave: take the most overdue of each topic in turn.
        by_topic: defaultdict[str, list[MemoryRecord]] = defaultdict(list)
        for record in due:
            by_topic[pack.topics.get(record.concept, "")].append(record)
        queue: list[MemoryRecord] = []
        while any(by_topic.values()):
            waiting = [
                topic for topic, records_left in by_topic.items() if records_left
            ]
            for topic in sorted(waiting, key=lambda t: by_topic[t][0].next_review_at):
                queue.append(by_topic[topic].pop(0))

        reviews: list[schemas.DueReview] = []
        for record in queue:
            since = record.last_reviewed_at or record.next_review_at
            elapsed = max(0.0, (now - since).total_seconds() / 86400)
            target = target_difficulty(
                self._belief(records, record.concept), self._settings.bkt
            )
            reviews.append(
                schemas.DueReview(
                    concept=record.concept,
                    label=pack.labels[record.concept],
                    topic=pack.topics.get(record.concept, ""),
                    question=self._question_for(
                        records, pack, record.concept, False, target
                    ),
                    due_since=record.next_review_at,
                    retrievability=round(
                        fsrs.retrievability(elapsed, record.memory.stability * speed), 4
                    ),
                )
            )
        return schemas.ReviewQueue(learner_id=learner_id, reviews=reviews)

    # ------------------------------------------------- rewards and decisions

    def _decision(self, decision_id: str) -> tuple[str, Graph, DecisionRecord]:
        learner_id, number = self._parse(decision_id, "decision")
        graph, records = self._load(learner_id)
        for decision in records.decisions:
            if decision.number == number:
                return learner_id, graph, decision
        raise NotFound("there is no such decision")

    def record_reward(self, body: schemas.DelayedOutcome) -> schemas.RewardRecorded:
        learner_id, _ = self._parse(body.decision_id, "decision")
        with self._changing(learner_id):
            _, graph, decision = self._decision(body.decision_id)
            value = bandit.reward(
                body.delayed_recall,
                body.transfer_success,
                body.hint_use,
                self._settings.weights,
            )
            graph.set((URIRef(decision.iri), self._v.lp.reward, model.decimal(value)))
            self._save(learner_id, graph)
        return schemas.RewardRecorded(
            decision_id=body.decision_id, reward=round(value, 4)
        )

    def decision(self, decision_id: str) -> schemas.DecisionRecordView:
        learner_id, _, decision = self._decision(decision_id)
        return schemas.DecisionRecordView(
            decision_id=decision_id,
            learner_id=learner_id,
            concept=decision.concept,
            approach=decision.approach,
            alternatives=list(decision.alternatives),
            propensity=decision.propensity,
            why=decision.why,
            reward=decision.reward,
            decided_at=decision.at,
        )
