"""Every sentence of a decision's why is true of the learner it is said to.

The second adversarial review found sentences that were true of most
learners and false of some. Each test here puts a learner in one of those
states and reads what they are told.
"""

from __future__ import annotations

from datetime import timedelta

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
    # Nothing is said of what the learner was doing just before. The engine
    # does not keep every step it gives ("reviews first" and "you have finished"
    # leave no record), so "carrying on" and "returning" are not its to say.
    more = why_this_concept("X", "more", builds_on_something=True, ready=True)
    assert more == (
        "Next is X, because you have started it and there is more to do on it."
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
    assert "because you have started it and there is more to do on it" in step["why"]
    assert "explain why it works" in step["why"]


def test_a_learner_who_said_they_do_not_know_it_is_not_told_it_was_their_answers(
    client: TestClient, clock: Clock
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

    # Right answers outside any lesson make them secure on it again, and the
    # engine takes them on to the topic they had been on.
    for name in ("gradient-recall", "gradient-transfer") * 3:
        clock.forward(minutes=2)
        client.post("/events", json=attempt(learner_id, name))
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("first-principles")
    assert (
        "Next is" in step["why"]
        and "because you have started it and there is more to do on it" in step["why"]
    ), step["why"]
    assert "Going back" not in step["why"], step["why"]
    assert "not secure" not in step["why"], step["why"]
    assert "not yet secure" not in step["why"], step["why"]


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
    # Only what is known whatever has happened since: a pack republished
    # without a question hides the answers given to it, so nothing is said
    # of what the learner has or has not answered.
    assert "You are not yet secure on it, so this step teaches it." in second["why"]
    assert "not answered" not in second["why"]
    assert "teaching step" not in second["why"]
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
        "at the start of a topic it has worked best for you so far"
    )
    assert because(went={A: 0.4, B: 0.8}) == (
        "we are checking it once more against an approach that has gone better "
        "for you at the start of a topic"
    )


def test_level_results_are_not_called_better_or_best() -> None:
    """Two approaches whose results are the same but for rounding in the sums."""
    level = {A: 0.1, B: 0.09999999999999999}
    for chosen in (A, B):
        said = because(chosen, went=level)
        assert "best" not in said and "better" not in said, said
        assert said == (
            "at the start of a topic no approach has gone well for you yet, and "
            "one more try of this one will help tell them apart"
        )
    good = {A: 0.8, B: 0.8 + 1e-12}
    for chosen in (A, B):
        assert because(chosen, went=good) == (
            "at the start of a topic it has gone as well for you so far as any approach"
        )


def test_level_with_an_approach_that_went_well_is_not_called_none_went_well() -> None:
    """One just under the line and one on it: level, and one of them went well."""
    for chosen in (A, B):
        assert because(chosen, went={A: 0.49, B: 0.5}) == (
            "at the start of a topic it has gone as well for you so far as any approach"
        )


def test_ahead_but_poorly_is_not_called_worked_best() -> None:
    said = because(went={A: 0.3, B: 0.1})
    assert "worked" not in said
    assert said == (
        "at the start of a topic no approach has gone well for you yet, and this "
        "one has gone least badly"
    )


def test_one_approach_tried_is_judged_on_its_own() -> None:
    assert because(went={A: 0.5}) == (
        "it has gone well for you so far at the start of a topic"
    )
    assert because(went={A: 0.49}) == (
        "it has not gone well for you so far at the start of a topic, and one more "
        "try will show whether that was chance"
    )


def test_of_an_approach_with_no_results_only_that_is_said() -> None:
    """Nothing is claimed about the other approaches, tried or left out.

    Others may have results, and one left out by the profile may have gone
    well: "we do not yet know what suits you" would be untrue of both.
    """
    not_known = "we do not yet know how well it suits you at the start of a topic"
    for known in (
        {},
        {"went": {A: 0.9}},
        {"went": {A: 0.1}},
        {"allowed": 2, "left_out": True},
        {"allowed": 2, "left_out": True, "went": {A: 0.9}},
        {"theirs": {B: 0.4}},
        {"theirs": {A: 0.9}},
    ):
        assert because(B, **known) == (
            f"{not_known}, and trying it will help us find out"
        ), known
        assert because(B, usual=True, **known) == (
            f"{not_known}, and it is our usual starting point"
        ), known
    assert because(B, context="later") == (
        "we do not yet know how well it suits you once a topic is under way, and "
        "trying it will help us find out"
    )


WHERE = {"first": "at the start of a topic", "later": "once a topic is under way"}


@pytest.mark.parametrize(
    "known",
    [
        {"went": {A: 0.8, B: 0.4}},
        {"went": {A: 0.4, B: 0.8}},
        {"went": {A: 0.1, B: 0.1}},
        {"went": {A: 0.8, B: 0.8}},
        {"went": {A: 0.3, B: 0.1}},
        {"went": {A: 0.5}},
        {"went": {A: 0.49}},
        {"went": {B: 0.9}},
        {"theirs": {A: 0.7}},
        {},
        {"usual": True},
    ],
)
@pytest.mark.parametrize("context", ["first", "later"])
def test_what_is_said_of_results_names_the_part_of_a_topic_they_come_from(
    known: dict[str, object], context: str
) -> None:
    """Results are judged apart for the first step on a topic and the later ones.

    A sentence about how approaches have gone that left that out would read
    as the learner's whole record, and could be untrue of it: poor first
    steps and excellent later ones are both "what has been tried".
    """
    said = because(A, context=context, **known)
    other = WHERE["later" if context == "first" else "first"]
    assert WHERE[context] in said, said
    assert other not in said, said


def test_an_approach_left_out_is_not_counted_among_those_it_is_best_of() -> None:
    """With three approaches, the one that went best can be the one left out.

    What went is then known only of the approaches that can still be used,
    so "best" or "no approach" on its own would claim too much.
    """

    def said(**known: object) -> str:
        return because(A, allowed=2, left_out=True, **known)

    assert said(went={A: 0.8, B: 0.4}) == (
        "at the start of a topic it has worked best for you so far, out of the "
        "approaches we can still use"
    )
    assert said(went={A: 0.8, B: 0.8}) == (
        "at the start of a topic it has gone as well for you so far as any "
        "approach we can still use"
    )
    assert said(went={A: 0.3, B: 0.1}) == (
        "at the start of a topic no approach we can still use has gone well for "
        "you yet, and this one has gone least badly"
    )
    assert said(went={A: 0.1, B: 0.1}) == (
        "at the start of a topic no approach we can still use has gone well for "
        "you yet, and one more try of this one will help tell them apart"
    )


def test_learners_like_you_are_named_only_when_it_went_well_for_them() -> None:
    well = "it has worked well at the start of a topic for learners like you"
    assert because(theirs={A: 0.7, B: 0.6}) == well
    # Said of any approach that went well for them, the best or not: it is true of both.
    assert because(theirs={A: 0.6, B: 0.9}) == well
    assert "learners like you" not in because(theirs={A: 0.4})
    assert "learners like you" not in because(theirs={B: 0.9})
    # The learner's own results on this approach come before anyone else's.
    assert "learners like you" not in because(went={A: 0.2}, theirs={A: 0.9})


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
    That is a going back. Once they are answering on the first topic again,
    the next step there is no longer one: nothing has been taught since.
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

    # Still not right on it: the next step is the same topic. A topic that
    # builds on it was taught earlier, but not since they were last on it.
    answer("gradient-recall", step, success=False)
    step = following()
    assert step["concept"] == concept("gradient-of-a-curve")
    assert "because you have started it and there is more to do on it" in step["why"], (
        step["why"]
    )
    assert "Going back" not in step["why"], step["why"]

    # Right again, and the engine takes them on to the topic they had been
    # on. Nothing taught since builds on that one: not a going back either.
    for _ in range(6):
        answer("gradient-recall", step)
        step = following()
        if step["concept"] != concept("gradient-of-a-curve"):
            break
    assert step["concept"] == concept("first-principles"), step
    assert "because you have started it and there is more to do on it" in step["why"], (
        step["why"]
    )
    assert "Going back" not in step["why"], step["why"]


def test_a_learner_back_on_a_topic_after_one_that_does_not_build_on_it_is_told_so(
    client: TestClient, clock: Clock
) -> None:
    """They finish one topic, then another that does not build on it.

    A wrong answer in a review then reopens the first. They had been through
    a whole other topic since, so "carrying on" is untrue; and nothing taught
    since builds on it, so "later topics build on it" is not the reason.
    """
    learner_id = new_learner(client)
    for known in (
        "gradient-of-a-curve",
        "first-principles",
        "power-rule",
        "differentiating-polynomials",
    ):
        body = {"kind": "knows_this", "pack": PACK_SLUG, "concept": concept(known)}
        patched = client.patch(f"/learners/{learner_id}/profile", json=body)
        assert patched.status_code == 200, patched.text

    def following() -> dict[str, str]:
        clock.forward(minutes=2)
        return next_step(client, learner_id)

    step = following()
    for topic, question in (
        ("rational-powers", "rational-powers-apply"),
        ("stationary-points", "stationary-apply"),
    ):
        assert step["concept"] == concept(topic), step
        for _ in range(8):
            clock.forward(minutes=2)
            body = attempt(
                learner_id,
                question,
                decision_id=step["decision_id"],
                explanation_score=0.9,
            )
            assert client.post("/events", json=body).status_code == 200
            step = following()
            if step["concept"] != concept(topic):
                break
    assert step["concept"] not in (
        concept("rational-powers"),
        concept("stationary-points"),
    ), "the two topics were never finished"

    clock.forward(minutes=2)
    wrong = attempt(learner_id, "rational-powers-apply", success=False)
    assert client.post("/events", json=wrong).status_code == 200
    step = following()
    assert step["concept"] == concept("rational-powers"), step
    assert (
        "Next is" in step["why"]
        and "because you have started it and there is more to do on it" in step["why"]
    ), step["why"]
    assert "Carrying on" not in step["why"], step["why"]
    assert "later topics build on it" not in step["why"], step["why"]


def knows(client: TestClient, learner_id: str, *names: str) -> None:
    for name in names:
        body = {"kind": "knows_this", "pack": PACK_SLUG, "concept": concept(name)}
        patched = client.patch(f"/learners/{learner_id}/profile", json=body)
        assert patched.status_code == 200, patched.text


def test_a_learner_told_they_had_finished_is_not_told_they_are_carrying_on(
    client: TestClient, clock: Clock
) -> None:
    """They finish the last topic and are told the pack is done.

    Days later a wrong answer in a review reopens that topic. The last step
    the engine recorded was on it, but the learner was told in between that
    they had finished: "you have finished" leaves no record, so the engine
    cannot claim to know what came just before.
    """
    learner_id = new_learner(client)
    knows(
        client,
        learner_id,
        "gradient-of-a-curve",
        "first-principles",
        "power-rule",
        "differentiating-polynomials",
        "rational-powers",
        "stationary-points",
        "tangents-and-normals",
    )
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    for _ in range(10):
        if step["kind"] != "decision":
            break
        assert step["concept"] == concept("nature-of-stationary-points")
        clock.forward(minutes=2)
        body = attempt(
            learner_id,
            "nature-explain",
            decision_id=step["decision_id"],
            explanation_score=0.9,
        )
        assert client.post("/events", json=body).status_code == 200
        clock.forward(minutes=2)
        step = next_step(client, learner_id)
    assert step["kind"] == "pack_complete", step

    clock.forward(days=10)
    wrong = attempt(learner_id, "nature-explain", success=False)
    assert client.post("/events", json=wrong).status_code == 200
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("nature-of-stationary-points"), step
    assert "Carrying on" not in step["why"], step["why"]
    assert (
        "Next is" in step["why"]
        and "because you have started it and there is more to do on it" in step["why"]
    ), step["why"]


def test_a_topic_answered_on_in_another_topics_lesson_is_not_called_started(
    client: TestClient, clock: Clock
) -> None:
    """In a lesson on one topic the learner also answers a question on the next.

    They have never been given a step on that next topic, so when its turn
    comes it is not one they "have started", and the approach is rightly
    said to be untried "at the start of a topic".
    """
    learner_id = new_learner(client)
    knows(client, learner_id, "gradient-of-a-curve", "first-principles")
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("power-rule")
    for name in (
        "power-rule-recall",
        "power-rule-transfer",
        "power-rule-recall",
        "rational-powers-apply",
    ):
        clock.forward(minutes=2)
        body = attempt(learner_id, name, decision_id=step["decision_id"])
        assert client.post("/events", json=body).status_code == 200
    for _ in range(8):
        clock.forward(minutes=2)
        step = next_step(client, learner_id)
        if step["concept"] != concept("power-rule"):
            break
        clock.forward(minutes=2)
        body = attempt(
            learner_id,
            "power-rule-explain",
            decision_id=step["decision_id"],
            explanation_score=0.9,
        )
        assert client.post("/events", json=body).status_code == 200
    assert step["concept"] == concept("rational-powers"), step
    assert "you have started it" not in step["why"], step["why"]
    assert "Returning" not in step["why"], step["why"]
    assert "at the start of a topic" in step["why"], step["why"]


def test_a_step_given_on_a_later_topic_makes_the_earlier_one_a_going_back(
    client: TestClient, clock: Clock
) -> None:
    """Given a step on the second topic, then "I do not know" of the first.

    They never answered in that step, but they were given it: to the
    learner the first topic is one they had gone past, not a starting.
    """
    learner_id = new_learner(client)
    knows(client, learner_id, "gradient-of-a-curve")
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("first-principles")
    clock.forward(minutes=2)
    gradient = {"pack": PACK_SLUG, "concept": concept("gradient-of-a-curve")}
    changed = client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "does_not_know_this", **gradient},
    )
    assert changed.status_code == 200, changed.text
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve"), step
    assert "Going back to" in step["why"], step["why"]
    assert "Starting with" not in step["why"], step["why"]


def test_a_question_on_a_later_topic_inside_this_lesson_is_not_a_going_back(
    client: TestClient, clock: Clock
) -> None:
    """In their first lesson the learner is also asked a question on the next topic.

    They have been given a step on one topic only, so the next step on it
    is not a going back from anywhere.
    """
    learner_id = new_learner(client)
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    for name in ("gradient-recall", "first-principles-recall"):
        clock.forward(minutes=2)
        body = attempt(learner_id, name, decision_id=step["decision_id"], success=False)
        assert client.post("/events", json=body).status_code == 200
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve"), step
    assert "Going back" not in step["why"], step["why"]
    assert "you have started it and there is more to do on it" in step["why"]


def test_a_question_on_a_later_topic_does_not_make_the_one_before_it_a_going_back(
    client: TestClient, clock: Clock
) -> None:
    """In the first topic's lesson the learner is asked a question two topics on.

    When the second topic's turn comes they have been given no step on
    anything after it: it is simply next.
    """
    learner_id = new_learner(client)
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    for name in ("gradient-recall", "gradient-transfer", "power-rule-recall"):
        clock.forward(minutes=2)
        body = attempt(learner_id, name, decision_id=step["decision_id"])
        assert client.post("/events", json=body).status_code == 200
    for _ in range(8):
        clock.forward(minutes=2)
        step = next_step(client, learner_id)
        if step["concept"] != concept("gradient-of-a-curve"):
            break
        asked = step["question"].rsplit("/", 1)[-1]
        clock.forward(minutes=2)
        body = attempt(
            learner_id, asked, decision_id=step["decision_id"], explanation_score=0.9
        )
        assert client.post("/events", json=body).status_code == 200
    assert step["concept"] == concept("first-principles"), step
    assert "Going back" not in step["why"], step["why"]
    assert "Next is" in step["why"], step["why"]
    assert "you are secure on everything it builds on" in step["why"], step["why"]


@pytest.mark.parametrize("minutes_slow", [0, 5])
def test_an_answer_in_the_going_back_step_ends_the_going_back(
    client: TestClient, clock: Clock, minutes_slow: int
) -> None:
    """Sent back to the first topic, they answer in that step and ask again.

    Nothing has been given since but that topic, so it is no longer a going
    back: whether the clock has not moved at all between the step on the
    later topic and the answer, or the learner's device runs slow and stamps
    the answer earlier than the step it was given in.
    """
    learner_id = new_learner(client)
    knows(client, learner_id, "gradient-of-a-curve")
    moving = minutes_slow > 0
    clock.forward(minutes=1 if moving else 0)
    assert next_step(client, learner_id)["concept"] == concept("first-principles")
    clock.forward(minutes=1 if moving else 0)
    gradient = {"pack": PACK_SLUG, "concept": concept("gradient-of-a-curve")}
    changed = client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "does_not_know_this", **gradient},
    )
    assert changed.status_code == 200, changed.text
    clock.forward(minutes=1 if moving else 0)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    assert "Going back to" in step["why"], step["why"]

    clock.forward(minutes=1 if moving else 0)
    stamped = clock.now - timedelta(minutes=minutes_slow)
    body = attempt(
        learner_id,
        "gradient-recall",
        decision_id=step["decision_id"],
        success=False,
        at=stamped.isoformat(),
    )
    assert client.post("/events", json=body).status_code == 200
    clock.forward(minutes=1 if moving else 0)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve")
    assert "Going back" not in step["why"], step["why"]
    assert "you have started it and there is more to do on it" in step["why"]


def test_a_topic_far_behind_what_has_been_taught_is_a_going_back(
    client: TestClient, clock: Clock
) -> None:
    """Lessons on a later topic, then "I do not know" of the very first one.

    The topic taught builds on the first one through others in between. The
    learner is going back, and is not told they are "starting".
    """
    learner_id = new_learner(client)
    knows(client, learner_id, "gradient-of-a-curve", "first-principles", "power-rule")
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("differentiating-polynomials")
    for _ in range(10):
        clock.forward(minutes=2)
        body = attempt(
            learner_id,
            "polynomial-apply",
            decision_id=step["decision_id"],
            explanation_score=0.9,
        )
        assert client.post("/events", json=body).status_code == 200
        clock.forward(minutes=2)
        step = next_step(client, learner_id)
        if step["concept"] != concept("differentiating-polynomials"):
            break
    assert step["concept"] != concept("differentiating-polynomials"), "never finished"
    clock.forward(minutes=2)
    gradient = {"pack": PACK_SLUG, "concept": concept("gradient-of-a-curve")}
    changed = client.patch(
        f"/learners/{learner_id}/profile",
        json={"kind": "does_not_know_this", **gradient},
    )
    assert changed.status_code == 200, changed.text
    clock.forward(minutes=2)
    step = next_step(client, learner_id)
    assert step["concept"] == concept("gradient-of-a-curve"), step
    assert "Going back to" in step["why"], step["why"]
    assert "Starting with" not in step["why"], step["why"]


def test_a_learner_placed_by_answers_outside_lessons_is_not_told_of_a_teaching_step(
    client: TestClient, clock: Clock
) -> None:
    """Right answers outside any lesson, a practice step, then a wrong answer.

    The next step teaches the topic. The step before it was practice, and
    the engine keeps no record of which kind a step was: it can say only
    that the learner is not secure on the topic.
    """
    learner_id = new_learner(client)
    for _ in range(3):
        clock.forward(minutes=2)
        right = attempt(learner_id, "gradient-recall")
        assert client.post("/events", json=right).status_code == 200
    clock.forward(minutes=2)
    first = next_step(client, learner_id)
    assert first["activity"] == "practise", first
    clock.forward(minutes=2)
    wrong = attempt(learner_id, "gradient-recall", success=False)
    assert client.post("/events", json=wrong).status_code == 200
    clock.forward(minutes=2)
    second = next_step(client, learner_id)
    assert second["concept"] == first["concept"]
    assert second["activity"] == "learn", second
    assert "teaching step" not in second["why"], second["why"]
    assert "carry on from there" not in second["why"], second["why"]
    assert "You are not yet secure on it, so this step teaches it." in second["why"]


def test_not_knowing_what_suits_is_said_only_of_the_part_of_a_topic_it_is_true_of(
    client: TestClient, clock: Clock
) -> None:
    """Something is known of a learner's later steps before anything of their first.

    So "we do not yet know" on its own would be untrue at the start of the
    second topic, and would be followed at once by "it has gone well for you
    so far".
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
    # Whatever is said of how an approach has gone names one part of a topic.
    for why in whys:
        said = why[why.index("The approach is") :]
        parts = ("at the start of a topic" in said, "once a topic is under way" in said)
        assert parts in ((True, False), (False, True)), why
        assert "Carrying on" not in why and "Returning" not in why, why
    unknown = [why for why in whys if "do not yet know" in why]
    assert unknown, whys
    for why in unknown:
        assert (
            "do not yet know how well it suits you at the start of a topic" in why
            or "do not yet know how well it suits you once a topic is under way" in why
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


def test_words_of_the_learners_own_are_never_read_as_a_setting(
    client: TestClient, engine: Engine
) -> None:
    """A preference of kind "other" changes nothing, whatever its words are."""
    learner_id = new_learner(client)
    before = set(engine.approach_beliefs(learner_id))
    body = {
        "kind": "preference",
        "preference": "other",
        "statement": "I prefer to be asked guiding questions. Only joking.",
    }
    profile = client.patch(f"/learners/{learner_id}/profile", json=body).json()
    assert set(engine.approach_beliefs(learner_id)) == before
    said = profile["corrections"][0]["statement"]
    assert said == (
        "In my own words: I prefer to be asked guiding questions. Only joking."
    )
    why = next_step(client, learner_id)["why"]
    assert "as you asked" not in why, why


def test_reviews_first_reads_as_english_for_one_topic_or_many() -> None:
    assert why_reviews_first(3) == (
        "3 topics are due for review, and going over them before they fade comes first."
    )
    assert why_reviews_first(1) == (
        "1 topic is due for review, and going over it before it fades comes first."
    )
