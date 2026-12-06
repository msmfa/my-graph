"""What the endpoint-by-endpoint contract tests do not reach.

Starting beliefs from similar learners, real results replacing stand-ins, a
pack republished part-way through a learner's history, and answers that
arrive at the same moment.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

from engine import schemas
from engine.bandit import Arm
from engine.service import Engine
from engine.store import GraphStore
from engine.tests.conftest import (
    BASE,
    CATALOG_GRAPH,
    PACK,
    PACK_GRAPH,
    PACK_SLUG,
    SOCRATIC,
    WORKED,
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
    """So that no one learner's results can be read off another's starting point."""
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


def test_the_real_result_replaces_the_stand_in(
    client: TestClient, engine: Engine
) -> None:
    learner_id = new_learner(client, **ADULT)
    step = next_step(client, learner_id)
    chosen = step["approach"]
    client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=step["decision_id"]),
    )
    # A right, unaided answer is a stand-in of 1, counted at three tenths.
    before = engine.approach_beliefs(learner_id, "first")[chosen]
    assert before.alpha == pytest.approx(UNINFORMED[chosen].alpha + 0.3)
    assert before.beta == pytest.approx(UNINFORMED[chosen].beta)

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
    after = engine.approach_beliefs(learner_id, "first")[chosen]
    assert after.alpha == pytest.approx(UNINFORMED[chosen].alpha)
    assert after.beta == pytest.approx(UNINFORMED[chosen].beta + 1.0)


def test_first_teaching_and_teaching_again_are_judged_apart(
    client: TestClient, engine: Engine
) -> None:
    learner_id = new_learner(client, **ADULT)
    first = next_step(client, learner_id)
    client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=first["decision_id"]),
    )
    assert same(engine.approach_beliefs(learner_id, "retry"), UNINFORMED)
    assert not same(engine.approach_beliefs(learner_id, "first"), UNINFORMED)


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
