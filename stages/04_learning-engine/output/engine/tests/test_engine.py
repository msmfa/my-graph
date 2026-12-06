"""What the endpoint-by-endpoint contract tests do not reach.

Starting beliefs from similar learners, real results replacing stand-ins, a
pack republished part-way through a learner's history, and answers that
arrive at the same moment.
"""

from __future__ import annotations

import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

from engine import schemas
from engine.app import create_app
from engine.bandit import Arm
from engine.config import EngineSettings
from engine.service import Engine
from engine.store import GraphStore, InMemoryStore, StoreError
from engine.tests.conftest import (
    APPROACHES_GRAPH,
    BASE,
    CATALOG_GRAPH,
    PACK,
    PACK_GRAPH,
    PACK_SLUG,
    SOCRATIC,
    WORKED,
    Clock,
    seed,
)
from engine.tests.test_api import (
    assert_valid,
    attempt,
    concept,
    learner_graph,
    new_learner,
    next_step,
    question,
)
from engine.validation import Validator

LP = Namespace(BASE + "ontology#")
NEXT_PACK_GRAPH = f"{BASE}graph/pack/{PACK_SLUG}/0.2.0"
UNINFORMED = {WORKED: Arm(2.0, 1.0), SOCRATIC: Arm(1.0, 1.0)}
ADULT: dict[str, Any] = {"age_band": "Age18Plus"}


def same(found: dict[str, Arm], expected: dict[str, Arm]) -> bool:
    return found.keys() == expected.keys() and all(
        found[name].alpha == pytest.approx(expected[name].alpha)
        and found[name].beta == pytest.approx(expected[name].beta)
        for name in expected
    )


def taught_socratically(client: TestClient, *, went_well: bool) -> str:
    """An adult learner who only takes guiding questions, with one real result in."""
    learner_id = new_learner(client, **ADULT)
    client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "preference", "preference": "prefers_guiding_questions"},
    )
    step = next_step(client, learner_id)
    assert step["approach"] == SOCRATIC
    score = 1.0 if went_well else 0.0
    response = client.post(
        "/rewards",
        json={
            "kind": "delayed_outcome",
            "decision_id": step["decision_id"],
            "delayed_recall": score,
            "transfer_success": score,
            "hint_use": 1.0 - score,
        },
    )
    assert response.status_code == 200, response.text
    return learner_id


# ------------------------------------------- beliefs from similar learners


def test_with_nobody_to_learn_from_the_usual_approach_gets_a_head_start(
    client: TestClient, engine: Engine
) -> None:
    learner_id = new_learner(client, **ADULT)
    assert same(engine.approach_beliefs(learner_id), UNINFORMED)


def test_a_new_learner_starts_from_what_worked_for_learners_like_them(
    client: TestClient, engine: Engine
) -> None:
    for _ in range(6):
        taught_socratically(client, went_well=True)
    learner_id = new_learner(client, **ADULT)
    beliefs = engine.approach_beliefs(learner_id)
    # Six good results, counted as four at most; no head start once informed.
    assert same(beliefs, {WORKED: Arm(1.0, 1.0), SOCRATIC: Arm(5.0, 1.0)})


def test_the_why_says_when_similar_learners_led_the_choice(client: TestClient) -> None:
    for _ in range(6):
        taught_socratically(client, went_well=True)
    whys: list[str] = []
    for _ in range(8):
        step = next_step(client, new_learner(client, **ADULT))
        if step["approach"] == SOCRATIC:
            whys.append(step["why"])
    assert whys, "the approach that worked for similar learners was never chosen"
    assert all("learners like you" in why for why in whys)


def test_poor_results_for_similar_learners_count_against_an_approach(
    client: TestClient, engine: Engine
) -> None:
    for _ in range(5):
        taught_socratically(client, went_well=False)
    learner_id = new_learner(client, **ADULT)
    assert same(
        engine.approach_beliefs(learner_id),
        {WORKED: Arm(1.0, 1.0), SOCRATIC: Arm(1.0, 5.0)},
    )


def test_learners_of_another_age_are_not_similar(
    client: TestClient, engine: Engine
) -> None:
    for _ in range(5):
        taught_socratically(client, went_well=True)
    learner_id = new_learner(client, age_band="Age13to15")
    assert same(engine.approach_beliefs(learner_id), UNINFORMED)


def test_fewer_than_five_similar_learners_are_not_used(
    client: TestClient, engine: Engine
) -> None:
    """A head count: a starting point never rests on fewer than five other learners."""
    for _ in range(4):
        taught_socratically(client, went_well=True)
    learner_id = new_learner(client, **ADULT)
    assert same(engine.approach_beliefs(learner_id), UNINFORMED)


def test_a_deleted_learner_stops_counting_at_once(
    client: TestClient, engine: Engine
) -> None:
    others = [taught_socratically(client, went_well=True) for _ in range(5)]
    learner_id = new_learner(client, **ADULT)
    assert not same(engine.approach_beliefs(learner_id), UNINFORMED)

    client.delete(f"/learners/{others[0]}")
    # Four are left, which is too few to use; nothing of the fifth remains.
    assert same(engine.approach_beliefs(learner_id), UNINFORMED)


def test_the_learners_own_results_do_not_count_as_a_similar_learners(
    client: TestClient, engine: Engine
) -> None:
    for _ in range(5):
        taught_socratically(client, went_well=True)
    unlucky = taught_socratically(client, went_well=False)
    # Five good results from the others, counted as four; then one poor result of their own.
    assert same(engine.approach_beliefs(unlucky), {SOCRATIC: Arm(5.0, 2.0)})


# ------------------------------------------------ stand-ins and real results


def test_a_right_answer_in_the_lesson_counts_for_nothing_yet(
    client: TestClient, engine: Engine
) -> None:
    """The engine is not rewarded for a correct answer now (learning-approach.md)."""
    learner_id = new_learner(client, **ADULT)
    step = next_step(client, learner_id)
    client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=step["decision_id"]),
    )
    assert same(engine.approach_beliefs(learner_id), UNINFORMED)


def test_a_graded_explanation_stands_in_until_the_real_result(
    client: TestClient, engine: Engine
) -> None:
    learner_id = new_learner(client, **ADULT)
    step = next_step(client, learner_id)
    chosen = step["approach"]
    client.post(
        "/events",
        json=attempt(
            learner_id,
            "gradient-explain",
            decision_id=step["decision_id"],
            explanation_score=0.8,
        ),
    )
    # A stand-in of 0.8, counted at three tenths of a real result.
    before = engine.approach_beliefs(learner_id)[chosen]
    assert before.alpha == pytest.approx(UNINFORMED[chosen].alpha + 0.3 * 0.8)
    assert before.beta == pytest.approx(UNINFORMED[chosen].beta + 0.3 * 0.2)

    client.post(
        "/rewards",
        json={
            "kind": "delayed_outcome",
            "decision_id": step["decision_id"],
            "delayed_recall": 0.0,
            "transfer_success": 0.0,
            "hint_use": 1.0,
        },
    )
    # The real result was the worst there is: it counts in full, the stand-in not at all.
    after = engine.approach_beliefs(learner_id)[chosen]
    assert after.alpha == pytest.approx(UNINFORMED[chosen].alpha)
    assert after.beta == pytest.approx(UNINFORMED[chosen].beta + 1.0)


def test_recall_a_day_or_more_later_stands_in_too(
    client: TestClient, engine: Engine, clock: Clock
) -> None:
    learner_id = new_learner(client, **ADULT)
    step = next_step(client, learner_id)
    chosen = step["approach"]

    clock.forward(hours=23)
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    assert same(engine.approach_beliefs(learner_id), UNINFORMED)  # too soon to count

    clock.forward(hours=2)
    client.post("/events", json=attempt(learner_id, "gradient-recall", success=False))
    belief = engine.approach_beliefs(learner_id)[chosen]
    assert belief.alpha == pytest.approx(UNINFORMED[chosen].alpha)
    assert belief.beta == pytest.approx(UNINFORMED[chosen].beta + 0.3)

    # Only the first such answer counts; a later one does not change the stand-in.
    clock.forward(days=3)
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    assert engine.approach_beliefs(learner_id)[chosen].beta == pytest.approx(
        UNINFORMED[chosen].beta + 0.3
    )


def test_recall_with_a_hint_is_not_recall(
    client: TestClient, engine: Engine, clock: Clock
) -> None:
    learner_id = new_learner(client, **ADULT)
    chosen = next_step(client, learner_id)["approach"]
    clock.forward(days=2)
    client.post("/events", json=attempt(learner_id, "gradient-recall", hints_used=1))
    belief = engine.approach_beliefs(learner_id)[chosen]
    assert belief.beta == pytest.approx(UNINFORMED[chosen].beta + 0.3)


def reward(client: TestClient, decision_id: str, good: float) -> None:
    response = client.post(
        "/rewards",
        json={
            "kind": "delayed_outcome",
            "decision_id": decision_id,
            "delayed_recall": good,
            "transfer_success": good,
            "hint_use": 1.0 - good,
        },
    )
    assert response.status_code == 200, response.text


def test_a_topics_first_step_and_its_later_steps_are_judged_apart(
    client: TestClient, engine: Engine
) -> None:
    learner_id = new_learner(client, **ADULT)
    client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "preference", "preference": "prefers_guiding_questions"},
    )
    start = {SOCRATIC: Arm(2.0, 1.0)}
    first = next_step(client, learner_id)
    reward(client, first["decision_id"], 1.0)
    assert same(engine.approach_beliefs(learner_id, "first"), {SOCRATIC: Arm(3.0, 1.0)})
    assert same(engine.approach_beliefs(learner_id, "later"), start)

    again = next_step(client, learner_id)
    assert again["concept"] == first["concept"]
    reward(client, again["decision_id"], 0.0)
    assert same(engine.approach_beliefs(learner_id, "first"), {SOCRATIC: Arm(3.0, 1.0)})
    assert same(engine.approach_beliefs(learner_id, "later"), {SOCRATIC: Arm(2.0, 2.0)})


# ----------------------------------------------- what fits this learner


def test_a_learner_who_needs_shorter_sessions_is_not_given_long_ones(
    client: TestClient, engine: Engine, store: GraphStore
) -> None:
    approaches = store.read(APPROACHES_GRAPH)
    long_one = URIRef(f"{BASE}approach/long-project")
    for predicate, value in approaches.predicate_objects(URIRef(WORKED)):
        approaches.add((long_one, predicate, value))
    approaches.set((long_one, LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)

    unhurried = new_learner(client, **ADULT)
    assert str(long_one) in engine.approach_beliefs(unhurried)

    shorter = new_learner(
        client,
        **ADULT,
        accommodations=[{"type": "ShorterSessions", "set_by": "SetByLearner"}],
    )
    assert set(engine.approach_beliefs(shorter)) == {WORKED, SOCRATIC}
    step = next_step(client, shorter)
    assert str(long_one) not in [step["approach"], *step["alternatives"]]
    assert "long sessions are left out" in step["why"]


# ------------------------------------------------------ check before write


def test_nothing_is_written_when_the_check_refuses(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    """Rule 6: a graph that fails stage 02's checks never reaches the store.

    Every kind of request that writes is tried: an answer, each later event
    on an answer, a next step, a reward, and each kind of correction.
    """
    learner_id = new_learner(client)
    step = next_step(client, learner_id)
    answer = client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=step["decision_id"]),
    ).json()
    name = f"{BASE}graph/learner/{learner_id}"
    spoiled = store.read(name)
    me = URIRef(f"{BASE}learner/{learner_id}")
    # A second age band: the shapes allow one.
    spoiled.add((me, LP.ageBand, LP.Age13to15))
    store.write(name, spoiled)
    assert validator.learner_findings(learner_id, store) != []
    before = set(store.read(name))

    profile = f"/learners/{learner_id}/profile"
    asking = {"kind": "next_step_request", "learner_id": learner_id, "pack": PACK_SLUG}
    known = {"pack": PACK_SLUG, "concept": concept("gradient-of-a-curve")}
    later = {"attempt_id": answer["attempt_id"]}
    outcome = {
        "kind": "delayed_outcome",
        "decision_id": step["decision_id"],
        "delayed_recall": 1.0,
        "transfer_success": 1.0,
        "hint_use": 0.0,
    }
    writes = {
        "answer": lambda: client.post(
            "/events", json=attempt(learner_id, "gradient-recall")
        ),
        "hint": lambda: client.post("/events", json={"kind": "hint", **later}),
        "grade": lambda: client.post(
            "/events", json={"kind": "self_explanation_grade", "score": 0.5, **later}
        ),
        "confidence": lambda: client.post(
            "/events", json={"kind": "confidence_rating", "confidence": 0.5, **later}
        ),
        "next step": lambda: client.post("/sessions/s/next-step", json=asking),
        "reward": lambda: client.post("/rewards", json=outcome),
        "preference": lambda: client.patch(
            profile, json={"kind": "preference", "preference": "no_interest_analogies"}
        ),
        "knows": lambda: client.patch(profile, json={"kind": "knows_this", **known}),
        "does not know": lambda: client.patch(
            profile, json={"kind": "does_not_know_this", **known}
        ),
    }
    for what, write in writes.items():
        response = write()
        assert response.status_code == 422, (what, response.text)
        assert response.json()["code"] == "invalid", what
        assert "data model" in response.json()["message"], what
        assert set(store.read(name)) == before, what


# ------------------------------------------------------------- housekeeping


def test_refused_requests_leave_no_locks_behind(
    client: TestClient, engine: Engine
) -> None:
    """A lock is kept only while a request is using it."""
    learner_id = new_learner(client)
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    assert engine.locks_held() == 0
    words = {"kind": "preference", "preference": "other", "statement": "x"}
    for n in range(50):
        ghost = f"l_ghost{n:06d}"
        assert client.delete(f"/learners/{ghost}").status_code == 404
        gone = client.post("/events", json=attempt(ghost, "gradient-recall"))
        assert gone.status_code == 404
        client.patch(f"/learners/{ghost}/profile", json=words)
        client.patch(f"/learners/not an id {n}/profile", json=words)
    assert engine.locks_held() == 0
    client.delete(f"/learners/{learner_id}")
    assert engine.locks_held() == 0


class DeletingStore(InMemoryStore):
    """Deletes one learner through the engine while the engine is reading everyone."""

    def __init__(self) -> None:
        super().__init__()
        self.victim: str | None = None
        self.delete: threading.Thread | None = None

    def read(self, graph: str) -> Graph:
        found = super().read(graph)
        victim = self.victim
        if victim is not None and graph.endswith(victim) and self.delete is not None:
            self.victim = None
            self.delete.start()
            # Wait until the delete has dropped the graph; it then needs the cache.
            for _ in range(2000):
                if len(super().read(graph)) == 0:
                    break
                time.sleep(0.001)
        return found


def test_a_learner_deleted_while_everyone_is_being_read_does_not_linger(
    validator: Validator, clock: Clock
) -> None:
    store = DeletingStore()
    seed(store)
    engine = Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(5),
    )
    with TestClient(create_app(engine)) as client:
        others = [taught_socratically(client, went_well=True) for _ in range(5)]
        observer = new_learner(client, **ADULT)
        engine.forget_similar_learners()  # as if the minute had passed
        store.delete = threading.Thread(target=engine.delete_learner, args=(others[0],))
        store.victim = others[0]
        engine.approach_beliefs(observer)
        store.delete.join(timeout=10)
        assert not store.delete.is_alive()
        # Four are left, too few to use: nothing of the deleted learner is held.
        assert same(engine.approach_beliefs(observer), UNINFORMED)


class StoppingStore(InMemoryStore):
    """Stops just after reading one learner's graph, until told to go on."""

    def __init__(self) -> None:
        super().__init__()
        self.stop_after: str | None = None
        self.stopped = threading.Event()
        self.go_on = threading.Event()

    def read(self, graph: str) -> Graph:
        found = super().read(graph)
        if self.stop_after is not None and graph.endswith(self.stop_after):
            self.stop_after = None
            self.stopped.set()
            assert self.go_on.wait(timeout=20)
        return found


def test_reading_everyone_holds_up_no_ones_answer_and_loses_no_result(
    validator: Validator, clock: Clock
) -> None:
    """While everyone's results are being read afresh, writes carry on.

    And a result saved in the meantime is in what is held afterwards, though
    the reading had already passed that learner by.
    """
    store = StoppingStore()
    seed(store)
    engine = Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(5),
    )
    with TestClient(create_app(engine)) as client:
        for _ in range(5):
            taught_socratically(client, went_well=True)
        late = new_learner(client, **ADULT)
        client.patch(
            f"/learners/{late}/profile",
            json={"kind": "preference", "preference": "prefers_guiding_questions"},
        )
        undecided = next_step(client, late)
        observer = new_learner(client, **ADULT)
        writer = new_learner(client, age_band="Age13to15")
    engine.forget_similar_learners()  # as if the minute had passed

    store.stop_after = late
    reading = threading.Thread(target=engine.approach_beliefs, args=(observer,))
    reading.start()
    assert store.stopped.wait(timeout=20)

    def write() -> None:
        engine.record_event(
            schemas.AttemptEvent.model_validate(attempt(writer, "gradient-recall"))
        )
        engine.record_reward(
            schemas.DelayedOutcome(
                kind="delayed_outcome",
                decision_id=undecided["decision_id"],
                delayed_recall=0.0,
                transfer_success=0.0,
                hint_use=1.0,
            )
        )

    writing = threading.Thread(target=write)
    writing.start()
    writing.join(timeout=10)
    held_up = writing.is_alive()
    store.go_on.set()
    reading.join(timeout=10)
    writing.join(timeout=10)
    assert not held_up, "an answer waited for everyone to be read"
    assert not reading.is_alive()
    # Five good results and the late poor one, counted as four at most.
    good = 4 * 5 / 6
    assert same(
        engine.approach_beliefs(observer),
        {WORKED: Arm(1.0, 1.0), SOCRATIC: Arm(1 + good, 1 + 4 - good)},
    )


class FailingStore(InMemoryStore):
    """Fails at a chosen moment, as a store does when the network drops."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_listing = False
        self.go_down_after_next_write = False
        self.fail_after_next_drop = False
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise StoreError("the graph store could not be reached")

    def graphs(self, prefix: str) -> list[str]:
        self._check()
        if self.fail_listing:
            self.fail_listing = False
            raise StoreError("the graph store could not be reached")
        return super().graphs(prefix)

    def write(self, graph: str, data: Graph) -> None:
        self._check()
        super().write(graph, data)
        if self.go_down_after_next_write and "/graph/learner/" in graph:
            self.go_down_after_next_write = False
            self.down = True

    def read(self, graph: str) -> Graph:
        self._check()
        return super().read(graph)

    def drop(self, graph: str) -> None:
        self._check()
        super().drop(graph)
        if self.fail_after_next_drop:
            self.fail_after_next_drop = False
            raise StoreError("the graph store did not say whether the graph went")


def failing_engine(
    validator: Validator, clock: Clock, settings: EngineSettings | None = None
) -> tuple[FailingStore, Engine]:
    store = FailingStore()
    seed(store)
    engine = Engine(
        store=store,
        validator=validator,
        settings=settings or EngineSettings(),
        clock=clock,
        rng=random.Random(5),
    )
    return store, engine


def test_a_reading_of_everyone_that_fails_is_tried_again_not_left_half_done(
    validator: Validator, clock: Clock
) -> None:
    """With nothing held for longer than a moment, every next step reads afresh.

    A reading that fails must not leave the engine believing one is still
    under way, or it would go on using what it held before for good.
    """
    store, engine = failing_engine(
        validator, clock, EngineSettings(similar_learners_cache_seconds=0.0)
    )
    with TestClient(create_app(engine)) as client:
        others = [taught_socratically(client, went_well=True) for _ in range(6)]
        observer = new_learner(client, **ADULT)
        assert not same(engine.approach_beliefs(observer), UNINFORMED)
        store.fail_listing = True
        asking = {
            "kind": "next_step_request",
            "learner_id": observer,
            "pack": PACK_SLUG,
        }
        assert client.post("/sessions/s/next-step", json=asking).status_code == 503
        # Two learners go, behind the engine's back: four are left, too few to use.
        for gone in others[:2]:
            store.drop(f"{BASE}graph/learner/{gone}")
        assert same(engine.approach_beliefs(observer), UNINFORMED)


def test_what_was_saved_is_reported_saved_though_the_store_then_goes_down(
    validator: Validator, clock: Clock
) -> None:
    """Else the caller would send it again and the learner would have it twice.

    The store goes down straight after the write and stays down, so nothing
    that builds the answer may read the store after the write.
    """
    store, engine = failing_engine(validator, clock)
    with TestClient(create_app(engine)) as client:
        others = [taught_socratically(client, went_well=True) for _ in range(6)]
        learner_id = new_learner(client, **ADULT)
        assert not same(engine.approach_beliefs(learner_id), UNINFORMED)
        step = next_step(client, learner_id)
        profile = f"/learners/{learner_id}/profile"
        known = {"pack": PACK_SLUG, "concept": concept("gradient-of-a-curve")}
        outcome = {
            "kind": "delayed_outcome",
            "decision_id": step["decision_id"],
            "delayed_recall": 1.0,
            "transfer_success": 1.0,
            "hint_use": 0.0,
        }
        answered = attempt(
            learner_id, "gradient-recall", decision_id=step["decision_id"]
        )
        words = {"kind": "preference", "preference": "other", "statement": "x"}
        asking = {
            "kind": "next_step_request",
            "learner_id": learner_id,
            "pack": PACK_SLUG,
        }
        writes = {
            "answer": lambda: client.post("/events", json=answered),
            "knows": lambda: client.patch(
                profile, json={"kind": "knows_this", **known}
            ),
            "preference": lambda: client.patch(profile, json=words),
            "reward": lambda: client.post("/rewards", json=outcome),
            "next step": lambda: client.post("/sessions/s/next-step", json=asking),
        }
        for what, write in writes.items():
            before = len(learner_graph(store, learner_id))
            store.go_down_after_next_write = True
            response = write()
            assert store.down, f"{what}: the store never went down"
            store.down = False
            assert response.status_code == 200, (what, response.text)
            assert len(learner_graph(store, learner_id)) > before, what
        graph = learner_graph(store, learner_id)
        assert len(list(graph.subjects(RDF.type, LP.Attempt))) == 1

        # What was held about similar learners was dropped when it could not be
        # kept in step, so a change made behind the engine's back is now seen:
        # three of the six go, leaving three and this learner, too few to use.
        for gone in others[:3]:
            store.drop(f"{BASE}graph/learner/{gone}")
        assert same(engine.approach_beliefs(new_learner(client, **ADULT)), UNINFORMED)


def test_a_delete_the_store_did_not_confirm_still_leaves_nothing_held(
    validator: Validator, clock: Clock
) -> None:
    """The graph went, but the store failed before saying so."""
    store, engine = failing_engine(validator, clock)
    with TestClient(create_app(engine)) as client:
        others = [taught_socratically(client, went_well=True) for _ in range(5)]
        observer = new_learner(client, **ADULT)
        assert not same(engine.approach_beliefs(observer), UNINFORMED)
        store.fail_after_next_drop = True
        assert client.delete(f"/learners/{others[0]}").status_code == 503
        # Four are left, too few to use: nothing of the deleted learner is held.
        assert same(engine.approach_beliefs(observer), UNINFORMED)
        assert client.delete(f"/learners/{others[0]}").status_code == 404


class OddMapStore(InMemoryStore):
    """Answers a query with rows whose values are not what was asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.spoil: str | None = None

    def select(self, query: str, graphs: Any) -> list[dict[str, Any]]:
        rows = super().select(query, graphs)
        if self.spoil is None:
            return rows
        if self.spoil == "missing":
            return [{"learner": row["learner"]} for row in rows if "learner" in row]
        return [{**row, self.spoil: Literal("not what was asked for")} for row in rows]


@pytest.mark.parametrize("spoil", ["mastery", "nextReviewAt", "missing"])
def test_a_map_the_store_garbles_is_the_stores_failure(
    validator: Validator, clock: Clock, spoil: str
) -> None:
    """Values that cannot be read are a store failure, not a fault in the engine."""
    store = OddMapStore()
    seed(store)
    engine = Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(5),
    )
    with TestClient(create_app(engine), raise_server_exceptions=False) as client:
        learner_id = new_learner(client)
        client.post("/events", json=attempt(learner_id, "gradient-recall"))
        path = f"/learners/{learner_id}/map?pack={PACK_SLUG}"
        assert client.get(path).status_code == 200
        store.spoil = spoil
        garbled = client.get(path)
        assert garbled.status_code == 503, garbled.text
        assert garbled.json()["code"] == "store_unavailable"


class StoppingFailingStore(StoppingStore):
    """Stops after reading one learner, and can fail just after a delete went."""

    def __init__(self) -> None:
        super().__init__()
        self.fail_after_next_drop = False

    def drop(self, graph: str) -> None:
        super().drop(graph)
        if self.fail_after_next_drop:
            self.fail_after_next_drop = False
            raise StoreError("the graph store did not say whether the graph went")


def test_a_delete_not_confirmed_while_everyone_is_being_read_leaves_nothing_held(
    validator: Validator, clock: Clock
) -> None:
    """The reading had already passed the learner by when their graph went.

    The store failed before confirming the delete. What the reading puts
    back must not hold the learner it read before they went.
    """
    store = StoppingFailingStore()
    seed(store)
    engine = Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(5),
    )
    with TestClient(create_app(engine)) as client:
        others = [taught_socratically(client, went_well=True) for _ in range(5)]
        observer = new_learner(client, **ADULT)
    engine.forget_similar_learners()  # as if the minute had passed
    store.stop_after = others[0]
    reading = threading.Thread(target=engine.approach_beliefs, args=(observer,))
    reading.start()
    assert store.stopped.wait(timeout=20)
    store.fail_after_next_drop = True
    with pytest.raises(StoreError):
        engine.delete_learner(others[0])
    store.go_on.set()
    reading.join(timeout=20)
    assert not reading.is_alive()
    # Four are left, too few to use: nothing of the deleted learner is held.
    assert same(engine.approach_beliefs(observer), UNINFORMED)


# --------------------------------------------------- a pack republished


def publish_next_version(store: GraphStore, *, without: URIRef | None = None) -> None:
    """Version 0.2.0 goes live. Version 0.1.0 stays exactly as it was."""
    following = Graph()
    for triple in store.read(PACK_GRAPH):
        if without is None or without not in triple:
            following.add(triple)
    pack = URIRef(PACK.rstrip("/"))
    following.set((pack, LP.version, Literal("0.2.0")))
    store.write(NEXT_PACK_GRAPH, following)
    catalog = store.read(CATALOG_GRAPH)
    catalog.add((pack, LP.publishedGraph, URIRef(NEXT_PACK_GRAPH)))
    catalog.set((pack, LP.liveGraph, URIRef(NEXT_PACK_GRAPH)))
    store.write(CATALOG_GRAPH, catalog)


def pack_graphs_named(graph: Graph, kind: URIRef) -> set[str]:
    return {
        str(graph.value(node, LP.packGraph)) for node in graph.subjects(RDF.type, kind)
    }


def test_a_new_version_of_a_pack_takes_over_without_breaking_history(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    step = next_step(client, learner_id)
    client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=step["decision_id"]),
    )
    publish_next_version(store)

    response = client.post("/events", json=attempt(learner_id, "gradient-recall"))
    assert response.status_code == 200, response.text
    later = next_step(client, learner_id)
    assert later["kind"] == "decision"

    graph = learner_graph(store, learner_id)
    me = f"{BASE}learner/{learner_id}"
    assert str(graph.value(URIRef(f"{me}/attempt/1"), LP.packGraph)) == PACK_GRAPH
    assert str(graph.value(URIRef(f"{me}/attempt/2"), LP.packGraph)) == NEXT_PACK_GRAPH
    assert str(graph.value(URIRef(f"{me}/decision/1"), LP.packGraph)) == PACK_GRAPH
    assert str(graph.value(URIRef(f"{me}/decision/2"), LP.packGraph)) == NEXT_PACK_GRAPH
    # What the learner knows is worked out against the live version, from all they did.
    assert pack_graphs_named(graph, LP.MasteryEstimate) == {NEXT_PACK_GRAPH}
    assert pack_graphs_named(graph, LP.MemoryState) == {NEXT_PACK_GRAPH}
    assert_valid(store, validator, learner_id)

    both = client.get(f"/learners/{learner_id}/profile").json()["mastery"]
    (gradient,) = [m for m in both if m["concept"] == concept("gradient-of-a-curve")]
    assert gradient["probability"] > 0.5  # two right answers, not one


def test_a_question_dropped_from_the_new_version_cannot_be_answered(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    client.post("/events", json=attempt(learner_id, "gradient-transfer"))
    publish_next_version(store, without=URIRef(question("gradient-transfer")))

    response = client.post("/events", json=attempt(learner_id, "gradient-transfer"))
    assert response.status_code == 422
    response = client.post("/events", json=attempt(learner_id, "gradient-recall"))
    assert response.status_code == 200, response.text
    assert_valid(store, validator, learner_id)


def test_a_lesson_is_still_a_lesson_when_its_question_is_dropped_from_the_pack(
    client: TestClient, store: GraphStore, clock: Clock
) -> None:
    """The learner's own record says which topic an answer in a lesson was on.

    So a pack republished without that question does not turn the lesson
    into one that never happened, and the learner is not started on the
    topic afresh.
    """
    learner_id = new_learner(client)
    step = next_step(client, learner_id)
    assert step["activity"] == "learn"
    clock.forward(minutes=2)
    wrong = attempt(
        learner_id, "gradient-transfer", decision_id=step["decision_id"], success=False
    )
    assert client.post("/events", json=wrong).status_code == 200
    publish_next_version(store, without=URIRef(question("gradient-transfer")))

    clock.forward(minutes=2)
    following = next_step(client, learner_id)
    assert following["concept"] == step["concept"]
    assert following["activity"] == "practise", following
    assert (
        "because you have started it and there is more to do on it" in following["why"]
    ), following["why"]


def test_practice_is_not_promised_on_a_topic_left_with_no_questions(
    client: TestClient, store: GraphStore, clock: Clock
) -> None:
    """A republish drops the only question on the topic the learner is on."""
    learner_id = new_learner(client)
    for known in ("gradient-of-a-curve", "first-principles", "power-rule"):
        body = {"kind": "knows_this", "pack": PACK_SLUG, "concept": concept(known)}
        patched = client.patch(f"/learners/{learner_id}/profile", json=body)
        assert patched.status_code == 200, patched.text
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("differentiating-polynomials")
    clock.forward(minutes=2)
    answered = attempt(learner_id, "polynomial-apply", decision_id=step["decision_id"])
    assert client.post("/events", json=answered).status_code == 200
    publish_next_version(store, without=URIRef(question("polynomial-apply")))

    clock.forward(minutes=2)
    following = next_step(client, learner_id)
    assert following["concept"] == step["concept"]
    assert following["activity"] == "practise"
    assert following["question"] is None
    assert "Practice is pitched" not in following["why"], following["why"]
    assert "There is no practice question on it at the moment." in following["why"], (
        following["why"]
    )


def test_reading_a_learner_after_a_republish_changes_nothing(
    client: TestClient, store: GraphStore
) -> None:
    learner_id = new_learner(client)
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    before = set(learner_graph(store, learner_id))
    publish_next_version(store)
    for path in ("profile", f"map?pack={PACK_SLUG}", f"reviews/due?pack={PACK_SLUG}"):
        assert client.get(f"/learners/{learner_id}/{path}").status_code == 200
    assert set(learner_graph(store, learner_id)) == before


# ------------------------------------------------- answers arriving together


def test_answers_arriving_together_are_all_kept(
    client: TestClient, engine: Engine, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    event = schemas.AttemptEvent.model_validate(attempt(learner_id, "gradient-recall"))

    def answer(_: int) -> schemas.EstimatesUpdated:
        return engine.record_event(event)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(answer, range(8)))
    assert sorted(r.attempt_id for r in results) == [
        f"{learner_id}.attempt.{n}" for n in range(1, 9)
    ]
    graph = learner_graph(store, learner_id)
    assert len(set(graph.subjects(RDF.type, LP.Attempt))) == 8
    assert_valid(store, validator, learner_id)


def test_a_learner_deleted_while_an_answer_waits_stays_deleted(
    client: TestClient, engine: Engine, store: GraphStore
) -> None:
    learner_id = new_learner(client)
    event = schemas.AttemptEvent.model_validate(attempt(learner_id, "gradient-recall"))
    engine.delete_learner(learner_id)
    with pytest.raises(Exception, match="no such learner"):
        engine.record_event(event)
    assert len(learner_graph(store, learner_id)) == 0
