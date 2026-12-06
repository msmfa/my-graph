"""Check before writing: the validator against the plain way of doing the same.

Stage 02's checks are SPARQL queries and SHACL shapes. The validator runs the
queries on Oxigraph. Here its findings are compared, on every one of stage
02's broken fixtures, with rdflib running the same queries.
"""

from __future__ import annotations

import random
import re
import time
from pathlib import Path
from typing import cast

import pytest
from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF
from rdflib.plugins.sparql import prepareQuery
from rdflib.query import ResultRow
from rdflib.term import Node

from engine import schemas
from engine.config import EngineSettings
from engine.service import Engine
from engine.store import InMemoryStore
from engine.tests.conftest import (
    APPROACHES_GRAPH,
    BASE,
    CATALOG_GRAPH,
    FIXTURE_LEARNER,
    MODEL,
    PACK_GRAPH,
    Clock,
    seed,
)
from engine.tests.test_api import attempt
from engine.validation import Validator, merged, path_name

SH = Namespace("http://www.w3.org/ns/shacl#")
LP = Namespace(BASE + "ontology#")
BROKEN = sorted((MODEL / "fixtures" / "broken").glob("*.ttl"))
GOOD = MODEL / "fixtures" / "good"


def good(name: str) -> Graph:
    return Graph().parse(GOOD / name)


def read_good(graph: str) -> Graph:
    return {
        PACK_GRAPH: good("pack.ttl"),
        APPROACHES_GRAPH: good("approaches.ttl"),
        CATALOG_GRAPH: good("catalog.ttl"),
    }.get(graph, Graph())


def broken_learner(file: Path) -> Graph:
    """The good learner with one broken fixture added, whatever it was written for."""
    return merged(good("learner.ttl"), Graph().parse(file))


def name(term: Node | None) -> str:
    return "a blank node" if isinstance(term, BNode) else str(term)


def the_plain_way(learner: Graph) -> list[str]:
    """Every check run by rdflib and pyshacl, each query over the graphs it may read."""
    found: list[str] = []
    outcome = cast(
        "tuple[bool, object, str]",
        validate(
            learner,
            shacl_graph=Graph().parse(MODEL / "shapes.ttl"),
            inference="none",
            advanced=False,
        ),
    )
    report = outcome[1]
    assert isinstance(report, Graph)
    for result in report.subjects(RDF.type, SH.ValidationResult):
        where = report.value(result, SH.resultPath) or report.value(
            result, SH.sourceConstraintComponent
        )
        focus = name(report.value(result, SH.focusNode))
        found.append(f"shapes: {focus} {path_name(report, where)}")
    versions = sorted({str(o) for o in learner.objects(None, LP.packGraph)})
    worlds = [
        ("learner-checks", learner),
        ("learner-catalog-checks", merged(learner, good("catalog.ttl"))),
        *(
            (
                "learner-pack-checks",
                merged(learner, read_good(v), good("approaches.ttl")),
            )
            for v in versions
        ),
    ]
    for folder, world in worlds:
        for file in sorted((MODEL / "queries" / folder).glob("*.rq")):
            for row in world.query(prepareQuery(file.read_text())):
                assert isinstance(row, ResultRow)
                found.append(f"{file.stem}: {name(row[0])}")
    return sorted(found)


def can_be_written_down(graph: Graph) -> bool:
    """Whether every address in the graph is free of white space and control characters."""
    return not any(
        isinstance(term, URIRef) and re.search(r"[\x00-\x20<>\"{}|^`\\]", str(term))
        for triple in graph
        for term in triple
    )


def test_there_are_broken_fixtures_to_check() -> None:
    assert len(BROKEN) >= 96


def test_the_good_learner_has_no_findings(validator: Validator) -> None:
    assert validator.findings(FIXTURE_LEARNER, good("learner.ttl"), read_good) == []


@pytest.mark.parametrize("file", BROKEN, ids=lambda file: file.stem)
def test_the_validator_finds_what_the_plain_way_finds(
    validator: Validator, file: Path
) -> None:
    learner = broken_learner(file)
    quick = validator.findings(FIXTURE_LEARNER, learner, read_good)
    plain = the_plain_way(learner)
    assert plain != [], "the fixture breaks nothing a learner graph is checked for"
    if not can_be_written_down(learner):
        # Stricter than rdflib: such a graph cannot even be sent to a store.
        assert any(finding.startswith("unreadable:") for finding in quick)
        return
    # The validator adds one finding of its own, about whose graph this is.
    assert [f for f in quick if not f.startswith("graph-name:")] == plain


def test_the_validator_is_much_quicker_than_the_plain_way_on_a_long_history(
    validator: Validator, clock: Clock
) -> None:
    """Both are timed on the same graph in the same process, so a busy machine slows both."""
    store = InMemoryStore()
    seed(store)
    engine = Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(1),
    )
    learner_id = engine.create_learner(
        schemas.NewLearner(kind="new_learner", age_band="Age18Plus")
    ).learner_id
    event = schemas.AttemptEvent.model_validate(attempt(learner_id, "gradient-recall"))
    for _ in range(40):
        clock.forward(hours=7)
        engine.record_event(event)
    graph = store.read(f"{BASE}graph/learner/{learner_id}")

    started = time.perf_counter()
    quick = validator.findings(learner_id, graph, store.read)
    quick_time = time.perf_counter() - started
    started = time.perf_counter()
    plain = the_plain_way(graph)
    plain_time = time.perf_counter() - started

    assert quick == plain == []
    assert quick_time < plain_time / 2


def test_every_check_query_is_compared_on_at_least_one_fixture(
    validator: Validator,
) -> None:
    """The comparison above means something only for a query that finds something."""
    exercised: set[str] = set()
    for file in BROKEN:
        learner = broken_learner(file)
        if can_be_written_down(learner):
            found = validator.findings(FIXTURE_LEARNER, learner, read_good)
            exercised |= {finding.split(":")[0] for finding in found}
    queries = {
        file.stem
        for folder in (
            "learner-checks",
            "learner-catalog-checks",
            "learner-pack-checks",
        )
        for file in (MODEL / "queries" / folder).glob("*.rq")
    }
    assert queries != set()
    assert queries - exercised == set()


def test_text_that_cannot_be_written_down_is_a_finding_not_a_crash(
    validator: Validator,
) -> None:
    learner = good("learner.ttl")
    correction = next(learner.subjects(LP.statement, None))
    learner.set((correction, LP.statement, Literal("half a pair \ud83d")))
    found = validator.findings(FIXTURE_LEARNER, learner, read_good)
    assert any(finding.startswith("unreadable:") for finding in found)
