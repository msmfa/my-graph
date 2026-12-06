"""Every sentence of a decision's why is true of the learner it is said to.

The second adversarial review found sentences that were true of most
learners and false of some. Each test here puts a learner in one of those
states and reads what they are told.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from rdflib import Namespace, URIRef

from engine.service import Engine, why_this_concept
from engine.store import GraphStore
from engine.tests.conftest import (
    APPROACHES_GRAPH,
    BASE,
    PACK_SLUG,
    SOCRATIC,
    WORKED,
)
from engine.tests.test_api import attempt, concept, new_learner, next_step

LP = Namespace(BASE + "ontology#")


def prefer(client: TestClient, learner_id: str, preference: str) -> None:
    response = client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "preference", "preference": preference},
    )
    assert response.status_code == 200, response.text


# ---------------------------------------------------- why this concept


def test_why_this_concept_says_only_what_is_so() -> None:
    carrying = why_this_concept("X", "carry_on", builds_on_something=True, ready=True)
    assert carrying == (
        "Carrying on with X, because you have started it and it is not finished yet."
    )
    back = why_this_concept("X", "back", builds_on_something=True, ready=True)
    assert back == (
        "Going back to X, because it does not look secure and later topics build on it."
    )
    following = why_this_concept("X", "new", builds_on_something=True, ready=True)
    assert following == (
        "Next is X, because you are secure on everything it builds on."
    )
    # Chosen though something it builds on is not secure: do not say that it is.
    early = why_this_concept("X", "new", builds_on_something=True, ready=False)
    assert "secure on everything" not in early
    assert (
        early == "Next is X, because it is the earliest topic that is not yet secure."
    )
    start = why_this_concept("X", "new", builds_on_something=False, ready=True)
    assert start == (
        "Starting with X, because nothing else in this subject comes before it."
    )


def test_a_learner_who_can_do_it_is_not_told_it_is_not_secure(
    client: TestClient,
) -> None:
    """Right answers, unaided and applied: belief is high, only explaining is left."""
    learner_id = new_learner(client)
    step = next_step(client, learner_id)
    for name in ("gradient-recall", "gradient-transfer", "gradient-transfer") * 3:
        client.post(
            "/events", json=attempt(learner_id, name, decision_id=step["decision_id"])
        )
    step = next_step(client, learner_id)
    assert step["activity"] == "explain"
    assert "not secure" not in step["why"], step["why"]
    assert "Carrying on with" in step["why"]
    assert "explain why it works" in step["why"]


def test_a_learner_who_said_they_do_not_know_it_is_not_told_it_was_their_answers(
    client: TestClient,
) -> None:
    """They said they knew it, moved on, then said they did not: no answer was involved."""
    learner_id = new_learner(client)
    gradient = {"pack": PACK_SLUG, "concept": concept("gradient-of-a-curve")}
    profile = f"/learners/{learner_id}/profile"
    assert client.patch(profile, json={"kind": "knows_this", **gradient}).is_success
    step = next_step(client, learner_id)
    assert step["concept"] == concept("first-principles")
    client.post(
        "/events",
        json=attempt(
            learner_id, "first-principles-recall", decision_id=step["decision_id"]
        ),
    )
    changed = client.patch(profile, json={"kind": "does_not_know_this", **gradient})
    assert changed.is_success, changed.text
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    assert "Going back to" in step["why"], step["why"]
    assert "does not look secure and later topics build on it" in step["why"]
    assert "answers" not in step["why"], step["why"]


# ------------------------------------------------- first and later steps


def test_a_second_step_on_a_topic_is_not_called_new_or_a_coming_back(
    client: TestClient,
) -> None:
    """Asked twice for a next step with no answer in between."""
    learner_id = new_learner(client, age_band="Age18Plus")
    first = next_step(client, learner_id)
    assert "You have not had a lesson on it yet" in first["why"], first["why"]
    second = next_step(client, learner_id)
    assert second["concept"] == first["concept"]
    assert "new to you" not in second["why"], second["why"]
    assert "come back" not in second["why"], second["why"]
    assert "You have not answered anything in a lesson on it yet" in second["why"]
    assert "once a topic is under way" in second["why"], second["why"]


# ------------------------------------------------ what was left out, and why


def test_what_a_teacher_set_is_not_said_to_be_what_the_learner_asked(
    client: TestClient, store: GraphStore
) -> None:
    approaches = store.read(APPROACHES_GRAPH)
    long_one = URIRef(f"{BASE}approach/long-project")
    for predicate, value in approaches.predicate_objects(URIRef(WORKED)):
        approaches.add((long_one, predicate, value))
    approaches.set((long_one, LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)
    learner_id = new_learner(
        client,
        age_band="Age18Plus",
        accommodations=[{"type": "ShorterSessions", "set_by": "SetByTeacher"}],
    )
    why = next_step(client, learner_id)["why"]
    assert "as you asked" not in why, why
    assert (
        "Approaches that need long sessions are left out, because shorter "
        "sessions are set on your profile." in why
    ), why


def test_the_one_approach_left_is_said_to_be_what_is_left_not_a_preference(
    client: TestClient, store: GraphStore
) -> None:
    approaches = store.read(APPROACHES_GRAPH)
    approaches.set((URIRef(WORKED), LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)
    learner_id = new_learner(
        client,
        age_band="Age18Plus",
        accommodations=[{"type": "ShorterSessions", "set_by": "SetByParent"}],
    )
    step = next_step(client, learner_id)
    assert step["approach"] == SOCRATIC
    assert "preferences" not in step["why"], step["why"]
    assert "it is the only approach left once the others are left out" in step["why"]


def test_the_only_approach_there_is_is_said_to_be_the_only_one(
    client: TestClient, store: GraphStore
) -> None:
    approaches = store.read(APPROACHES_GRAPH)
    approaches.remove((URIRef(SOCRATIC), None, None))
    approaches.remove((None, None, URIRef(SOCRATIC)))
    store.write(APPROACHES_GRAPH, approaches)
    step = next_step(client, new_learner(client, age_band="Age18Plus"))
    assert step["approach"] == WORKED
    assert step["alternatives"] == []
    assert "preferences" not in step["why"] and "profile" not in step["why"]
    assert "it is the only approach there is for now" in step["why"], step["why"]


# --------------------------------- when nothing fits everything on the profile


def test_when_no_approach_fits_everything_the_weaker_wish_gives_way_and_is_named(
    client: TestClient, engine: Engine
) -> None:
    """No analogies rules out the Socratic approach; guiding questions rules out the other.

    "Leave this out" outranks "I would rather": the learner gets no analogies,
    and is told that their wish for guiding questions could not be met.
    """
    learner_id = new_learner(client, age_band="Age18Plus")
    prefer(client, learner_id, "no_interest_analogies")
    prefer(client, learner_id, "prefers_guiding_questions")
    assert set(engine.approach_beliefs(learner_id)) == {WORKED}
    for _ in range(6):
        step = next_step(client, learner_id)
        assert step["approach"] == WORKED
        assert SOCRATIC not in step["alternatives"]
        assert (
            "No approach fits everything on your profile, so your preference for "
            "guiding questions is set aside for now." in step["why"]
        ), step["why"]
        assert (
            "Approaches that use analogies from your interests are left out, "
            "as you asked." in step["why"]
        ), step["why"]
        # Not "fits your profile": one thing on the profile had to give way.
        assert "fits" not in step["why"].split("No approach fits")[0], step["why"]
        assert "the only approach left once the others are left out" in step["why"]


@pytest.mark.parametrize("setter", ["SetByLearner", "SetByTeacher"])
def test_an_accommodation_outranks_a_preference(
    client: TestClient, store: GraphStore, setter: str
) -> None:
    """Shorter sessions rules out the worked approach here; direct explanations the other."""
    approaches = store.read(APPROACHES_GRAPH)
    approaches.set((URIRef(WORKED), LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)
    learner_id = new_learner(
        client,
        age_band="Age18Plus",
        accommodations=[{"type": "ShorterSessions", "set_by": setter}],
    )
    prefer(client, learner_id, "prefers_direct_explanations")
    step = next_step(client, learner_id)
    assert step["approach"] == SOCRATIC
    assert (
        "your preference for direct explanations is set aside for now" in step["why"]
    ), step["why"]
    assert "long sessions are left out" in step["why"]
