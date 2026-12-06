"""Every sentence of a decision's why is true of the learner it is said to.

The second adversarial review found sentences that were true of most
learners and false of some. Each test here puts a learner in one of those
states and reads what they are told.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from rdflib import Namespace, URIRef

from engine.service import (
    Engine,
    why_reviews_first,
    why_this_approach,
    why_this_concept,
)
from engine.store import GraphStore
from engine.tests.conftest import (
    APPROACHES_GRAPH,
    BASE,
    PACK_SLUG,
    SOCRATIC,
    WORKED,
    Clock,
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
        "Carrying on with X, because you have started it and there is more to do on it."
    )
    back = why_this_concept("X", "back", builds_on_something=True, ready=True)
    # Nothing is said of how secure it looks, nor that it was never finished: a
    # learner can be sent back to a topic they are secure on, or had finished once.
    assert back == (
        "Going back to X, because there is more to do on it and later topics build "
        "on it."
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
    assert "there is more to do on it and later topics build on it" in step["why"]
    assert "answers" not in step["why"], step["why"]

    # Right answers outside any lesson make them secure on it again. It is still
    # unfinished, so the engine still goes back, and must not say it looks insecure.
    for name in ("gradient-recall", "gradient-transfer") * 3:
        client.post("/events", json=attempt(learner_id, name))
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    assert "secure" not in step["why"], step["why"]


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
    assert "You are still at the teaching step on it" in second["why"], second["why"]
    assert "not answered" not in second["why"]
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
    assert "it is the only approach left once the rest are left out" in step["why"]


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
        assert "the only approach left once the rest are left out" in step["why"]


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


def test_when_one_wish_gives_way_the_wishes_that_can_be_kept_are_kept(
    client: TestClient, store: GraphStore
) -> None:
    """Shorter sessions leaves only the Socratic approach, which uses analogies.

    The wish for no analogies has to give way. The wish for guiding questions
    is met by the Socratic approach, so it must not be said to be set aside.
    """
    approaches = store.read(APPROACHES_GRAPH)
    approaches.set((URIRef(WORKED), LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)
    learner_id = new_learner(
        client,
        age_band="Age18Plus",
        accommodations=[{"type": "ShorterSessions", "set_by": "SetByLearner"}],
    )
    prefer(client, learner_id, "no_interest_analogies")
    prefer(client, learner_id, "prefers_guiding_questions")
    step = next_step(client, learner_id)
    why = step["why"]
    assert step["approach"] == SOCRATIC
    assert (
        "No approach fits everything on your profile, so leaving out analogies "
        "from your interests is set aside for now." in why
    ), why
    assert "guiding questions is set aside" not in why, why
    assert (
        "Approaches that explain everything outright are left out, as you asked." in why
    )
    assert "long sessions are left out" in why
    assert "analogies from your interests are left out" not in why, why
    assert why.count("No approach fits") == 1


def test_two_wishes_that_give_way_are_named_in_one_sentence(
    client: TestClient, store: GraphStore
) -> None:
    approaches = store.read(APPROACHES_GRAPH)
    approaches.set((URIRef(WORKED), LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)
    learner_id = new_learner(
        client,
        age_band="Age18Plus",
        accommodations=[{"type": "ShorterSessions", "set_by": "SetByTeacher"}],
    )
    prefer(client, learner_id, "no_interest_analogies")
    prefer(client, learner_id, "prefers_direct_explanations")
    step = next_step(client, learner_id)
    assert step["approach"] == SOCRATIC
    assert (
        "No approach fits everything on your profile, so leaving out analogies "
        "from your interests and your preference for direct explanations are set "
        "aside for now." in step["why"]
    ), step["why"]
    assert step["why"].count("No approach fits") == 1


# ------------------------------------------------------ why this approach

A, B = "approach/a", "approach/b"
NOTHING: dict[str, float] = {}


def because(chosen: str = A, **changes: object) -> str:
    known: dict[str, object] = {
        "allowed": 2,
        "left_out": False,
        "went": NOTHING,
        "theirs": NOTHING,
        "context": "first",
        "usual": False,
    }
    return why_this_approach(chosen, **{**known, **changes})  # type: ignore[arg-type]


def test_the_only_approach_is_said_to_be_the_only_one() -> None:
    assert because(allowed=1, left_out=True) == (
        "it is the only approach left once the rest are left out"
    )
    assert because(allowed=1) == "it is the only approach there is for now"


def test_best_is_said_only_of_an_approach_clearly_ahead_that_has_gone_well() -> None:
    assert because(went={A: 0.8, B: 0.4}) == (
        "of the approaches tried with you, it has worked best for you so far"
    )
    assert because(went={A: 0.4, B: 0.8}) == (
        "we are checking it once more against the approach that has gone better for you"
    )


def test_level_results_are_not_called_better_or_best() -> None:
    """Two approaches whose results are the same but for rounding in the sums."""
    level = {A: 0.1, B: 0.09999999999999999}
    for chosen in (A, B):
        said = because(chosen, went=level)
        assert "best" not in said and "better" not in said, said
        assert said == (
            "none of the approaches tried with you has gone well yet, and one more "
            "try of this one will help tell them apart"
        )
    good = {A: 0.8, B: 0.8 + 1e-12}
    for chosen in (A, B):
        assert because(chosen, went=good) == (
            "it has gone as well for you as any approach tried so far"
        )


def test_level_with_an_approach_that_went_well_is_not_called_none_went_well() -> None:
    """One just under the line and one on it: level, and one of them went well."""
    for chosen in (A, B):
        assert because(chosen, went={A: 0.49, B: 0.5}) == (
            "it has gone as well for you as any approach tried so far"
        )


def test_ahead_but_poorly_is_not_called_worked_best() -> None:
    said = because(went={A: 0.3, B: 0.1})
    assert "worked" not in said
    assert said == (
        "none of the approaches tried with you has gone well yet, and this one "
        "has gone least badly"
    )


def test_one_approach_tried_is_judged_on_its_own() -> None:
    assert because(went={A: 0.5}) == "it has gone well for you so far"
    assert because(went={A: 0.49}) == (
        "it has not gone well so far, and one more try will show whether that was chance"
    )
    assert because(B, went={A: 0.9}) == (
        "we are finding out whether it suits you better than what has been tried so far"
    )


def test_learners_like_you_are_named_only_when_it_went_well_for_them() -> None:
    well = "it has worked well for learners like you"
    assert because(theirs={A: 0.7, B: 0.6}) == well
    # Said of any approach that went well for them, the best or not: it is true of both.
    assert because(theirs={A: 0.6, B: 0.9}) == well
    not_known = "we do not yet know what suits you at the start of a topic"
    assert because(theirs={A: 0.4}) == (
        f"{not_known}, and trying this one will help us find out"
    )
    assert because(theirs={B: 0.9}) == (
        f"{not_known}, and trying this one will help us find out"
    )
    assert because(usual=True) == f"{not_known}, and this is our usual starting point"
    assert because(context="later") == (
        "we do not yet know what suits you once a topic is under way, and trying "
        "this one will help us find out"
    )


def test_a_learner_who_struggles_the_same_with_everything_is_not_told_of_a_best(
    client: TestClient,
) -> None:
    """Every explanation graded 0.1, whatever the approach: the results are level."""
    learner_id = new_learner(client, age_band="Age18Plus")
    for _ in range(30):
        step = next_step(client, learner_id)
        assert "worked best" not in step["why"], step["why"]
        assert "gone better for you" not in step["why"], step["why"]
        client.post(
            "/events",
            json=attempt(
                learner_id,
                "gradient-explain",
                decision_id=step["decision_id"],
                success=False,
                explanation_score=0.1,
            ),
        )


# ------------------------------------------------- the rest of what is said


def test_practice_is_not_promised_to_come_out_at_three_in_four(
    client: TestClient,
) -> None:
    """At a low belief no question is easy enough; say what is aimed at, not what will be."""
    learner_id = new_learner(client)
    first = next_step(client, learner_id)
    client.post(
        "/events",
        json=attempt(learner_id, "gradient-recall", decision_id=first["decision_id"]),
    )
    second = next_step(client, learner_id)
    assert second["activity"] == "practise"
    assert "so that you get about three in four right" not in second["why"]
    assert (
        "Practice is pitched as near as we can to three in four right." in second["why"]
    ), second["why"]


def test_reviews_are_promised_only_to_a_learner_who_has_some(
    client: TestClient,
) -> None:
    """Saying "I know this" of every topic finishes the pack and schedules no review."""
    claimed = new_learner(client)
    answered = new_learner(client)
    client.post("/events", json=attempt(answered, "gradient-recall"))
    topics = client.get(f"/learners/{claimed}/map", params={"pack": PACK_SLUG}).json()
    for learner_id in (claimed, answered):
        for topic in topics["concepts"]:
            response = client.patch(
                f"/learners/{learner_id}/profile",
                json={
                    "kind": "knows_this",
                    "pack": PACK_SLUG,
                    "concept": topic["concept"],
                },
            )
            assert response.status_code == 200, response.text
    done = next_step(client, claimed)
    assert done["kind"] == "pack_complete"
    assert done["why"] == "You have finished every topic in this pack."
    also_done = next_step(client, answered)
    assert also_done["kind"] == "pack_complete"
    # Only the one topic they answered on has reviews, so "them" would say too much.
    assert also_done["why"] == (
        "You have finished every topic in this pack. Reviews will keep the topics "
        "you have practised fresh."
    )


def test_a_learner_sent_back_to_a_topic_they_had_left_is_told_so(
    client: TestClient, clock: Clock
) -> None:
    """They finish the first topic, move on, and get the next one wrong.

    Belief in the first topic falls with it, and the engine sends them back.
    That is a going back, not a carrying on; once they are answering on the
    first topic again, the next step there is a carrying on.
    """
    learner_id = new_learner(client)

    def answer(name: str, step: dict[str, str], **changes: object) -> None:
        clock.forward(minutes=2)
        body = attempt(learner_id, name, decision_id=step["decision_id"], **changes)
        assert client.post("/events", json=body).status_code == 200

    def following() -> dict[str, str]:
        clock.forward(minutes=2)
        return next_step(client, learner_id)

    step = following()
    answer("gradient-recall", step)
    answer("gradient-transfer", step)
    step = following()
    answer("gradient-explain", step, explanation_score=0.9)
    step = following()
    assert step["concept"] == concept("first-principles")
    for _ in range(6):
        answer("first-principles-recall", step, success=False)
        step = following()
        if step["concept"] == concept("gradient-of-a-curve"):
            break
    assert step["concept"] == concept("gradient-of-a-curve"), "never sent back"
    assert "Going back to" in step["why"], step["why"]
    assert "Carrying on" not in step["why"], step["why"]

    answer("gradient-recall", step)
    step = following()
    if step["concept"] == concept("gradient-of-a-curve"):
        assert "Carrying on with" in step["why"], step["why"]
        assert "Going back" not in step["why"], step["why"]


def test_not_knowing_what_suits_is_said_only_of_the_part_of_a_topic_it_is_true_of(
    client: TestClient, clock: Clock
) -> None:
    """Something is known of a learner's later steps before anything of their first.

    So "we do not yet know what suits you" on its own would be untrue at the
    start of the second topic, and would be followed at once by "it has gone
    well for you so far".
    """
    learner_id = new_learner(client, age_band="Age18Plus")
    whys: list[str] = []
    for _ in range(12):
        clock.forward(minutes=2)
        step = next_step(client, learner_id)
        whys.append(step["why"])
        asked = step["question"]
        name = asked.rsplit("/", 1)[-1] if asked else "gradient-recall"
        clock.forward(minutes=2)
        body = attempt(
            learner_id, name, decision_id=step["decision_id"], explanation_score=0.9
        )
        client.post("/events", json=body)
    unknown = [why for why in whys if "do not yet know what suits you" in why]
    assert unknown, whys
    for why in unknown:
        assert (
            "do not yet know what suits you at the start of a topic" in why
            or "do not yet know what suits you once a topic is under way" in why
        ), why


def test_a_setting_that_no_approach_can_meet_is_set_aside_in_good_english(
    client: TestClient, store: GraphStore
) -> None:
    approaches = store.read(APPROACHES_GRAPH)
    for approach in (WORKED, SOCRATIC):
        approaches.set((URIRef(approach), LP.sessionLength, LP.LongSession))
    store.write(APPROACHES_GRAPH, approaches)
    learner_id = new_learner(
        client,
        age_band="Age18Plus",
        accommodations=[{"type": "ShorterSessions", "set_by": "SetByTeacher"}],
    )
    why = next_step(client, learner_id)["why"]
    assert (
        "No approach fits everything on your profile, so the setting for shorter "
        "sessions is set aside for now." in why
    ), why


def test_a_learner_reads_their_own_words_as_their_own(client: TestClient) -> None:
    learner_id = new_learner(client)
    body = {
        "kind": "preference",
        "preference": "prefers_direct_explanations",
        "statement": "Just tell me.",
    }
    profile = client.patch(f"/learners/{learner_id}/profile", json=body).json()
    said = profile["corrections"][0]["statement"]
    assert "In my own words: Just tell me." in said, said
    assert "their" not in said


def test_reviews_first_reads_as_english_for_one_topic_or_many() -> None:
    assert why_reviews_first(3) == (
        "3 topics are due for review, and going over them before they fade comes first."
    )
    assert why_reviews_first(1) == (
        "1 topic is due for review, and going over it before it fades comes first."
    )
