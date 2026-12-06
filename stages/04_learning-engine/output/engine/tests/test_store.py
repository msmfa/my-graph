"""The graph store's contract, the same for every kind of store.

The ``store`` fixture runs each test on the in-memory store, on the GraphDB
adapter talking to a stand-in, and on a real GraphDB when one is configured.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, XSD

from engine.app import create_app
from engine.config import EngineSettings
from engine.service import Engine
from engine.store import GraphDBStore, GraphStore, StoreError
from engine.tests.conftest import BASE, FIXTURE_LEARNER, PACK_GRAPH, Clock
from engine.tests.standin import StandIn
from engine.validation import Validator

LP = Namespace(BASE + "ontology#")
SCRATCH = f"{BASE}graph/learner/l_storetest01"
OTHER = f"{BASE}graph/learner/l_storetest02"
THING = URIRef(f"{BASE}learner/l_storetest01")
OTHER_THING = URIRef(f"{BASE}learner/l_storetest02")
LEARNERS = (
    "PREFIX lp: <" + str(LP) + "> SELECT ?learner WHERE { ?learner a lp:Learner }"
)


def some_graph(subject: URIRef = THING) -> Graph:
    graph = Graph()
    graph.add((subject, RDF.type, LP.Learner))
    graph.add((subject, LP.probability, Literal(Decimal("0.3900"))))
    graph.add(
        (subject, LP.estimatedAt, Literal(datetime(2026, 12, 1, 9, 0, tzinfo=UTC)))
    )
    graph.add((subject, LP.hintsUsed, Literal(2)))
    graph.add((subject, LP.canApply, Literal(True)))
    graph.add((subject, LP.response, Literal('3x^2, "quoted"\nand a second line é')))
    graph.add((subject, LP.interest, Literal("escalade", lang="fr")))
    return graph


def triples(graph: Graph) -> set[tuple[object, object, object]]:
    return set(graph)


def test_a_graph_never_written_reads_as_empty(store: GraphStore) -> None:
    assert len(store.read(SCRATCH)) == 0


def test_what_is_written_is_what_is_read(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    assert triples(store.read(SCRATCH)) == triples(some_graph())


def test_writing_replaces_the_whole_graph(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    smaller = Graph()
    smaller.add((THING, RDF.type, LP.Learner))
    store.write(SCRATCH, smaller)
    assert triples(store.read(SCRATCH)) == triples(smaller)


def test_reading_gives_a_copy(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    copy = store.read(SCRATCH)
    copy.remove((None, None, None))
    assert triples(store.read(SCRATCH)) == triples(some_graph())


def test_the_callers_graph_is_not_kept(store: GraphStore) -> None:
    graph = some_graph()
    store.write(SCRATCH, graph)
    graph.remove((None, None, None))
    assert triples(store.read(SCRATCH)) == triples(some_graph())


def test_drop_removes_that_graph_and_no_other(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    store.write(OTHER, some_graph(OTHER_THING))
    store.drop(SCRATCH)
    assert len(store.read(SCRATCH)) == 0
    assert SCRATCH not in store.graphs(BASE)
    assert triples(store.read(OTHER)) == triples(some_graph(OTHER_THING))


def test_dropping_a_graph_that_is_not_there_is_not_an_error(store: GraphStore) -> None:
    store.drop(SCRATCH)
    assert len(store.read(SCRATCH)) == 0


def test_graphs_are_listed_by_the_start_of_their_name(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    assert store.graphs(f"{BASE}graph/learner/") == [
        f"{BASE}graph/learner/{FIXTURE_LEARNER}",
        SCRATCH,
    ]
    assert store.graphs(f"{BASE}graph/pack/") == [PACK_GRAPH]
    assert store.graphs("https://elsewhere.example/") == []


def test_a_query_reads_only_the_graphs_it_names(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    store.write(OTHER, some_graph(OTHER_THING))
    assert [row["learner"] for row in store.select(LEARNERS, [SCRATCH])] == [THING]
    assert [row["learner"] for row in store.select(LEARNERS, [OTHER])] == [OTHER_THING]
    assert store.select(LEARNERS, [PACK_GRAPH]) == []


def test_a_query_reads_its_graphs_together(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    store.write(OTHER, some_graph(OTHER_THING))
    found = {row["learner"] for row in store.select(LEARNERS, [SCRATCH, OTHER])}
    assert found == {THING, OTHER_THING}


def test_a_query_that_names_no_graph_is_refused(store: GraphStore) -> None:
    with pytest.raises(StoreError):
        store.select(LEARNERS, [])


def test_values_come_back_with_their_types(store: GraphStore) -> None:
    store.write(SCRATCH, some_graph())
    query = (
        "PREFIX lp: <" + str(LP) + "> SELECT ?p ?at ?interest ?unset WHERE { "
        "?l lp:probability ?p ; lp:estimatedAt ?at ; lp:interest ?interest . "
        "OPTIONAL { ?l lp:noSuchThing ?unset } }"
    )
    (row,) = store.select(query, [SCRATCH])
    probability, at, interest = row["p"], row["at"], row["interest"]
    assert isinstance(probability, Literal) and probability.datatype == XSD.decimal
    assert probability.toPython() == Decimal("0.39")
    assert isinstance(at, Literal) and at.datatype == XSD.dateTime
    assert at.toPython() == datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    assert isinstance(interest, Literal) and interest.language == "fr"
    assert "unset" not in row


# ------------------------------------------------------ the GraphDB adapter


def failing(answer: httpx.Response | Exception) -> GraphDBStore:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(
        base_url="http://graphdb.test:7200", transport=httpx.MockTransport(handler)
    )
    return GraphDBStore(client, "learning-platform")


FAILURES = [
    httpx.Response(500, text="boom"),
    httpx.Response(401),
    httpx.ConnectError("connection refused"),
    httpx.ReadTimeout("timed out"),
    httpx.Response(200, text="<html>a proxy's error page</html>"),
]


@pytest.mark.parametrize(
    "answer", FAILURES, ids=["500", "401", "refused", "timeout", "html"]
)
def test_every_failure_of_the_store_is_a_store_error(
    answer: httpx.Response | Exception,
) -> None:
    store = failing(answer)
    with pytest.raises(StoreError):
        store.read(SCRATCH)
    with pytest.raises(StoreError):
        store.graphs(BASE)
    with pytest.raises(StoreError):
        store.select(LEARNERS, [SCRATCH])
    if not (isinstance(answer, httpx.Response) and answer.status_code == 200):
        with pytest.raises(StoreError):
            store.write(SCRATCH, some_graph())
        with pytest.raises(StoreError):
            store.drop(SCRATCH)


def test_the_adapter_names_its_graphs_in_every_query() -> None:
    stand_in = StandIn()
    store = GraphDBStore(stand_in.client(), "learning-platform")
    store.write(SCRATCH, some_graph())
    store.write(OTHER, some_graph(OTHER_THING))
    store.select(LEARNERS, [SCRATCH])
    (query,) = [r for r in stand_in.requests if r.method == "POST"]
    assert b"default-graph-uri=" in query.content
    assert query.content.count(b"default-graph-uri=") == 1


def test_the_adapter_is_set_up_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GRAPHDB_URL", "http://graphdb.internal:7200")
    monkeypatch.setenv("GRAPHDB_REPOSITORY", "learners")
    monkeypatch.setenv("GRAPHDB_USER", "engine")
    monkeypatch.setenv("GRAPHDB_PASSWORD", "not-a-real-password")
    assert isinstance(GraphDBStore.from_environment(), GraphDBStore)

    monkeypatch.delenv("GRAPHDB_URL")
    with pytest.raises(StoreError, match="GRAPHDB_URL"):
        GraphDBStore.from_environment()


def test_a_store_that_cannot_be_reached_is_a_503(
    validator: Validator, clock: Clock
) -> None:
    engine = Engine(
        store=failing(
            httpx.ConnectError("connection refused to http://graphdb.internal:7200")
        ),
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(1),
    )
    with TestClient(create_app(engine)) as client:
        response = client.get(f"/learners/{FIXTURE_LEARNER}/profile")
    assert response.status_code == 503
    body = response.json()
    assert body["kind"] == "error" and body["code"] == "store_unavailable"
    assert "graphdb.internal" not in body["message"]


def test_a_store_that_answers_404_for_a_missing_graph_is_read_as_empty() -> None:
    """RDF4J's documentation is not clear which a missing graph gives: either is handled."""
    stand_in = StandIn(missing_graph_status=404)
    store = GraphDBStore(stand_in.client(), "learning-platform")
    assert len(store.read(SCRATCH)) == 0
    store.drop(SCRATCH)
    store.write(SCRATCH, some_graph())
    assert triples(store.read(SCRATCH)) == triples(some_graph())


@pytest.mark.parametrize("missing", [200, 404])
def test_a_repository_that_is_not_there_is_never_read_as_no_data(missing: int) -> None:
    """A misspelled repository must look like a store that is down, not an empty one.

    Otherwise an existing learner would be reported as "no such learner", and
    a delete would seem to have worked while their data stayed where it was.
    """
    stand_in = StandIn("learning-platform", missing_graph_status=missing)
    right = GraphDBStore(stand_in.client(), "learning-platform")
    right.write(SCRATCH, some_graph())
    wrong = GraphDBStore(stand_in.client(), "learning-platfrom")
    with pytest.raises(StoreError):
        wrong.read(SCRATCH)
    with pytest.raises(StoreError):
        wrong.drop(SCRATCH)
    with pytest.raises(StoreError):
        wrong.graphs("")
    assert triples(right.read(SCRATCH)) == triples(some_graph())


def answering(change: dict[str, httpx.Response]) -> GraphDBStore:
    """A store whose stand-in gives a set answer to some methods, like a bad proxy."""
    stand_in = StandIn()
    GraphDBStore(stand_in.client(), "learning-platform").write(SCRATCH, some_graph())

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method in change and "rdf-graphs" in request.url.path:
            return change[request.method]
        return stand_in.client().send(request)

    client = httpx.Client(
        base_url="http://graphdb.test:7200", transport=httpx.MockTransport(answer)
    )
    return GraphDBStore(client, "learning-platform")


PROXY_PAGE = httpx.Response(200, text="<html>a proxy's page</html>")
SENT_ELSEWHERE = httpx.Response(302, headers={"location": "http://elsewhere.test/"})


@pytest.mark.parametrize("odd", [PROXY_PAGE, SENT_ELSEWHERE], ids=["page", "redirect"])
def test_a_delete_is_done_only_when_the_graph_is_seen_to_be_gone(
    odd: httpx.Response,
) -> None:
    """Something in between that answers a delete without doing it must not pass."""
    store = answering({"DELETE": odd})
    with pytest.raises(StoreError):
        store.drop(SCRATCH)
    assert triples(store.read(SCRATCH)) == triples(some_graph())


def test_a_write_that_is_sent_elsewhere_is_not_a_write() -> None:
    store = answering({"PUT": SENT_ELSEWHERE})
    with pytest.raises(StoreError):
        store.write(OTHER, some_graph(OTHER_THING))


def test_a_size_that_is_not_a_number_does_not_vouch_for_a_repository() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/size"):
            return httpx.Response(200, text="<html>not a number</html>")
        return httpx.Response(404)

    client = httpx.Client(
        base_url="http://graphdb.test:7200", transport=httpx.MockTransport(answer)
    )
    store = GraphDBStore(client, "learning-platform")
    with pytest.raises(StoreError):
        store.read(SCRATCH)


def saying(found: object) -> GraphDBStore:
    """A store whose every answer is these query results."""

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": {"bindings": found}})

    client = httpx.Client(
        base_url="http://graphdb.test:7200", transport=httpx.MockTransport(answer)
    )
    return GraphDBStore(client, "learning-platform")


@pytest.mark.parametrize(
    "found",
    [
        [{"contextID": {"type": "uri", "value": 5}}],
        [{"contextID": {"type": "uri", "value": None}}],
        [{"contextID": None}],
        [{"contextID": "a name on its own"}],
        [None],
        [5],
    ],
    ids=["number", "null", "no-term", "bare-string", "no-binding", "not-a-binding"],
)
def test_a_list_of_graphs_that_is_not_one_is_the_stores_fault(found: object) -> None:
    """Whatever comes back, the caller sees a store failure, never a crash."""
    with pytest.raises(StoreError):
        saying(found).graphs("https://")


@pytest.mark.parametrize(
    "found",
    [
        [{"a": {"type": "uri", "value": None}}],
        [{"a": {"type": "uri", "value": 5}}],
        [{"a": {"type": "literal", "value": "1", "datatype": 7}}],
        [{"a": {"type": "literal", "value": 1}}],
        [{"a": {"value": "no type"}}],
        [{"a": None}],
        [None],
    ],
    ids=["null", "number", "odd-datatype", "odd-literal", "no-type", "no-term", "none"],
)
def test_query_results_that_are_not_results_are_the_stores_fault(found: object) -> None:
    with pytest.raises(StoreError):
        saying(found).select("SELECT * {}", [SCRATCH])
