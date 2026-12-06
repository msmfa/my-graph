"""The API contract: one group of tests per endpoint in engine-api.md.

Every body carries a ``kind`` tag. After every call that writes, the
learner's graph must still pass all of stage 02's checks.
"""

from __future__ import annotations

import json
import logging
import random
import re
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF

from engine.app import create_app
from engine.config import EngineSettings
from engine.service import Engine
from engine.store import GraphStore
from engine.tests.conftest import (
    BASE,
    FIXTURE_LEARNER,
    PACK,
    PACK_GRAPH,
    PACK_SLUG,
    SOCRATIC,
    WORKED,
    Clock,
)
from engine.validation import Validator

LP = Namespace(BASE + "ontology#")
Json = dict[str, Any]

NEW_LEARNER: Json = {
    "kind": "new_learner",
    "age_band": "Age16to17",
    "interests": ["climbing", "chess"],
    "accommodations": [{"type": "ExtraTime", "set_by": "SetByTeacher"}],
}


def concept(name: str) -> str:
    return f"{PACK}concept/{name}"


def question(name: str) -> str:
    return f"{PACK}question/{name}"


def learner_graph(store: GraphStore, learner_id: str) -> Graph:
    return store.read(f"{BASE}graph/learner/{learner_id}")


def assert_valid(store: GraphStore, validator: Validator, learner_id: str) -> None:
    """The stored graph passes stage 02's shapes and every learner check."""
    assert validator.learner_findings(learner_id, store) == []


def new_learner(client: TestClient, **changes: Any) -> str:
    response = client.post("/learners", json={**NEW_LEARNER, **changes})
    assert response.status_code == 201, response.text
    return response.json()["learner_id"]


def attempt(learner_id: str, name: str, **changes: Any) -> Json:
    return {
        "kind": "attempt",
        "learner_id": learner_id,
        "question": question(name),
        "response": "an answer",
        "success": True,
        "duration_seconds": 40,
        "hints_used": 0,
        **changes,
    }


def next_step(client: TestClient, learner_id: str, session: str = "s1") -> Json:
    response = client.post(
        f"/sessions/{session}/next-step",
        json={"kind": "next_step_request", "learner_id": learner_id, "pack": PACK_SLUG},
    )
    assert response.status_code == 200, response.text
    return response.json()


def is_error(response: Any, status: int, code: str) -> bool:
    body = response.json()
    return (
        response.status_code == status
        and body["kind"] == "error"
        and body["code"] == code
        and bool(body["message"])
    )


# ------------------------------------------------------------ POST /learners


def test_create_learner(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    response = client.post("/learners", json=NEW_LEARNER)
    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "learner_created"
    learner_id = body["learner_id"]
    assert re.fullmatch(r"l_[a-z0-9]{12}", learner_id)

    graph = learner_graph(store, learner_id)
    learner = URIRef(f"{BASE}learner/{learner_id}")
    assert (learner, RDF.type, LP.Learner) in graph
    assert graph.value(learner, LP.ageBand) == LP.Age16to17
    assert {str(o) for o in graph.objects(learner, LP.statedInterest)} == {
        "climbing",
        "chess",
    }
    assert_valid(store, validator, learner_id)


def test_learner_ids_are_made_at_random(client: TestClient) -> None:
    assert len({new_learner(client) for _ in range(5)}) == 5


def test_create_learner_refuses_an_unknown_age_band(client: TestClient) -> None:
    response = client.post("/learners", json={**NEW_LEARNER, "age_band": "Age9to12"})
    assert is_error(response, 422, "invalid")


@pytest.mark.parametrize("kind", [None, "something_else"])
def test_a_body_must_carry_the_right_kind(client: TestClient, kind: str | None) -> None:
    body = {key: value for key, value in NEW_LEARNER.items() if key != "kind"}
    if kind is not None:
        body["kind"] = kind
    assert is_error(client.post("/learners", json=body), 422, "invalid")


# ------------------------------------------------- GET /learners/{id}/profile


def test_profile_shows_the_learner_model_in_plain_terms(client: TestClient) -> None:
    response = client.get(f"/learners/{FIXTURE_LEARNER}/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "profile"
    assert body["learner_id"] == FIXTURE_LEARNER
    assert body["age_band"] == "Age16to17"
    assert sorted(body["interests"]) == ["music production", "skateboarding"]
    assert [a["type"] for a in body["accommodations"]] == ["ShorterSessions"]

    mastery = {m["concept"]: m for m in body["mastery"]}
    assert mastery[concept("gradient-of-a-curve")]["probability"] == pytest.approx(0.97)
    assert mastery[concept("gradient-of-a-curve")]["can_retain"] is True
    assert mastery[concept("gradient-of-a-curve")]["label"]

    memory = {m["concept"]: m for m in body["memory"]}
    assert memory[concept("gradient-of-a-curve")]["stability_days"] == pytest.approx(60)
    assert memory[concept("gradient-of-a-curve")]["next_review_at"].startswith(
        "2026-12-19"
    )

    assert body["corrections"][0]["kind"] == "knows_this"
    assert body["corrections"][0]["statement"] == "I already know this from GCSE."

    whys = body["recent_whys"]
    assert whys and all(w["why"] and w["decision_id"] for w in whys)
    assert [w["decided_at"] for w in whys] == sorted(
        (w["decided_at"] for w in whys), reverse=True
    )


def test_profile_of_an_unknown_learner(client: TestClient) -> None:
    assert is_error(client.get("/learners/l_nobody000000/profile"), 404, "not_found")


# ----------------------------------------------- PATCH /learners/{id}/profile


def test_i_know_this_becomes_evidence(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    response = client.patch(
        f"/learners/{learner_id}/profile",
        json={
            "kind": "knows_this",
            "pack": PACK_SLUG,
            "concept": concept("gradient-of-a-curve"),
            "statement": "We did this last year.",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "profile"
    assert body["corrections"][0]["kind"] == "knows_this"
    mastery = {m["concept"]: m for m in body["mastery"]}
    assert mastery[concept("gradient-of-a-curve")]["probability"] == pytest.approx(0.9)
    assert_valid(store, validator, learner_id)

    # The engine respects it: the next step builds on that concept.
    step = next_step(client, learner_id)
    assert step["concept"] == concept("first-principles")


def test_i_do_not_know_this_lowers_the_estimate(client: TestClient) -> None:
    learner_id = new_learner(client)
    for _ in range(3):
        client.post("/events", json=attempt(learner_id, "gradient-recall"))
    client.patch(
        f"/learners/{learner_id}/profile",
        json={
            "kind": "does_not_know_this",
            "pack": PACK_SLUG,
            "concept": concept("gradient-of-a-curve"),
        },
    )
    profile = client.get(f"/learners/{learner_id}/profile").json()
    mastery = {m["concept"]: m for m in profile["mastery"]}
    assert mastery[concept("gradient-of-a-curve")]["probability"] == pytest.approx(0.2)


def test_a_preference_changes_the_next_decision(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    """The Socratic approach uses interest-based analogies; this learner wants none."""
    learner_id = new_learner(client)
    response = client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "preference", "preference": "no_interest_analogies"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["corrections"][0]["kind"] == "preference"
    assert_valid(store, validator, learner_id)

    for round_number in range(12):
        step = next_step(client, learner_id, session=f"s{round_number}")
        assert step["approach"] == WORKED
        assert SOCRATIC not in step["alternatives"]
        assert "as you asked" in step["why"]


def test_without_that_preference_both_approaches_get_tried(client: TestClient) -> None:
    learner_id = new_learner(client)
    seen = {
        next_step(client, learner_id, session=f"s{n}")["approach"] for n in range(30)
    }
    assert seen == {WORKED, SOCRATIC}


def test_a_correction_must_name_a_concept_of_the_pack(client: TestClient) -> None:
    learner_id = new_learner(client)
    response = client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "knows_this", "pack": PACK_SLUG, "concept": concept("no-such")},
    )
    assert is_error(response, 422, "invalid")


# ----------------------------------------------------- DELETE /learners/{id}


def test_deleting_a_learner_leaves_nothing_of_theirs(
    client: TestClient, store: GraphStore
) -> None:
    learner_id = new_learner(client)
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    next_step(client, learner_id)

    response = client.delete(f"/learners/{learner_id}")
    assert response.status_code == 200
    assert response.json() == {"kind": "learner_deleted", "learner_id": learner_id}

    assert is_error(client.get(f"/learners/{learner_id}/profile"), 404, "not_found")
    for name in store.graphs(BASE):
        text = store.read(name).serialize(format="nt")
        assert learner_id not in name
        assert learner_id not in text
    assert is_error(client.delete(f"/learners/{learner_id}"), 404, "not_found")


def test_deleting_one_learner_leaves_the_others(client: TestClient) -> None:
    learner_id = new_learner(client)
    client.delete(f"/learners/{learner_id}")
    assert client.get(f"/learners/{FIXTURE_LEARNER}/profile").status_code == 200


# ---------------------------------------------------- POST /diagnostic/next


def diagnostic(client: TestClient, learner_id: str) -> Json:
    response = client.post(
        "/diagnostic/next",
        json={
            "kind": "diagnostic_request",
            "learner_id": learner_id,
            "pack": PACK_SLUG,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_diagnostic_asks_a_question_from_the_pack(
    client: TestClient, store: GraphStore
) -> None:
    learner_id = new_learner(client)
    body = diagnostic(client, learner_id)
    assert body["kind"] == "diagnostic_question"
    pack = store.read(PACK_GRAPH)
    assert (URIRef(body["question"]), RDF.type, LP.Question) in pack
    assert (URIRef(body["question"]), LP.assesses, URIRef(body["concept"])) in pack
    assert body["asked_so_far"] == 0
    assert body["why"].endswith(".") and "http" not in body["why"]


def test_diagnostic_ends_with_a_placement(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    """A learner who knows the first four concepts and nothing after."""
    learner_id = new_learner(client)
    known = {
        concept(name)
        for name in (
            "gradient-of-a-curve",
            "first-principles",
            "power-rule",
            "differentiating-polynomials",
        )
    }
    asked: list[str] = []
    while True:
        body = diagnostic(client, learner_id)
        if body["kind"] == "diagnostic_done":
            break
        assert body["question"] not in asked
        asked.append(body["question"])
        assert len(asked) <= 15
        client.post(
            "/events",
            json={
                **attempt(learner_id, "x", success=body["concept"] in known),
                "question": body["question"],
            },
        )
    assert body["questions_asked"] == len(asked) >= 3
    placement = {p["concept"]: p["probability"] for p in body["placement"]}
    assert len(placement) == 8
    assert min(placement[c] for c in known) > max(
        p for c, p in placement.items() if c not in known
    )
    assert body["ready"]
    assert_valid(store, validator, learner_id)
    # Asking again gives the same answer and writes nothing.
    assert diagnostic(client, learner_id)["kind"] == "diagnostic_done"


def test_diagnostic_for_an_unknown_pack(client: TestClient) -> None:
    learner_id = new_learner(client)
    response = client.post(
        "/diagnostic/next",
        json={
            "kind": "diagnostic_request",
            "learner_id": learner_id,
            "pack": "no-such",
        },
    )
    assert is_error(response, 404, "not_found")


# ----------------------------------------------------- GET /learners/{id}/map


def test_map_shows_mastery_and_readiness(client: TestClient) -> None:
    response = client.get(
        f"/learners/{FIXTURE_LEARNER}/map", params={"pack": PACK_SLUG}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "map"
    assert body["pack"] == PACK_SLUG and body["version"] == "0.1.0"
    rows = {row["concept"]: row for row in body["concepts"]}
    assert len(rows) == 8
    first = rows[concept("gradient-of-a-curve")]
    assert first["mastery"] == pytest.approx(0.97)
    assert first["mastered"] is True and first["ready"] is False
    assert first["label"] and first["next_review_at"].startswith("2026-12-19")
    # Not mastered, and its one prerequisite is: ready to learn.
    ready = [row["concept"] for row in body["concepts"] if row["ready"]]
    assert ready and all(not rows[c]["mastered"] for c in ready)
    assert {
        "concept": concept("power-rule"),
        "prerequisite": concept("first-principles"),
    } in (body["requires"])
    assert len(body["requires"]) == 8


def test_map_for_a_new_learner(client: TestClient) -> None:
    learner_id = new_learner(client)
    body = client.get(f"/learners/{learner_id}/map", params={"pack": PACK_SLUG}).json()
    assert [row["concept"] for row in body["concepts"] if row["ready"]] == [
        concept("gradient-of-a-curve")
    ]
    assert all(row["mastery"] is None for row in body["concepts"])


# ------------------------------------------ POST /sessions/{id}/next-step


def test_next_step_is_a_decision_with_its_why(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    step = next_step(client, learner_id, session="monday")
    assert step["kind"] == "decision"
    assert step["session_id"] == "monday"
    assert step["concept"] == concept("gradient-of-a-curve")
    assert step["activity"] == "learn"
    assert step["approach"] in {WORKED, SOCRATIC}
    assert set(step["alternatives"]) == {WORKED, SOCRATIC} - {step["approach"]}
    assert 0 < step["propensity"] <= 1
    assert 1 <= step["target_difficulty"] <= 5
    assert step["question"] is None or step["question"].startswith(PACK + "question/")
    # Plain English: sentences, no addresses, and the concept by its label.
    assert step["why"].endswith(".")
    assert "http" not in step["why"] and "_" not in step["why"]
    assert "gradient of a curve" in step["why"].lower()
    assert_valid(store, validator, learner_id)

    stored = client.get(f"/decisions/{step['decision_id']}").json()
    assert stored["why"] == step["why"]
    assert stored["approach"] == step["approach"]


def test_next_step_carries_on_with_a_concept_until_it_is_secure(
    client: TestClient,
) -> None:
    learner_id = new_learner(client)
    first = next_step(client, learner_id)
    client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=first["decision_id"]),
    )
    second = next_step(client, learner_id)
    assert second["concept"] == first["concept"]
    assert second["activity"] == "practise"
    assert "you have started it and there is more to do on it" in second["why"]


def test_next_step_moves_on_and_asks_for_an_explanation(client: TestClient) -> None:
    """Right answers, unaided and applied, but nothing explained yet."""
    learner_id = new_learner(client)
    step = next_step(client, learner_id)
    for name in ("gradient-recall", "gradient-transfer", "gradient-transfer") * 3:
        client.post(
            "/events", json=attempt(learner_id, name, decision_id=step["decision_id"])
        )
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    assert step["activity"] == "explain"
    assert step["question"] == question("gradient-explain")

    client.post(
        "/events",
        json=attempt(
            learner_id,
            "gradient-explain",
            decision_id=step["decision_id"],
            explanation_score=0.9,
        ),
    )
    step = next_step(client, learner_id)
    assert step["concept"] == concept("first-principles")
    assert step["activity"] == "learn"


def test_next_step_sends_the_learner_to_reviews_when_several_are_due(
    client: TestClient, clock: Clock
) -> None:
    clock.forward(days=120)
    step = next_step(client, FIXTURE_LEARNER)
    assert step["kind"] == "reviews_first"
    assert step["due"] >= 3
    assert step["why"].endswith(".")


def test_next_step_for_an_unknown_learner(client: TestClient) -> None:
    response = client.post(
        "/sessions/s1/next-step",
        json={
            "kind": "next_step_request",
            "learner_id": "l_nobody000000",
            "pack": PACK_SLUG,
        },
    )
    assert is_error(response, 404, "not_found")


# ------------------------------------------------------------- POST /events


def test_an_attempt_updates_the_estimates(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    response = client.post("/events", json=attempt(learner_id, "gradient-recall"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "estimates_updated"
    assert body["attempt_id"] == f"{learner_id}.attempt.1"
    estimates = {e["concept"]: e for e in body["estimates"]}
    # Difficulty 1, right, outside teaching: 0.2 * 0.95 / (0.2 * 0.95 + 0.8 * 0.25)
    assert estimates[concept("gradient-of-a-curve")]["probability"] == pytest.approx(
        0.19 / 0.39, abs=1e-4
    )
    memory = {m["concept"]: m for m in body["memory"]}
    # A first "good" answer: the reference initial stability.
    assert memory[concept("gradient-of-a-curve")]["stability_days"] == pytest.approx(
        2.3065
    )
    assert_valid(store, validator, learner_id)


def test_a_wrong_answer_lowers_prerequisites_too(client: TestClient) -> None:
    learner_id = new_learner(client)
    body = client.post(
        "/events", json=attempt(learner_id, "power-rule-recall", success=False)
    ).json()
    estimates = {e["concept"]: e["probability"] for e in body["estimates"]}
    assert estimates[concept("power-rule")] < 0.2
    assert (
        estimates[concept("power-rule")] < estimates[concept("first-principles")] < 0.2
    )
    assert (
        estimates[concept("first-principles")]
        < estimates[concept("gradient-of-a-curve")]
    )


def test_a_known_wrong_answer_names_its_misconception(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    client.post(
        "/events",
        json=attempt(learner_id, "power-rule-recall", success=False, response="5x^5"),
    )
    graph = learner_graph(store, learner_id)
    recorded = URIRef(f"{BASE}learner/{learner_id}/attempt/1")
    assert graph.value(recorded, LP.errorType) == LP.ConceptualError
    assert graph.value(recorded, LP.showedMisconception) == URIRef(
        PACK + "misconception/power-keeps-power"
    )
    client.post(
        "/events",
        json=attempt(learner_id, "power-rule-recall", success=False, response="17"),
    )
    graph = learner_graph(store, learner_id)
    other = URIRef(f"{BASE}learner/{learner_id}/attempt/2")
    assert graph.value(other, LP.errorType) == LP.Unclassified
    assert_valid(store, validator, learner_id)


def test_later_events_amend_an_attempt(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    attempt_id = client.post(
        "/events", json=attempt(learner_id, "gradient-explain")
    ).json()["attempt_id"]
    for event in (
        {"kind": "self_explanation_grade", "attempt_id": attempt_id, "score": 0.85},
        {"kind": "confidence_rating", "attempt_id": attempt_id, "confidence": 0.4},
        {"kind": "hint", "attempt_id": attempt_id},
    ):
        response = client.post("/events", json=event)
        assert response.status_code == 200, response.text
        assert response.json()["kind"] == "estimates_updated"
        assert response.json()["attempt_id"] == attempt_id
    graph = learner_graph(store, learner_id)
    recorded = URIRef(f"{BASE}learner/{learner_id}/attempt/1")
    assert float(str(graph.value(recorded, LP.explanationScore))) == pytest.approx(0.85)
    assert float(str(graph.value(recorded, LP.confidence))) == pytest.approx(0.4)
    assert int(str(graph.value(recorded, LP.hintsUsed))) == 1
    assert_valid(store, validator, learner_id)


def test_events_are_refused_when_they_do_not_fit(client: TestClient) -> None:
    learner_id = new_learner(client)
    assert is_error(
        client.post("/events", json=attempt(learner_id, "no-such-question")),
        422,
        "invalid",
    )
    assert is_error(
        client.post(
            "/events", json=attempt(learner_id, "gradient-recall", confidence=1.5)
        ),
        422,
        "invalid",
    )
    assert is_error(
        client.post("/events", json=attempt("l_nobody000000", "gradient-recall")),
        404,
        "not_found",
    )
    assert is_error(
        client.post(
            "/events", json={"kind": "hint", "attempt_id": f"{learner_id}.attempt.9"}
        ),
        404,
        "not_found",
    )
    # A decision that is another learner's cannot be named.
    assert is_error(
        client.post(
            "/events",
            json=attempt(
                learner_id,
                "gradient-recall",
                decision_id=f"{FIXTURE_LEARNER}.decision.1",
            ),
        ),
        422,
        "invalid",
    )


# ------------------------------------------- GET /learners/{id}/reviews/due


def test_no_reviews_are_due_before_their_time(client: TestClient, clock: Clock) -> None:
    # The fixture learner's earliest review falls due on 13 November 2026 at 16:06.
    clock.now = datetime(2026, 11, 13, 16, 5, tzinfo=UTC)
    body = client.get(
        f"/learners/{FIXTURE_LEARNER}/reviews/due", params={"pack": PACK_SLUG}
    ).json()
    assert body == {
        "kind": "review_queue",
        "learner_id": FIXTURE_LEARNER,
        "reviews": [],
    }

    clock.forward(minutes=1)
    body = client.get(
        f"/learners/{FIXTURE_LEARNER}/reviews/due", params={"pack": PACK_SLUG}
    ).json()
    assert [review["due_since"] for review in body["reviews"]] == [
        "2026-11-13T16:06:00Z"
    ]


def test_due_reviews_come_interleaved(client: TestClient, clock: Clock) -> None:
    clock.forward(days=120)
    response = client.get(
        f"/learners/{FIXTURE_LEARNER}/reviews/due", params={"pack": PACK_SLUG}
    )
    assert response.status_code == 200, response.text
    reviews = response.json()["reviews"]
    assert len(reviews) >= 3
    for review in reviews:
        assert review["concept"].startswith(PACK + "concept/")
        assert review["question"] is None or review["question"].startswith(PACK)
        assert 0 < review["retrievability"] < 0.9
        assert review["due_since"] < clock.now.isoformat()
    # Interleaved: neighbours come from different topics while both topics have some left.
    topics = [review["topic"] for review in reviews]
    if len(set(topics)) > 1:
        assert topics[0] != topics[1]


def test_a_review_answer_moves_the_next_review_on(
    client: TestClient, clock: Clock
) -> None:
    learner_id = new_learner(client)
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    clock.forward(days=4)
    due = client.get(
        f"/learners/{learner_id}/reviews/due", params={"pack": PACK_SLUG}
    ).json()
    assert [r["concept"] for r in due["reviews"]] == [concept("gradient-of-a-curve")]
    client.post("/events", json=attempt(learner_id, "gradient-recall"))
    due = client.get(
        f"/learners/{learner_id}/reviews/due", params={"pack": PACK_SLUG}
    ).json()
    assert due["reviews"] == []


# ------------------------------------------------------------ POST /rewards


def test_a_delayed_outcome_becomes_the_decisions_reward(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    decision_id = next_step(client, learner_id)["decision_id"]
    response = client.post(
        "/rewards",
        json={
            "kind": "delayed_outcome",
            "decision_id": decision_id,
            "delayed_recall": 1.0,
            "transfer_success": 0.5,
            "hint_use": 0.25,
        },
    )
    assert response.status_code == 200, response.text
    # 0.6 * 1.0 + 0.4 * 0.5 - 0.2 * 0.25
    assert response.json() == {
        "kind": "reward_recorded",
        "decision_id": decision_id,
        "reward": pytest.approx(0.75),
    }
    assert client.get(f"/decisions/{decision_id}").json()["reward"] == pytest.approx(
        0.75
    )
    assert_valid(store, validator, learner_id)

    # A corrected outcome replaces the first one.
    client.post(
        "/rewards",
        json={
            "kind": "delayed_outcome",
            "decision_id": decision_id,
            "delayed_recall": 0.0,
            "transfer_success": 0.0,
            "hint_use": 1.0,
        },
    )
    assert client.get(f"/decisions/{decision_id}").json()["reward"] == pytest.approx(
        -0.2
    )
    assert_valid(store, validator, learner_id)


def test_a_reward_for_an_unknown_decision(client: TestClient) -> None:
    response = client.post(
        "/rewards",
        json={
            "kind": "delayed_outcome",
            "decision_id": f"{FIXTURE_LEARNER}.decision.99",
            "delayed_recall": 1.0,
            "transfer_success": 1.0,
            "hint_use": 0.0,
        },
    )
    assert is_error(response, 404, "not_found")


# ------------------------------------------------------ GET /decisions/{id}


def test_a_decision_record_has_its_alternatives_and_explanation(
    client: TestClient,
) -> None:
    response = client.get(f"/decisions/{FIXTURE_LEARNER}.decision.1")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "kind": "decision_record",
        "decision_id": f"{FIXTURE_LEARNER}.decision.1",
        "learner_id": FIXTURE_LEARNER,
        "concept": concept("first-principles"),
        "approach": WORKED,
        "alternatives": [SOCRATIC],
        "propensity": pytest.approx(0.5),
        "why": (
            "Starting with a worked example, because this is your first new topic "
            "and we do not yet know what suits you."
        ),
        "reward": pytest.approx(0.7),
        "decided_at": "2026-10-01T16:00:00Z",
    }


@pytest.mark.parametrize(
    "decision_id",
    [f"{FIXTURE_LEARNER}.decision.99", "l_nobody000000.decision.1", "nonsense"],
)
def test_an_unknown_decision(client: TestClient, decision_id: str) -> None:
    assert is_error(client.get(f"/decisions/{decision_id}"), 404, "not_found")


# ----------------------------------------------------------- the description


def test_the_openapi_description_lists_every_endpoint(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    expected = {
        ("post", "/learners"),
        ("get", "/learners/{learner_id}/profile"),
        ("patch", "/learners/{learner_id}/profile"),
        ("delete", "/learners/{learner_id}"),
        ("post", "/diagnostic/next"),
        ("get", "/learners/{learner_id}/map"),
        ("post", "/sessions/{session_id}/next-step"),
        ("post", "/events"),
        ("get", "/learners/{learner_id}/reviews/due"),
        ("post", "/rewards"),
        ("get", "/decisions/{decision_id}"),
    }
    found = {(method, path) for path, methods in paths.items() for method in methods}
    assert found == expected


# ------------------------------------------------- times a client may send


@pytest.mark.parametrize(
    "when",
    [
        "9999-12-01T00:00:00Z",
        "2200-01-01T00:00:00Z",
        "2026-12-01T09:06:00Z",  # six minutes ahead of the engine's clock
        "2025-11-29T09:00:00Z",  # more than a year ago
        "0001-01-01T00:30:00+01:00",
        "9999-12-31T23:30:00-01:00",
        "2026-12-01T09:00:00",  # no time zone
    ],
)
def test_an_answer_timed_outside_what_is_possible_is_refused(
    client: TestClient, store: GraphStore, when: str
) -> None:
    learner_id = new_learner(client)
    before = set(learner_graph(store, learner_id))
    response = client.post(
        "/events", json=attempt(learner_id, "gradient-recall", at=when)
    )
    assert is_error(response, 422, "invalid")
    assert set(learner_graph(store, learner_id)) == before
    # The learner is not harmed: the next answer is recorded as usual.
    assert (
        client.post("/events", json=attempt(learner_id, "gradient-recall")).status_code
        == 200
    )


def test_an_answer_may_be_timed_a_little_ahead_or_some_while_ago(
    client: TestClient,
) -> None:
    learner_id = new_learner(client)
    for when in ("2026-12-01T09:04:00Z", "2026-11-20T18:30:00+01:00"):
        response = client.post(
            "/events", json=attempt(learner_id, "gradient-recall", at=when)
        )
        assert response.status_code == 200, response.text


# ------------------------------------------------------- one shape of error


def test_an_unknown_address_and_a_wrong_method_are_errors_of_the_one_shape(
    client: TestClient,
) -> None:
    assert is_error(client.get("/no-such-thing"), 404, "not_found")
    assert is_error(client.put("/learners"), 405, "invalid")


def test_a_fault_inside_the_engine_is_an_error_of_the_one_shape(
    engine: Engine, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Neither the answer nor the log says what went wrong: it may name a learner."""

    def broken(learner_id: str) -> None:
        raise RuntimeError(f"secret about {learner_id} at http://graphdb.internal:7200")

    monkeypatch.setattr(engine, "profile", broken)
    with caplog.at_level(logging.DEBUG), TestClient(create_app(engine)) as client:
        response = client.get(f"/learners/{FIXTURE_LEARNER}/profile")
    assert is_error(response, 500, "internal")
    assert "secret" not in response.text and "graphdb" not in response.text
    # What the engine's side wrote; the test's own client logs the address it asked for.
    logged = "\n".join(
        record.getMessage() + str(record.exc_text or "") + str(record.exc_info or "")
        for record in caplog.records
        if not record.name.startswith("httpx")
    )
    # The log says that something broke, what kind of fault, and where in the code.
    assert "RuntimeError" in logged and "broken" in logged
    for private in ("secret", "graphdb", FIXTURE_LEARNER):
        assert private not in logged


@pytest.mark.parametrize(
    "changes",
    [
        {"response": "x" * 4001},
        {"response": "half a pair \ud83d"},
        {"duration_seconds": 1e308},
        {"duration_seconds": 86401},
        {"hints_used": 1001},
        {"misconception": "m" * 501},
    ],
    ids=[
        "long-response",
        "lone-surrogate",
        "huge-duration",
        "day-long",
        "hints",
        "long-address",
    ],
)
def test_an_answer_too_big_or_unreadable_is_refused_by_field(
    client: TestClient, changes: Json
) -> None:
    learner_id = new_learner(client)
    # Sent as plain text, as a client would send it: half a character goes as an escape.
    body = json.dumps(attempt(learner_id, "gradient-recall", **changes))
    response = client.post(
        "/events", content=body, headers={"Content-Type": "application/json"}
    )
    assert is_error(response, 422, "invalid")
    assert next(iter(changes)) in response.json()["message"]


def test_a_learner_cannot_be_created_with_endless_lists(client: TestClient) -> None:
    many = [f"interest {n}" for n in range(21)]
    assert is_error(
        client.post("/learners", json={**NEW_LEARNER, "interests": many}),
        422,
        "invalid",
    )
    same = [{"type": "ExtraTime", "set_by": "SetByTeacher"}] * 13
    assert is_error(
        client.post("/learners", json={**NEW_LEARNER, "accommodations": same}),
        422,
        "invalid",
    )


@pytest.mark.parametrize(
    "preference",
    [
        "no_interest_analogies",
        "prefers_direct_explanations",
        "prefers_guiding_questions",
        "other",
    ],
)
def test_a_preference_in_the_learners_words_fits_at_its_longest(
    client: TestClient, store: GraphStore, validator: Validator, preference: str
) -> None:
    learner_id = new_learner(client)
    body = {"kind": "preference", "preference": preference, "statement": "w" * 400}
    response = client.patch(f"/learners/{learner_id}/profile", json=body)
    assert response.status_code == 200, response.text
    assert_valid(store, validator, learner_id)
    too_long = {**body, "statement": "w" * 401}
    response = client.patch(f"/learners/{learner_id}/profile", json=too_long)
    assert is_error(response, 422, "invalid")
    assert "statement" in response.json()["message"]


# ------------------------------------------------------ the why is true


def engine_with_seed(
    store: GraphStore, validator: Validator, clock: Clock, seed: int
) -> Engine:
    return Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(seed),
    )


def test_a_new_learners_first_why_claims_nothing_has_worked_yet(
    store: GraphStore, validator: Validator, clock: Clock
) -> None:
    chosen: set[str] = set()
    for seed in range(12):
        engine = engine_with_seed(store, validator, clock, seed)
        with TestClient(create_app(engine)) as client:
            step = next_step(client, new_learner(client, age_band="Age18Plus"))
        chosen.add(step["approach"])
        assert "do not yet know how well it suits you" in step["why"], step["why"]
        assert "worked" not in step["why"], step["why"]
        if step["approach"] == WORKED:
            assert "usual starting point" in step["why"]
        else:
            assert "usual starting point" not in step["why"]
    assert chosen == {WORKED, SOCRATIC}


BAD = {"delayed_recall": 0.0, "transfer_success": 0.0, "hint_use": 1.0}


def test_the_why_never_says_an_approach_worked_when_it_did_not(
    store: GraphStore, validator: Validator, clock: Clock
) -> None:
    """A first lesson, then two more goes at the topic that go badly: each reason is true.

    A first lesson and a later go at the same topic are judged apart, so the
    first of the later goes has nothing to go on, and says so.
    """
    for seed in range(8):
        engine = engine_with_seed(store, validator, clock, seed)
        with TestClient(create_app(engine)) as client:
            learner_id = new_learner(client, age_band="Age18Plus")
            steps: list[Json] = []
            for _ in range(3):
                steps.append(next_step(client, learner_id))
                outcome = {
                    "kind": "delayed_outcome",
                    "decision_id": steps[-1]["decision_id"],
                }
                assert (
                    client.post("/rewards", json={**outcome, **BAD}).status_code == 200
                )
        _, second, third = steps
        assert "worked" not in second["why"], second["why"]
        assert "gone well for you" not in second["why"], second["why"]
        assert "once a topic is under way" in second["why"], second["why"]
        assert "worked" not in third["why"], third["why"]
        if third["approach"] == second["approach"]:
            assert "has not gone well" in third["why"], third["why"]
        else:
            assert (
                "do not yet know how well it suits you once a topic is under way"
                in third["why"]
            ), third["why"]


def test_the_why_says_worked_best_only_of_the_best_of_those_tried(
    client: TestClient,
) -> None:
    learner_id = new_learner(client, age_band="Age18Plus")
    tried: set[str] = set()
    seen_best = False
    for _ in range(40):
        step = next_step(client, learner_id)
        if tried == {WORKED, SOCRATIC}:
            if step["approach"] == SOCRATIC:
                seen_best = True
                assert "has worked best for you so far" in step["why"], step["why"]
            else:
                assert "worked best" not in step["why"], step["why"]
        good = 1.0 if step["approach"] == SOCRATIC else 0.0
        client.post(
            "/rewards",
            json={
                "kind": "delayed_outcome",
                "decision_id": step["decision_id"],
                "delayed_recall": good,
                "transfer_success": good,
                "hint_use": 1.0 - good,
            },
        )
        tried.add(step["approach"])
    assert seen_best


# ------------------------------------------------- text that says nothing


@pytest.mark.parametrize(
    "blank",
    [
        " ",
        "\t\n",
        "\u00a0\u00a0",
        "\u200b",
        "\ufeff",
        "\x00 ",
        "\u3164",
        "\u2800",
        "\u0301",
    ],
    ids=repr,
)
def test_text_that_is_only_spaces_is_refused_by_field(
    client: TestClient, blank: str
) -> None:
    created = client.post("/learners", json={**NEW_LEARNER, "interests": [blank]})
    assert is_error(created, 422, "invalid")
    assert "interests" in created.json()["message"]
    learner_id = new_learner(client)
    for body in (
        {"kind": "preference", "preference": "other", "statement": blank},
        {
            "kind": "knows_this",
            "pack": PACK_SLUG,
            "concept": concept("gradient-of-a-curve"),
            "statement": blank,
        },
    ):
        response = client.patch(f"/learners/{learner_id}/profile", json=body)
        assert is_error(response, 422, "invalid")
        assert "statement" in response.json()["message"]


def test_an_answer_that_took_minus_nought_seconds_took_nought(
    client: TestClient, store: GraphStore, validator: Validator
) -> None:
    learner_id = new_learner(client)
    response = client.post(
        "/events", json=attempt(learner_id, "gradient-recall", duration_seconds=-0.0)
    )
    assert response.status_code == 200, response.text
    assert_valid(store, validator, learner_id)


def test_the_api_description_tells_a_client_the_limits_on_time_and_method(
    client: TestClient,
) -> None:
    described = client.get("/openapi.json").json()
    at = described["components"]["schemas"]["AttemptEvent"]["properties"]["at"]
    for words in ("time zone", "5 minutes", "366 days"):
        assert words in at["description"], at
    for path in described["paths"].values():
        for operation in path.values():
            assert {"404", "405", "422", "500", "503"} <= set(operation["responses"])
