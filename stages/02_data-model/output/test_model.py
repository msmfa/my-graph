"""Tests for the stage 02 data model.

Run from the workspace root:

    uv run pytest stages/02_data-model/output
    uv run pyright stages/02_data-model/output

The tests load the fixtures into named graphs the way GraphDB will hold them,
then run every check the model defines over the graphs named-graphs.md says
each check may see:

* ``shapes.ttl`` (SHACL);
* each query in the folders of ``queries/`` (``QUERY_WORLDS`` below lists
  them with the graphs they read). A check query returns one row per
  problem, with the offending node in ``?node``.

The good fixtures must pass all of them. Each file in ``fixtures/broken`` is
added to the good fixtures and must fail exactly the checks listed for it
here, and nothing else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Literal as Kind
from typing import cast

import pytest
from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
from rdflib import Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, SH, SKOS
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.sparql import Query
from rdflib.query import ResultRow
from rdflib.term import Node

OUT = Path(__file__).parent
FIXTURES = OUT / "fixtures"
QUERIES = OUT / "queries"

BASE = "https://learning-platform.example/"
LP = Namespace(BASE + "ontology#")
XAPI = Namespace("https://w3id.org/xapi/ontology#")
FOAF = Namespace("http://xmlns.com/foaf/0.1/")
SCHEMA = Namespace("https://schema.org/")
XSD_NS = Namespace("http://www.w3.org/2001/XMLSchema#")

PACK = BASE + "pack/fixture-differentiation/"
LEARNER_ID = "l_7f3k9q2m"
LEARNER = BASE + "learner/" + LEARNER_ID
OTHER_LEARNER = BASE + "learner/l_2b8d4w6x"
PACK_GRAPH = URIRef(BASE + "graph/pack/fixture-differentiation/0.1.0")
PROPOSED_GRAPH = URIRef(BASE + "graph/proposed/fixture-differentiation")
APPROACHES_GRAPH = URIRef(BASE + "graph/approaches")
LEARNER_GRAPH = URIRef(BASE + "graph/learner/" + LEARNER_ID)
CATALOG_GRAPH = URIRef(BASE + "graph/catalog")

PACK_NODE = URIRef(BASE + "pack/fixture-differentiation")
NEXT_PACK_GRAPH = URIRef(BASE + "graph/pack/fixture-differentiation/0.2.0")

SHAPES = "shapes"
MIN_COUNT = SH.MinCountConstraintComponent
MAX_COUNT = SH.MaxCountConstraintComponent
ONE_OF = SH.OrConstraintComponent
ONE_KIND = SH.XoneConstraintComponent

GraphKind = Kind["pack", "learner", "approaches", "catalog"]
GRAPH_OF: dict[GraphKind, URIRef] = {
    "pack": PACK_GRAPH,
    "learner": LEARNER_GRAPH,
    "approaches": APPROACHES_GRAPH,
    "catalog": CATALOG_GRAPH,
}

# Which graphs each folder of queries is run over (named-graphs.md).
QUERY_WORLDS: dict[str, tuple[URIRef, ...]] = {
    "pack-checks": (PACK_GRAPH,),
    "publish-checks": (PACK_GRAPH,),
    "approach-checks": (APPROACHES_GRAPH,),
    "catalog-checks": (CATALOG_GRAPH,),
    "learner-checks": (LEARNER_GRAPH,),
    "learner-pack-checks": (LEARNER_GRAPH, PACK_GRAPH, APPROACHES_GRAPH),
    "learner-catalog-checks": (LEARNER_GRAPH, CATALOG_GRAPH),
    "views": (PACK_GRAPH, LEARNER_GRAPH),
}


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


@cache
def parsed(path: Path) -> Graph:
    """One Turtle file, read once. Never changed: callers copy what they need."""
    graph = Graph()
    graph.parse(path, format="turtle")
    return graph


def load_dataset(broken: str | None = None, into: GraphKind = "pack") -> Dataset:
    """The good fixtures in their named graphs, plus one broken file if asked."""
    ds = Dataset()
    good = FIXTURES / "good"
    files = [
        (PACK_GRAPH, good / "pack.ttl"),
        (APPROACHES_GRAPH, good / "approaches.ttl"),
        (PROPOSED_GRAPH, good / "proposed.ttl"),
        (LEARNER_GRAPH, good / "learner.ttl"),
        (CATALOG_GRAPH, good / "catalog.ttl"),
    ]
    if broken is not None:
        files.append((GRAPH_OF[into], FIXTURES / "broken" / f"{broken}.ttl"))
    for name, path in files:
        target = ds.graph(name)
        for triple in parsed(path):
            target.add(triple)
    return ds


def as_default_graph(ds: Dataset, *names: URIRef) -> Graph:
    """Copy the named graphs into one plain graph: the query's whole world.

    This mirrors the rule in named-graphs.md: a query never sees the whole
    database, only the graphs its caller names.
    """
    merged = Graph()
    for name in names:
        for triple in ds.graph(name):
            merged.add(triple)
    return merged


def load_turtle(name: str) -> Graph:
    graph = Graph()
    for triple in parsed(OUT / name):
        graph.add(triple)
    return graph


def instances(graph: Graph, kind: Node) -> list[URIRef]:
    """The named nodes of one class, in a fixed order."""
    found = {
        node for node in graph.subjects(RDF.type, kind) if isinstance(node, URIRef)
    }
    return sorted(found, key=str)


@cache
def prepared(query: Path) -> Query:
    return prepareQuery(query.read_text(encoding="utf-8"))


def rows(graph: Graph, query: Path) -> list[ResultRow]:
    result = graph.query(prepared(query))
    return [row for row in result if isinstance(row, ResultRow)]


# --------------------------------------------------------------------------
# Running every check
# --------------------------------------------------------------------------


@dataclass(frozen=True, order=True)
class Finding:
    """One problem: which check found it, on which node, and (for SHACL) where."""

    check: str
    node: str
    detail: str = ""


@dataclass(frozen=True, order=True)
class ShapeResult:
    """One SHACL validation result: the node, the field, and the rule it broke."""

    node: str
    where: str
    rule: str


def shacl_results(data: Graph) -> set[ShapeResult]:
    outcome = cast(
        "tuple[bool, object, str]",
        validate(
            data,
            shacl_graph=load_turtle("shapes.ttl"),
            inference="none",
            advanced=False,
        ),
    )
    conforms, report = outcome[0], outcome[1]
    assert isinstance(report, Graph)
    found: set[ShapeResult] = set()
    for result in report.subjects(RDF.type, SH.ValidationResult):
        focus = report.value(result, SH.focusNode)
        path = report.value(result, SH.resultPath)
        component = report.value(result, SH.sourceConstraintComponent)
        # A path that is not a plain property (an inverse path) has no name to
        # report, so the kind of constraint stands in for it.
        where = path if isinstance(path, URIRef) else component
        found.add(ShapeResult(str(focus), str(where), str(component)))
    assert conforms == (not found)
    return found


def shacl_findings(data: Graph) -> set[Finding]:
    return {
        Finding(SHAPES, result.node, result.where) for result in shacl_results(data)
    }


def query_findings(data: Graph, folder: str) -> set[Finding]:
    queries = sorted((QUERIES / folder).glob("*.rq"))
    assert queries, f"no check queries in queries/{folder}"
    found: set[Finding] = set()
    for query in queries:
        for row in rows(data, query):
            found.add(Finding(query.stem, str(row["node"])))
    return found


def folder_findings(ds: Dataset, folder: str) -> set[Finding]:
    return query_findings(as_default_graph(ds, *QUERY_WORLDS[folder]), folder)


def pack_findings(ds: Dataset) -> set[Finding]:
    """Everything wrong with the published pack.

    The shapes read the pack with the approaches graph, because a teaching
    material names its approach. The check queries read the pack graph alone.
    """
    return (
        shacl_findings(as_default_graph(ds, PACK_GRAPH, APPROACHES_GRAPH))
        | folder_findings(ds, "pack-checks")
        | folder_findings(ds, "publish-checks")
    )


def learner_findings(ds: Dataset) -> set[Finding]:
    """Everything wrong with the learner graph: alone, with the pack, with the catalog."""
    return (
        shacl_findings(as_default_graph(ds, LEARNER_GRAPH))
        | folder_findings(ds, "learner-checks")
        | folder_findings(ds, "learner-pack-checks")
        | folder_findings(ds, "learner-catalog-checks")
    )


def approach_findings(ds: Dataset) -> set[Finding]:
    """Everything wrong with the approaches graph, read alone."""
    return shacl_findings(as_default_graph(ds, APPROACHES_GRAPH)) | folder_findings(
        ds, "approach-checks"
    )


def catalog_findings(ds: Dataset) -> set[Finding]:
    """Everything wrong with the catalog graph, read alone."""
    return folder_findings(ds, "catalog-checks")


def candidate_findings(candidate: Graph, ds: Dataset) -> set[Finding]:
    """Everything wrong with a candidate pack: the graph that would be published.

    Stage 03 builds the candidate from the live version and the drafts. It is
    checked exactly like a published pack; only the publish check tells
    drafted and reviewed content apart.
    """
    with_approaches = Graph()
    for triple in candidate:
        with_approaches.add(triple)
    for triple in ds.graph(APPROACHES_GRAPH):
        with_approaches.add(triple)
    return (
        shacl_findings(with_approaches)
        | query_findings(candidate, "pack-checks")
        | query_findings(candidate, "publish-checks")
    )


FINDINGS = {
    "pack": pack_findings,
    "learner": learner_findings,
    "approaches": approach_findings,
    "catalog": catalog_findings,
}


# --------------------------------------------------------------------------
# The good fixtures conform
# --------------------------------------------------------------------------


def test_good_pack_passes_every_check() -> None:
    assert pack_findings(load_dataset()) == set()


def test_good_approaches_and_catalog_pass_every_check() -> None:
    assert approach_findings(load_dataset()) == set()
    assert catalog_findings(load_dataset()) == set()


def test_good_learner_passes_every_check() -> None:
    assert learner_findings(load_dataset()) == set()


def test_good_pack_is_the_size_the_contract_asks_for() -> None:
    pack = load_dataset().graph(PACK_GRAPH)
    assert len(instances(pack, LP.Concept)) == 8
    assert len(instances(pack, LP.Misconception)) >= 8
    assert len(instances(pack, LP.Question)) >= 8
    assert len(instances(pack, LP.Source)) >= 2


def test_every_mastered_concept_has_the_evidence_the_spec_asks_for() -> None:
    """The fixture learner must tell a story the spec allows.

    Mastered means explained, applied to a new case, and still right on a
    spaced review weeks later, so each mastered concept needs an Explain
    attempt, a Transfer attempt and two attempts at least three weeks apart.
    """
    ds = load_dataset()
    world = as_default_graph(ds, LEARNER_GRAPH, PACK_GRAPH)
    mastered = 0
    for estimate in instances(world, LP.MasteryEstimate):
        flags = [
            world.value(estimate, flag)
            for flag in (LP.canExplain, LP.canApply, LP.canRetain)
        ]
        if not all(isinstance(flag, Literal) and flag.toPython() for flag in flags):
            continue
        mastered += 1
        concept = world.value(estimate, LP.forConcept)
        kinds: set[Node] = set()
        times: list[datetime] = []
        for attempt in world.objects(estimate, LP.evidence):
            question = world.value(attempt, LP.about)
            if question is None or (question, LP.assesses, concept) not in world:
                continue
            assert world.value(attempt, XAPI.success) == Literal(True)
            kind = world.value(question, LP.questionType)
            assert kind is not None
            kinds.add(kind)
            when = world.value(attempt, XAPI.timeStamp)
            assert isinstance(when, Literal)
            moment = when.toPython()
            assert isinstance(moment, datetime)
            times.append(moment)
        assert {LP.Explain, LP.Transfer} <= kinds, estimate
        assert (max(times) - min(times)).days >= 21, estimate
    assert mastered == 3


# --------------------------------------------------------------------------
# Each broken fixture fails its own check, and only that one
# --------------------------------------------------------------------------


def pack_shape(node: str, path: URIRef) -> Finding:
    return Finding(SHAPES, node if node.startswith("http") else PACK + node, str(path))


def learner_shape(node: str, path: URIRef) -> Finding:
    return Finding(SHAPES, LEARNER + node, str(path))


def approach_shape(node: str, path: URIRef) -> Finding:
    return Finding(SHAPES, BASE + "approach/" + node, str(path))


HTTP_LEARNER = "http://learning-platform.example/learner/" + LEARNER_ID


PACK_CASES: dict[str, set[Finding]] = {
    # The rules the stage contract names.
    "prerequisite-cycle": {
        Finding("prerequisite-cycles", PACK + "concept/power-rule"),
        Finding("prerequisite-cycles", PACK + "concept/differentiating-polynomials"),
        Finding("prerequisite-cycles", PACK + "concept/stationary-points"),
        Finding("prerequisite-cycles", PACK + "concept/nature-of-stationary-points"),
    },
    "orphan-concept": {
        Finding("orphan-concepts", PACK + "concept/small-angle-approximations"),
    },
    "untagged-question": {
        Finding("untagged-questions", PACK + "question/untagged"),
    },
    "misplaced-misconception-tag": {
        Finding(
            "misplaced-misconception-tags", PACK + "question/stationary-apply/wrong/2"
        ),
    },
    "missing-source": {
        pack_shape("misconception/unsourced", PROV.wasDerivedFrom),
    },
    # Further rules about content.
    "prerequisite-self-loop": {
        Finding("prerequisite-cycles", PACK + "concept/power-rule"),
    },
    "untagged-wrong-answer": {
        Finding("untagged-questions", PACK + "question/power-rule-recall"),
    },
    "source-is-not-a-source": {
        pack_shape("misconception/badly-sourced", PROV.wasDerivedFrom),
    },
    "misspelt-property": {
        pack_shape("concept/rational-powers", LP.require),
    },
    "unknown-question-type": {
        pack_shape("question/odd-type", LP.questionType),
    },
    "material-without-blocks": {
        pack_shape("material/empty", LP.hasBlock),
    },
    "block-without-material": {
        pack_shape("material/nothing/block/1", MIN_COUNT),
    },
    "wrong-answer-without-question": {
        pack_shape("question/nobody/wrong/1", MIN_COUNT),
    },
    "wrong-answer-in-two-questions": {
        pack_shape("question/power-rule-recall/wrong/1", MAX_COUNT),
        Finding("pack-iris", PACK + "question/power-rule-recall/wrong/1"),
    },
    "block-in-two-materials": {
        pack_shape("material/power-rule-worked-example/block/1", MAX_COUNT),
        Finding("pack-iris", PACK + "material/power-rule-worked-example/block/1"),
        Finding(
            "duplicate-block-order", PACK + "material/power-rule-worked-example/block/1"
        ),
        Finding(
            "duplicate-block-order", PACK + "material/normals-contrasting-case/block/1"
        ),
    },
    "wrong-answer-is-correct": {
        Finding("wrong-answer-is-correct", PACK + "question/power-rule-recall/wrong/3"),
    },
    "duplicate-block-order": {
        Finding(
            "duplicate-block-order", PACK + "material/power-rule-worked-example/block/3"
        ),
        Finding(
            "duplicate-block-order", PACK + "material/power-rule-worked-example/block/4"
        ),
    },
    "topic-cycle": {
        Finding("topic-cycles", PACK + "topic/differentiation"),
        Finding("topic-cycles", PACK + "topic/rates-of-change"),
        Finding("topic-cycles", PACK + "topic/finding-derivatives"),
    },
    "two-packs-in-one-graph": {
        Finding("several-packs", BASE + "pack/fixture-differentiation"),
        Finding("several-packs", BASE + "pack/another-pack"),
    },
    # Review: nothing reaches a learner unless a person accepted it.
    "unreviewed-content": {
        Finding("unreviewed-content", PACK + "misconception/only-drafted"),
    },
    "rejected-content": {
        Finding("unreviewed-content", PACK + "misconception/rejected"),
    },
    "review-by-software": {
        pack_shape("activity/review-by-model", PROV.wasAssociatedWith),
    },
    "review-without-draft": {
        pack_shape("activity/review-of-nothing", PROV.wasInformedBy),
    },
    "software-typed-as-person": {
        pack_shape("agent/drafting-model", ONE_KIND),
    },
    "organisation-as-agent": {
        Finding("pack-graph-strays", PACK + "agent/some-school"),
    },
    "review-of-two-drafting-runs": {
        pack_shape("activity/review-accepted", PROV.wasInformedBy),
    },
    "review-before-its-draft": {
        Finding("review-before-draft", PACK + "activity/review-too-early"),
    },
    # Addresses: everything in a pack sits under the pack's own address.
    "content-at-another-packs-address": {
        Finding("pack-iris", BASE + "pack/other-pack/concept/implicit-differentiation"),
    },
    "learner-id-at-another-address": {
        Finding("pack-iris", HTTP_LEARNER),
        Finding("pack-iris", PACK + "activity/review-b"),
    },
    "agent-at-a-dot-segment-address": {
        Finding("pack-iris", PACK + "agent/../../../learner/" + LEARNER_ID),
    },
    "content-named-like-a-learner": {
        Finding("pack-iris", PACK + "source/" + LEARNER_ID),
    },
    "part-under-another-items-address": {
        Finding("pack-iris", PACK + "question/gradient-recall/wrong/9"),
        Finding("pack-iris", PACK + "material/normals-contrasting-case/block/9"),
    },
    "pack-address-ending-in-a-line-break": {
        Finding("pack-iris", PACK + "source/extra-notes\n"),
    },
    "pack-address-in-the-middle": {
        Finding("pack-iris", BASE + "mirror/" + PACK + "source/extra-notes"),
    },
    "kind-at-another-kinds-address": {
        Finding("pack-iris", PACK + "question/not-a-question"),
    },
    "pack-defines-an-approach": {
        Finding("pack-graph-strays", PACK + "approach/our-own"),
    },
    # Privacy: no learner data, and no free-form data, in a pack graph.
    "learner-data-in-pack-graph": {
        Finding("pack-graph-strays", BASE + "learner/l_5c1r8t3z"),
        Finding("pack-graph-strays", BASE + "learner/l_5c1r8t3z/attempt/1"),
        Finding("pack-iris", BASE + "learner/l_5c1r8t3z/attempt/1"),
    },
    "foreign-type-on-pack-node": {
        Finding("pack-graph-strays", PACK + "agent/reviewer-a"),
    },
    "bare-skos-concept": {
        Finding("pack-graph-strays", PACK + "concept/loose-idea"),
    },
    "agent-holding-learner-data": {
        Finding("pack-iris", LEARNER),
        pack_shape(LEARNER, FOAF.name),
        pack_shape(LEARNER, LP.ageBand),
        pack_shape(LEARNER, LP.statedInterest),
        pack_shape(LEARNER, MIN_COUNT),  # no activity names this "agent"
    },
    "free-standing-agent": {
        pack_shape("agent/some-school", RDFS.comment),
        pack_shape("agent/some-school", MIN_COUNT),  # no activity names it
    },
    "pack-points-at-a-learner": {
        Finding("pack-iris", PACK + "activity/draft"),
        pack_shape("activity/draft", PROV.wasAssociatedWith),
        pack_shape(LEARNER, RDFS.label),
        pack_shape(LEARNER, ONE_KIND),  # what is pointed at is no kind of agent
    },
    "untyped-node-in-pack-graph": {
        Finding("pack-graph-strays", PACK + "note/1"),
    },
}

LEARNER_CASES: dict[str, set[Finding]] = {
    # The rule the stage contract names.
    "learner-disallowed-field": {
        learner_shape("", FOAF.name),
        learner_shape("", SCHEMA.birthDate),
    },
    # Further privacy rules.
    "under-13-age-band": {
        learner_shape("", LP.ageBand),
    },
    "inferred-accommodation": {
        learner_shape("/accommodation/2", LP.setBy),
    },
    "accommodation-without-learner": {
        learner_shape("/accommodation/90", MIN_COUNT),
    },
    "stray-node-in-learner-graph": {
        Finding("learner-graph-strays", LEARNER + "/note/1"),
        Finding("learner-graph-strays", LEARNER + "/contact/1"),
    },
    "foreign-type-on-learner-node": {
        Finding("learner-graph-strays", LEARNER + "/attempt/1"),
    },
    "second-learner-in-graph": {
        Finding("several-learners", LEARNER),
        Finding("several-learners", OTHER_LEARNER),
        learner_shape("/accommodation/1", MAX_COUNT),  # claimed by both learners
    },
    # Addresses: a record's address is its kind and a number, nothing more.
    "attempt-address-holds-a-name": {
        Finding("learner-iris", LEARNER + "/attempt/alex-example-2010-03-14"),
    },
    "accommodation-address-holds-a-diagnosis": {
        Finding("learner-iris", LEARNER + "/accommodation/adhd-diagnosed"),
    },
    "estimate-at-another-address": {
        Finding("learner-iris", LEARNER + "/mastery/some-other-pack/rational-powers"),
    },
    "record-for-another-packs-version": {
        Finding("pack-version-mismatch", LEARNER + "/attempt/89"),
        Finding("unpublished-pack-versions", LEARNER + "/attempt/89"),
    },
    "learner-address-ending-in-a-line-break": {
        Finding("learner-iris", LEARNER + "/attempt/77\n"),
    },
    "record-for-an-unpublished-version": {
        Finding("unpublished-pack-versions", LEARNER + "/attempt/88"),
    },
    "record-at-an-address-that-contains-the-learners": {
        Finding(
            "learner-iris", "https://elsewhere.example/x/" + LEARNER + "/attempt/5"
        ),
    },
    "node-outside-the-learner": {
        Finding("learner-iris", OTHER_LEARNER + "/attempt/1"),
    },
    "pointer-into-another-learner": {
        Finding("learner-iris", LEARNER + "/attempt/97"),
        learner_shape("/attempt/97", LP.about),
        Finding("dangling-references", LEARNER + "/attempt/97"),
    },
    "reference-outside-the-pack": {
        learner_shape("/decision/90", LP.forConcept),
        learner_shape("/decision/90", LP.chosenApproach),
        Finding("dangling-references", LEARNER + "/decision/90"),
    },
    # Further rules about what the engine records.
    "dangling-references": {
        Finding("dangling-references", LEARNER + "/attempt/96"),
        Finding(
            "dangling-references", LEARNER + "/mastery/fixture-differentiation/ghost"
        ),
    },
    "misattributed-misconception": {
        Finding("misattributed-misconceptions", LEARNER + "/attempt/95"),
    },
    "wrong-attempt-without-error-type": {
        learner_shape("/attempt/90", ONE_OF),
    },
    "slip-with-misconception": {
        learner_shape("/attempt/91", ONE_OF),
    },
    "conceptual-error-without-misconception": {
        learner_shape("/attempt/92", ONE_OF),
    },
    "right-answer-with-error-type": {
        learner_shape("/attempt/93", ONE_OF),
    },
    "right-answer-with-misconception": {
        learner_shape("/attempt/94", ONE_OF),
    },
    "probability-out-of-range": {
        learner_shape(
            "/mastery/fixture-differentiation/rational-powers", LP.probability
        ),
    },
    "duplicate-mastery-estimate": {
        Finding(
            "duplicate-learner-state",
            LEARNER + "/mastery/fixture-differentiation/power-rule",
        ),
        Finding(
            "duplicate-learner-state",
            LEARNER + "/mastery/fixture-differentiation/power-rule-again",
        ),
        Finding(
            "learner-iris",
            LEARNER + "/mastery/fixture-differentiation/power-rule-again",
        ),
    },
    "mastered-without-evidence": {
        learner_shape("/mastery/fixture-differentiation/rational-powers", ONE_OF),
    },
    "next-review-before-last": {
        learner_shape(
            "/memory/fixture-differentiation/rational-powers", LP.lastReviewedAt
        ),
    },
    "duplicate-memory-state": {
        Finding(
            "duplicate-learner-state",
            LEARNER + "/memory/fixture-differentiation/power-rule",
        ),
        Finding(
            "duplicate-learner-state",
            LEARNER + "/memory/fixture-differentiation/power-rule-again",
        ),
        Finding(
            "learner-iris", LEARNER + "/memory/fixture-differentiation/power-rule-again"
        ),
    },
    "correction-without-concept": {
        learner_shape("/correction/90", ONE_OF),
    },
    "chosen-approach-as-alternative": {
        learner_shape("/decision/3", LP.alternative),
    },
}


APPROACH_CASES: dict[str, set[Finding]] = {
    "approach-missing-dimension": {
        approach_shape("no-pacing", LP.pacing),
    },
    "review-in-the-approaches-graph": {
        Finding("approach-graph-strays", BASE + "approach/standing-review"),
        Finding("approach-graph-strays", BASE + "approach/standing-draft"),
        Finding("approach-graph-strays", BASE + "approach/someone"),
    },
    "approach-at-another-address": {
        Finding("approach-graph-strays", PACK + "approach/elsewhere"),
    },
    "approach-at-a-dot-segment-address": {
        Finding("approach-graph-strays", BASE + "approach/../learner/" + LEARNER_ID),
    },
    "approach-named-like-a-learner": {
        Finding("approach-graph-strays", BASE + "approach/" + LEARNER_ID),
    },
    "note-in-the-approaches-graph": {
        Finding("approach-graph-strays", BASE + "approach/note"),
    },
    "approach-address-ending-in-a-line-break": {
        Finding("approach-graph-strays", BASE + "approach/plain\n"),
    },
    "approach-setting-ending-in-a-line-break": {
        approach_shape("spaced-setting", LP.pacing),
        Finding("approach-graph-strays", BASE + "approach/spaced-setting"),
    },
}

CATALOG_CASES: dict[str, set[Finding]] = {
    "learner-in-the-catalog": {
        Finding("catalog-strays", LEARNER),
    },
    "two-live-versions": {
        Finding("catalog-strays", str(PACK_NODE)),
    },
    "live-version-of-another-pack": {
        Finding("catalog-strays", BASE + "pack/other-pack"),
    },
    "note-in-the-catalog": {
        Finding("catalog-strays", str(PACK_NODE)),
    },
    "live-version-not-published": {
        Finding("catalog-strays", BASE + "pack/another-pack"),
    },
    "pack-named-like-a-learner": {
        Finding("catalog-strays", BASE + "pack/" + LEARNER_ID),
    },
    "published-but-nothing-live": {
        Finding("catalog-strays", BASE + "pack/another-pack"),
    },
    "malformed-pack-address": {
        Finding("catalog-strays", BASE + "pack/Bad_Slug"),
    },
    "version-graph-address-in-the-middle": {
        Finding("catalog-strays", str(PACK_NODE)),
    },
    "published-version-of-another-pack": {
        Finding("catalog-strays", str(PACK_NODE)),
    },
    "version-graph-address-ending-in-a-line-break": {
        Finding("catalog-strays", BASE + "pack/another-pack"),
    },
    "another-relation-to-a-version-graph": {
        Finding("catalog-strays", str(PACK_NODE)),
    },
}

CASES: dict[GraphKind, dict[str, set[Finding]]] = {
    "pack": PACK_CASES,
    "learner": LEARNER_CASES,
    "approaches": APPROACH_CASES,
    "catalog": CATALOG_CASES,
}
ALL_CASES: list[tuple[GraphKind, str]] = [
    (into, name) for into, cases in CASES.items() for name in sorted(cases)
]


# A blank node has no address to expect, so these two are tested by hand below.
BLANK_NODE_CASES = {"blank-node-in-pack-graph", "blank-node-in-learner-graph"}


def test_every_broken_fixture_has_a_test() -> None:
    on_disk = sorted(path.stem for path in (FIXTURES / "broken").glob("*.ttl"))
    assert on_disk == sorted({name for _, name in ALL_CASES} | BLANK_NODE_CASES)


@pytest.mark.parametrize(
    ("into", "check", "pointer"),
    [
        ("pack", "pack-iris", PACK + "concept/power-rule"),
        ("learner", "learner-iris", LEARNER),
    ],
)
def test_nothing_is_left_without_an_address(
    into: GraphKind, check: str, pointer: str
) -> None:
    """A blank node is refused, and so is whatever points at it."""
    ds = load_dataset(f"blank-node-in-{into}-graph", into=into)
    found = {finding for finding in FINDINGS[into](ds) if finding.check == check}
    assert Finding(check, pointer) in found
    assert len(found) == 2
    other: GraphKind = "learner" if into == "pack" else "pack"
    assert FINDINGS[other](ds) == set()


@pytest.mark.parametrize(("into", "name"), ALL_CASES, ids=lambda value: str(value))
def test_broken_fixture_fails_only_its_own_check(into: GraphKind, name: str) -> None:
    """Exactly the expected findings in its own graph, and none anywhere else.

    One exception: a pack's shapes are read with the approaches graph, so
    a broken approach may also show up there.
    """
    ds = load_dataset(name, into=into)
    for kind, findings in FINDINGS.items():
        if kind == into:
            assert findings(ds) == CASES[into][name]
        elif (into, kind) != ("approaches", "pack"):
            assert findings(ds) == set(), kind


REVIEWED_KINDS = ("Topic", "Concept", "Misconception", "Question", "TeachingMaterial")


@pytest.mark.parametrize("kind", REVIEWED_KINDS)
def test_no_kind_of_content_is_published_unreviewed(kind: str) -> None:
    ds = load_dataset()
    pack = ds.graph(PACK_GRAPH)
    item = instances(pack, LP[kind])[0]
    pack.set((item, PROV.wasGeneratedBy, URIRef(PACK + "activity/draft")))
    assert pack_findings(ds) == {Finding("unreviewed-content", str(item))}


def test_learner_address_must_be_built_from_the_pseudonymous_id() -> None:
    ds = load_dataset()
    ds.graph(LEARNER_GRAPH).set(
        (URIRef(LEARNER), LP.pseudonymousId, Literal("l_someoneelse1"))
    )
    assert learner_findings(ds) == {Finding("learner-iris", LEARNER)}


def test_text_that_looks_like_a_learner_address_is_only_text() -> None:
    """What a learner types, or what a pack says, is never read as a pointer."""
    looks_like_a_pointer = Literal(OTHER_LEARNER + "/attempt/1")
    ds = load_dataset()
    ds.graph(LEARNER_GRAPH).set(
        (URIRef(LEARNER + "/attempt/1"), XAPI.response, looks_like_a_pointer)
    )
    ds.graph(PACK_GRAPH).set(
        (URIRef(PACK + "source/specification"), LP.passage, looks_like_a_pointer)
    )
    assert learner_findings(ds) == set()
    assert pack_findings(ds) == set()


# --------------------------------------------------------------------------
# The proposed-content graph
# --------------------------------------------------------------------------


def unreviewed(item: str) -> Finding:
    return Finding("unreviewed-content", PACK + item)


def test_drafted_content_is_checked_as_the_pack_it_would_become() -> None:
    """Live pack plus drafts must pass every check; only the publish check objects."""
    ds = load_dataset()
    candidate = as_default_graph(ds, PACK_GRAPH, PROPOSED_GRAPH)
    assert candidate_findings(candidate, ds) == {
        unreviewed("question/power-rule-apply")
    }


def test_a_draft_alone_is_not_a_whole_pack() -> None:
    """Why the proposed graph is never checked by itself: it points at the pack."""
    alone = as_default_graph(load_dataset(), PROPOSED_GRAPH)
    assert pack_shape("question/power-rule-apply", LP.assesses) in shacl_findings(alone)


def test_a_corrected_item_must_take_the_place_of_the_live_one() -> None:
    """Adding a correction to the live item is refused; replacing the item passes.

    How the candidate is put together is stage 03's job. This shows what
    the model asks of it.
    """
    ds = load_dataset()
    question = URIRef(PACK + "question/power-rule-recall")
    corrected = Literal("Differentiate y = x^5 with respect to x. (corrected)")
    draft = URIRef(PACK + "activity/draft-2")

    added = as_default_graph(ds, PACK_GRAPH, PROPOSED_GRAPH)
    added.add((question, LP.prompt, corrected))
    assert pack_shape("question/power-rule-recall", LP.prompt) in candidate_findings(
        added, ds
    )

    replaced = as_default_graph(ds, PACK_GRAPH, PROPOSED_GRAPH)
    replaced.set((question, LP.prompt, corrected))
    replaced.set((question, PROV.wasGeneratedBy, draft))
    assert candidate_findings(replaced, ds) == {
        unreviewed("question/power-rule-apply"),
        unreviewed("question/power-rule-recall"),
    }


def test_a_rejected_draft_stays_held_back() -> None:
    ds = load_dataset()
    candidate = as_default_graph(ds, PACK_GRAPH, PROPOSED_GRAPH)
    review = URIRef(PACK + "activity/review-of-draft-2")
    candidate.add((review, RDF.type, LP.ReviewActivity))
    candidate.add((review, PROV.wasAssociatedWith, URIRef(PACK + "agent/reviewer-a")))
    candidate.add((review, PROV.wasInformedBy, URIRef(PACK + "activity/draft-2")))
    candidate.add((review, LP.decision, LP.Rejected))
    candidate.add((review, PROV.endedAtTime, Literal(at(11, 21, 9, 0))))
    candidate.set(
        (URIRef(PACK + "question/power-rule-apply"), PROV.wasGeneratedBy, review)
    )
    assert candidate_findings(candidate, ds) == {
        unreviewed("question/power-rule-apply")
    }


# --------------------------------------------------------------------------
# Kinds of thing stay in their own graph
# --------------------------------------------------------------------------

PACK_KINDS = (
    "SubjectPack",
    "Topic",
    "Concept",
    "Misconception",
    "Question",
    "WrongAnswer",
    "TeachingMaterial",
    "ContentBlock",
    "Source",
    "DraftingActivity",
    "ReviewActivity",
)
LEARNER_KINDS = (
    "Learner",
    "Accommodation",
    "Attempt",
    "MasteryEstimate",
    "MemoryState",
    "Decision",
    "ProfileCorrection",
)
AGENT_KINDS = (PROV.Person, PROV.SoftwareAgent)
OTHER_KINDS = (PROV.Organization, PROV.Agent, SKOS.Collection, OWL.Class)


def kinds(*names: str) -> list[URIRef]:
    return [LP[name] for name in names]


def refused_as_stray(
    into: GraphKind, check: str, good: str, fresh: str, kind: URIRef
) -> None:
    """A kind that belongs elsewhere is refused on a good node and on a node of its own."""
    for node in (URIRef(good), URIRef(fresh)):
        ds = load_dataset()
        ds.graph(GRAPH_OF[into]).add((node, RDF.type, kind))
        assert Finding(check, str(node)) in FINDINGS[into](ds), node


@pytest.mark.parametrize(
    "kind", [*kinds(*LEARNER_KINDS, "TeachingApproach"), *OTHER_KINDS]
)
def test_a_pack_graph_refuses_kinds_that_belong_elsewhere(kind: URIRef) -> None:
    refused_as_stray(
        "pack",
        "pack-graph-strays",
        PACK + "source/teacher-notes",
        PACK + "source/misplaced",
        kind,
    )


@pytest.mark.parametrize(
    "kind", [*kinds(*PACK_KINDS, "TeachingApproach"), *AGENT_KINDS, *OTHER_KINDS]
)
def test_a_learner_graph_refuses_kinds_that_belong_elsewhere(kind: URIRef) -> None:
    refused_as_stray(
        "learner",
        "learner-graph-strays",
        LEARNER + "/attempt/1",
        LEARNER + "/attempt/99",
        kind,
    )


@pytest.mark.parametrize(
    "kind", [*kinds(*PACK_KINDS, *LEARNER_KINDS), *AGENT_KINDS, *OTHER_KINDS]
)
def test_the_approaches_graph_refuses_kinds_that_belong_elsewhere(kind: URIRef) -> None:
    refused_as_stray(
        "approaches",
        "approach-graph-strays",
        BASE + "approach/worked-example-first",
        BASE + "approach/misplaced",
        kind,
    )


# --------------------------------------------------------------------------
# A learner's records and the pack version they were written against
# --------------------------------------------------------------------------

# Learner records that point at pack content, each with a node of the wrong
# kind to point at instead.
WRONG_PACK_POINTERS: list[tuple[str, URIRef, str]] = [
    ("/attempt/1", LP.about, PACK + "concept/power-rule"),
    ("/attempt/2", LP.showedMisconception, PACK + "concept/power-rule"),
    ("/decision/1", LP.forConcept, PACK + "topic/finding-derivatives"),
    ("/decision/1", LP.chosenApproach, PACK + "concept/power-rule"),
    ("/decision/1", LP.alternative, PACK + "concept/power-rule"),
    ("/correction/1", LP.forConcept, PACK + "question/power-rule-recall"),
    (
        "/mastery/fixture-differentiation/power-rule",
        LP.forConcept,
        PACK + "source/teacher-notes",
    ),
    (
        "/memory/fixture-differentiation/power-rule",
        LP.forConcept,
        PACK + "source/teacher-notes",
    ),
]


@pytest.mark.parametrize(
    "case", WRONG_PACK_POINTERS, ids=lambda case: f"{case[0]}:{short(case[1])}"
)
def test_a_learner_record_must_point_at_the_right_kind_of_content(
    case: tuple[str, URIRef, str],
) -> None:
    node, path, wrong = case
    ds = load_dataset()
    ds.graph(LEARNER_GRAPH).set((URIRef(LEARNER + node), path, URIRef(wrong)))
    assert Finding("dangling-references", LEARNER + node) in learner_findings(ds)


def publish_next_version(ds: Dataset, without: URIRef) -> None:
    """Publish version 0.2.0 of the fixture pack, which drops one misconception.

    Version 0.1.0 stays where it is: a published version is never changed.
    """
    following = ds.graph(NEXT_PACK_GRAPH)
    for triple in ds.graph(PACK_GRAPH):
        if without not in triple:
            following.add(triple)
    following.set((PACK_NODE, LP.version, Literal("0.2.0")))
    catalog = ds.graph(CATALOG_GRAPH)
    catalog.add((PACK_NODE, LP.publishedGraph, NEXT_PACK_GRAPH))
    catalog.set((PACK_NODE, LP.liveGraph, NEXT_PACK_GRAPH))
    assert catalog_findings(ds) == set()


def against_next_version(ds: Dataset) -> set[Finding]:
    """The learner graph checked against version 0.2.0 of the pack."""
    world = as_default_graph(ds, LEARNER_GRAPH, NEXT_PACK_GRAPH, APPROACHES_GRAPH)
    return query_findings(world, "learner-pack-checks")


def test_republishing_a_pack_does_not_turn_a_learners_history_into_errors() -> None:
    """A record is checked against the pack version it names, and no other."""
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    attempt = URIRef(LEARNER + "/attempt/2")
    shown = learner.value(attempt, LP.showedMisconception)
    assert isinstance(shown, URIRef)
    assert learner.value(attempt, LP.packGraph) == PACK_GRAPH

    publish_next_version(ds, shown)
    assert learner_findings(ds) == set()

    # A record written against the new version may not point at what it dropped.
    learner.set((attempt, LP.packGraph, NEXT_PACK_GRAPH))
    assert learner_findings(ds) == set()
    assert against_next_version(ds) == {
        Finding("dangling-references", str(attempt)),
        Finding("misattributed-misconceptions", str(attempt)),
    }


def test_checking_against_a_version_no_record_names_is_refused() -> None:
    """The wrong pack version in view must not pass in silence."""
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    shown = learner.value(URIRef(LEARNER + "/attempt/2"), LP.showedMisconception)
    assert isinstance(shown, URIRef)
    publish_next_version(ds, shown)

    found = against_next_version(ds)
    assert {f.check for f in found} == {"no-pack-in-view"}
    assert len(found) == 29


def test_checking_against_another_pack_is_refused() -> None:
    """A pack that no record names must not pass in silence either."""
    ds = load_dataset()
    pack = ds.graph(PACK_GRAPH)
    pack.set((PACK_NODE, LP.slug, Literal("another-pack")))
    found = {f for f in learner_findings(ds) if f.check == "no-pack-in-view"}
    assert len(found) == 29


def test_a_correction_about_a_concept_must_name_a_pack_version() -> None:
    ds = load_dataset()
    correction = URIRef(LEARNER + "/correction/1")
    ds.graph(LEARNER_GRAPH).remove((correction, LP.packGraph, None))
    assert learner_findings(ds) == {Finding(SHAPES, str(correction), str(ONE_OF))}


NUMBERED_RECORDS = ("attempt", "decision", "correction", "accommodation")


@pytest.mark.parametrize("segment", NUMBERED_RECORDS)
def test_a_record_cannot_sit_at_an_address_that_is_not_a_number(segment: str) -> None:
    """Whatever kind of record: its address is the kind and a number."""
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    good = URIRef(f"{LEARNER}/{segment}/1")
    named = URIRef(f"{LEARNER}/{segment}/jane-smith-adhd")
    for _, path, value in list(learner.triples((good, None, None))):
        learner.add((named, path, value))
    for pointer, path, _ in list(learner.triples((None, None, good))):
        learner.add((pointer, path, named))
    assert Finding("learner-iris", str(named)) in learner_findings(ds)


# Each kind of thing in a pack, the part of its address that says so, and an
# address of the right form for some other kind.
KIND_ADDRESSES: list[tuple[URIRef, str, str]] = [
    (LP.Topic, "topic/misfiled", "concept/misfiled"),
    (LP.Concept, "concept/misfiled", "topic/misfiled"),
    (LP.Misconception, "misconception/misfiled", "concept/misfiled"),
    (LP.Question, "question/misfiled", "material/misfiled"),
    (LP.WrongAnswer, "question/misfiled/wrong/1", "question/misfiled"),
    (LP.TeachingMaterial, "material/misfiled", "question/misfiled"),
    (LP.ContentBlock, "material/misfiled/block/1", "material/misfiled"),
    (LP.Source, "source/misfiled", "activity/misfiled"),
    (LP.DraftingActivity, "activity/misfiled", "agent/misfiled"),
    (LP.ReviewActivity, "activity/misfiled", "agent/misfiled"),
    (PROV.Person, "agent/misfiled", "activity/misfiled"),
    (PROV.SoftwareAgent, "agent/misfiled", "source/misfiled"),
]


@pytest.mark.parametrize(
    ("kind", "right", "wrong"),
    KIND_ADDRESSES,
    ids=[str(kind).rsplit("#", 1)[-1] for kind, _, _ in KIND_ADDRESSES],
)
def test_every_kind_in_a_pack_has_its_own_form_of_address(
    kind: URIRef, right: str, wrong: str
) -> None:
    """Whatever else is wrong with a bare node, its address is judged by its kind."""
    ds = load_dataset()
    ds.graph(PACK_GRAPH).add((URIRef(PACK + right), RDF.type, kind))
    assert Finding("pack-iris", PACK + right) not in pack_findings(ds)

    ds = load_dataset()
    ds.graph(PACK_GRAPH).add((URIRef(PACK + wrong), RDF.type, kind))
    assert Finding("pack-iris", PACK + wrong) in pack_findings(ds)


def test_a_packs_address_is_built_from_its_slug() -> None:
    ds = load_dataset()
    ds.graph(PACK_GRAPH).set((PACK_NODE, LP.slug, Literal("another-slug")))
    assert Finding("pack-iris", str(PACK_NODE)) in pack_findings(ds)


MASTERY_FLAGS = ("canExplain", "canApply", "canRetain")


@pytest.mark.parametrize("flag", MASTERY_FLAGS)
def test_any_yes_on_a_mastery_estimate_needs_evidence(flag: str) -> None:
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    estimate = estimate_of("nature-of-stationary-points")
    for name in MASTERY_FLAGS:
        assert learner.value(estimate, LP[name]) == Literal(False)
    learner.remove((estimate, LP.evidence, None))
    assert learner_findings(ds) == set()
    learner.set((estimate, LP[flag], Literal(True)))
    assert learner_findings(ds) == {Finding(SHAPES, str(estimate), str(ONE_OF))}


def test_a_right_answer_cannot_be_a_conceptual_error() -> None:
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    attempt = URIRef(LEARNER + "/attempt/2")
    assert learner.value(attempt, LP.errorType) == LP.ConceptualError
    learner.set((attempt, XAPI.success, Literal(True)))
    assert learner_findings(ds) == {Finding(SHAPES, str(attempt), str(ONE_OF))}


def test_a_learner_graph_cannot_be_checked_against_a_pack_that_is_not_there() -> None:
    """With no pack in view the checks must object, not pass in silence."""
    ds = load_dataset()
    ds.graph(PACK_GRAPH).remove((None, None, None))
    found = {f for f in learner_findings(ds) if f.check == "no-pack-in-view"}
    assert len(found) == 29


POINTERS: list[tuple[str, URIRef]] = [
    ("/attempt/2", LP.about),
    ("/attempt/2", LP.showedMisconception),
    ("/attempt/2", LP.packGraph),
    ("/decision/1", LP.forConcept),
    ("/decision/1", LP.chosenApproach),
    ("/decision/1", LP.alternative),
    ("/correction/1", LP.forConcept),
    ("/correction/1", LP.packGraph),
]


@pytest.mark.parametrize(
    "case", POINTERS, ids=lambda case: f"{case[0]}:{short(case[1])}"
)
def test_a_pointer_with_a_line_break_in_it_is_refused(case: tuple[str, URIRef]) -> None:
    node, path = URIRef(LEARNER + case[0]), case[1]
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    good = learner.value(node, path)
    assert isinstance(good, URIRef)
    learner.set((node, path, URIRef(str(good) + "\n")))
    assert Finding("learner-iris", str(node)) in learner_findings(ds)


def test_a_learners_id_cannot_be_used_as_a_name_anywhere() -> None:
    """Names are letters, digits and hyphens; an id has an underscore.

    So no address in a pack, the approaches or the catalog can hold an id,
    whole or as part of a longer name, and a learner cannot point at
    another learner through one.
    """
    name = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
    for learner_id in (LEARNER_ID, LEARNER_ID + "-notes", "notes-" + LEARNER_ID):
        assert not name.fullmatch(learner_id)
    ds = load_dataset()
    other = OTHER_LEARNER.rsplit("/", 1)[-1]
    decision = URIRef(LEARNER + "/decision/1")
    ds.graph(LEARNER_GRAPH).add(
        (decision, LP.alternative, URIRef(BASE + "approach/" + other))
    )
    assert Finding(SHAPES, str(decision), str(LP.alternative)) in learner_findings(ds)


def test_every_record_that_points_at_pack_content_names_a_pack_version() -> None:
    learner = load_dataset().graph(LEARNER_GRAPH)
    pointers = (LP.about, LP.forConcept, LP.showedMisconception)
    pointing = {node for path in pointers for node in learner.subjects(path, None)}
    assert len(pointing) == 29
    for node in pointing:
        assert learner.value(node, LP.packGraph) == PACK_GRAPH, node


# --------------------------------------------------------------------------
# The learner map view
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MapRow:
    mastery: Decimal | None
    mastered: bool
    ready: bool
    next_review: datetime | None = None


def learner_map(ds: Dataset, *also: URIRef, of: str = LEARNER) -> dict[str, MapRow]:
    """The map of one learner, read over the pack graph and their own graph.

    ``also`` puts further graphs in view, which a caller should never do;
    the rows of each learner must still be their own.
    """
    world = as_default_graph(ds, PACK_GRAPH, LEARNER_GRAPH, *also)
    result: dict[str, MapRow] = {}
    for row in rows(world, QUERIES / "views" / "learner-map.rq"):
        if str(row["learner"]) != of:
            continue
        concept = str(row["concept"]).removeprefix(PACK + "concept/")
        assert concept not in result, f"{concept} appears twice in the map"
        assert isinstance(row["label"], Literal)
        mastery = row.get("mastery")
        mastered = row.get("mastered")
        ready = row.get("ready")
        next_review = row.get("nextReviewAt")
        assert isinstance(mastered, Literal) and isinstance(ready, Literal)
        when: datetime | None = None
        if next_review is not None:
            assert isinstance(next_review, Literal)
            parsed = next_review.toPython()
            assert isinstance(parsed, datetime)
            when = parsed
        result[concept] = MapRow(
            mastery=None if mastery is None else Decimal(str(mastery)),
            mastered=bool(mastered.toPython()),
            ready=bool(ready.toPython()),
            next_review=when,
        )
    return result


def at(month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


EXPECTED_MAP: dict[str, MapRow] = {
    # Mastered: can explain, apply and retain.
    "gradient-of-a-curve": MapRow(Decimal("0.97"), True, False, at(12, 19, 16, 2)),
    "first-principles": MapRow(Decimal("0.95"), True, False, at(12, 10, 16, 3)),
    "power-rule": MapRow(Decimal("0.96"), True, False, at(12, 23, 16, 4)),
    # Started but shaky; its one prerequisite is mastered, so it is ready to learn.
    "differentiating-polynomials": MapRow(
        Decimal("0.62"), False, True, at(11, 13, 16, 6)
    ),
    # Not started; its one prerequisite is mastered.
    "rational-powers": MapRow(None, mastered=False, ready=True),
    # Two prerequisites, only one of them mastered: not ready.
    "tangents-and-normals": MapRow(None, mastered=False, ready=False),
    # Not started; its prerequisite is not mastered.
    "stationary-points": MapRow(None, mastered=False, ready=False),
    # Tried in the diagnostic and missed; its prerequisite is not mastered.
    "nature-of-stationary-points": MapRow(Decimal("0.08"), mastered=False, ready=False),
}


def estimate_of(concept: str) -> URIRef:
    return URIRef(f"{LEARNER}/mastery/fixture-differentiation/{concept}")


def test_learner_map_shows_mastery_and_readiness() -> None:
    assert learner_map(load_dataset()) == EXPECTED_MAP


def test_learner_map_opens_concepts_when_the_last_prerequisite_is_mastered() -> None:
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    for flag in (LP.canExplain, LP.canApply, LP.canRetain):
        learner.set((estimate_of("differentiating-polynomials"), flag, Literal(True)))

    after = learner_map(ds)

    assert after["differentiating-polynomials"].mastered
    assert not after["differentiating-polynomials"].ready
    assert after["tangents-and-normals"].ready
    assert after["stationary-points"].ready
    assert not after["nature-of-stationary-points"].ready


def test_learner_map_needs_all_three_kinds_of_evidence() -> None:
    """Mastered means explain, apply and retain; any one missing is not mastered."""
    for flag in (LP.canExplain, LP.canApply, LP.canRetain):
        ds = load_dataset()
        ds.graph(LEARNER_GRAPH).set((estimate_of("power-rule"), flag, Literal(False)))
        after = learner_map(ds)
        assert not after["power-rule"].mastered
        assert after["power-rule"].ready
        assert not after["rational-powers"].ready


def test_learner_map_for_a_new_learner_offers_only_the_starting_concept() -> None:
    """A new learner's graph holds the learner and nothing they have done yet."""
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    for subject in set(learner.subjects()):
        if str(subject) != LEARNER:
            learner.remove((subject, None, None))
    learner.remove((URIRef(LEARNER), LP.accommodation, None))
    assert learner_findings(ds) == set()
    fresh = learner_map(ds)
    assert set(fresh) == set(EXPECTED_MAP)
    assert {name for name, row in fresh.items() if row.ready} == {"gradient-of-a-curve"}
    assert all(row.mastery is None and not row.mastered for row in fresh.values())


def test_learner_map_with_no_learner_in_view_is_empty() -> None:
    ds = load_dataset()
    ds.remove_graph(ds.graph(LEARNER_GRAPH))
    world = as_default_graph(ds, PACK_GRAPH, LEARNER_GRAPH)
    assert rows(world, QUERIES / "views" / "learner-map.rq") == []


def test_learner_map_never_mixes_two_learners() -> None:
    """A caller should put one learner graph in view. If two get in, each
    learner's rows are still built from their own records alone."""
    ds = load_dataset()
    other = URIRef(OTHER_LEARNER)
    other_graph = URIRef(BASE + "graph/learner/" + OTHER_LEARNER.rsplit("/", 1)[-1])
    theirs = ds.graph(other_graph)
    theirs.add((other, RDF.type, LP.Learner))
    estimate = URIRef(OTHER_LEARNER + "/mastery/fixture-differentiation/power-rule")
    theirs.add((estimate, RDF.type, LP.MasteryEstimate))
    theirs.add((estimate, LP.forLearner, other))
    theirs.add((estimate, LP.forConcept, URIRef(PACK + "concept/power-rule")))
    theirs.add((estimate, LP.probability, Literal(Decimal("0.11"))))
    for flag in (LP.canExplain, LP.canApply, LP.canRetain):
        theirs.add((estimate, flag, Literal(False)))

    assert learner_map(ds, other_graph) == EXPECTED_MAP

    second = learner_map(ds, other_graph, of=OTHER_LEARNER)
    assert set(second) == set(EXPECTED_MAP)
    assert second["power-rule"].mastery == Decimal("0.11")
    assert all(
        row.mastery is None for name, row in second.items() if name != "power-rule"
    )
    # Nothing the first learner has mastered opens a concept for the second.
    assert {name for name, row in second.items() if row.ready} == {
        "gradient-of-a-curve"
    }
    assert all(row.next_review is None for row in second.values())


# --------------------------------------------------------------------------
# Privacy: one learner, one graph
# --------------------------------------------------------------------------


def test_deleting_a_learner_is_dropping_one_graph() -> None:
    """True of the fixtures here. For other data the checks cover addresses:

    ``pack-iris`` keeps every address in a pack graph under the pack's own,
    ``approach-graph-strays`` and ``catalog-strays`` do the same for those
    graphs, and ``learner-iris`` keeps a learner graph from pointing at
    another learner (see the broken fixtures). No check reads free text, so
    keeping a learner's id out of the wording of pack content is the
    reviewer's job.
    """
    ds = load_dataset()
    assert any(LEARNER_ID in str(term) for quad in ds.quads() for term in quad)

    ds.remove_graph(ds.graph(LEARNER_GRAPH))

    left = [
        quad for quad in ds.quads() if any(LEARNER_ID in str(term) for term in quad)
    ]
    assert left == []
    assert pack_findings(ds) == approach_findings(ds) == catalog_findings(ds) == set()


def test_catalog_names_the_live_pack_graph() -> None:
    catalog = load_dataset().graph(CATALOG_GRAPH)
    pack = URIRef(BASE + "pack/fixture-differentiation")
    assert list(catalog.objects(pack, LP.liveGraph)) == [PACK_GRAPH]


# --------------------------------------------------------------------------
# The ontology
# --------------------------------------------------------------------------

# Every class in the spec's data model, and what the spec says it is based on.
SPEC_CLASSES: dict[str, URIRef | None] = {
    "Concept": SKOS.Concept,
    "Misconception": None,
    "Question": None,
    "TeachingApproach": None,
    "TeachingMaterial": None,
    "Source": PROV.Entity,
    "ReviewActivity": PROV.Activity,
    "Learner": PROV.Agent,
    "Attempt": XAPI.Statement,
    "MasteryEstimate": None,
    "MemoryState": None,
    "Decision": PROV.Activity,
}

# Every relation of our own in the spec's data model: name -> (domain, range).
SPEC_RELATIONS: dict[str, tuple[str, str]] = {
    "requires": ("Concept", "Concept"),
    "misconceptionOf": ("Misconception", "Concept"),
    "assesses": ("Question", "Concept"),
    "reveals": ("WrongAnswer", "Misconception"),
    "teaches": ("TeachingMaterial", "Concept"),
    "using": ("TeachingMaterial", "TeachingApproach"),
    "about": ("Attempt", "Question"),
    "by": ("Attempt", "Learner"),
    "during": ("Attempt", "Decision"),
}

PROPERTY_TYPES = (OWL.ObjectProperty, OWL.DatatypeProperty)


def lp_terms(graph: Graph) -> set[URIRef]:
    return {
        term
        for triple in graph
        for term in triple
        if isinstance(term, URIRef) and term.startswith(str(LP))
    }


def data_classes(ontology: Graph) -> set[URIRef]:
    """The classes that data is written as.

    Left out: the abstract parent of all content items, and the classes whose
    members are a fixed list of values declared in the ontology itself.
    """
    classes = {
        c for c in ontology.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)
    }
    value_classes = {c for c in classes if (None, RDF.type, c) in ontology}
    return classes - value_classes - {LP.ContentItem}


def declared_terms(ontology: Graph) -> set[URIRef]:
    return {
        subject
        for subject in ontology.subjects(RDF.type, None)
        if isinstance(subject, URIRef) and subject.startswith(str(LP))
    }


def properties(ontology: Graph) -> set[URIRef]:
    return {
        p
        for kind in PROPERTY_TYPES
        for p in ontology.subjects(RDF.type, kind)
        if isinstance(p, URIRef)
    }


def test_spec_classes_are_declared_on_the_vocabulary_the_spec_names() -> None:
    ontology = load_turtle("ontology.ttl")
    for name, parent in SPEC_CLASSES.items():
        assert (LP[name], RDF.type, OWL.Class) in ontology, name
        if parent is not None:
            assert (LP[name], RDFS.subClassOf, parent) in ontology, name


def test_spec_relations_are_declared_with_domain_and_range() -> None:
    ontology = load_turtle("ontology.ttl")
    for name, (domain, range_) in SPEC_RELATIONS.items():
        assert (LP[name], RDF.type, OWL.ObjectProperty) in ontology, name
        assert (LP[name], RDFS.domain, LP[domain]) in ontology, name
        assert (LP[name], RDFS.range, LP[range_]) in ontology, name


def test_every_term_has_one_label_and_a_one_line_definition() -> None:
    ontology = load_turtle("ontology.ttl")
    terms = declared_terms(ontology)
    assert len(terms) > len(SPEC_CLASSES) + len(SPEC_RELATIONS)
    for term in sorted(terms):
        labels = list(ontology.objects(term, RDFS.label))
        definitions = list(ontology.objects(term, SKOS.definition))
        assert len(labels) == 1, f"{term} needs exactly one rdfs:label"
        assert len(definitions) == 1, f"{term} needs exactly one skos:definition"
        assert "\n" not in str(definitions[0]), (
            f"{term}: the definition must be one line"
        )
        assert str(definitions[0]).strip(), term


def test_ontology_uses_one_namespace_for_our_own_terms() -> None:
    ontology = load_turtle("ontology.ttl")
    ours = {s for s in ontology.subjects(RDF.type, None) if isinstance(s, URIRef)}
    foreign = {
        s for s in ours if not s.startswith(str(LP)) and s != URIRef(BASE + "ontology")
    }
    assert foreign == set(), (
        "the ontology must not declare terms in someone else's namespace"
    )


def test_nothing_uses_a_term_the_ontology_does_not_declare() -> None:
    """A misspelt lp: term in a fixture, a shape or a query is caught here."""
    declared = declared_terms(load_turtle("ontology.ttl"))
    used: dict[str, set[URIRef]] = {
        "shapes.ttl": lp_terms(load_turtle("shapes.ttl")),
    }
    for fixture in sorted((FIXTURES / "good").glob("*.ttl")):
        graph = Graph()
        graph.parse(fixture, format="turtle")
        used[fixture.name] = lp_terms(graph)
    for query in sorted(QUERIES.rglob("*.rq")):
        text = query.read_text(encoding="utf-8")
        used[query.name] = {
            LP[name] for name in re.findall(r"\blp:([A-Za-z0-9]+)", text)
        }
    assert len(used) > 15
    for where, terms in used.items():
        assert terms - declared == set(), f"{where} uses undeclared terms"


def test_good_fixtures_use_every_class_and_property() -> None:
    """If the fixtures skip a term, no test proves the model can hold it."""
    ontology = load_turtle("ontology.ttl")
    ds = load_dataset()
    world = as_default_graph(
        ds, PACK_GRAPH, APPROACHES_GRAPH, LEARNER_GRAPH, CATALOG_GRAPH
    )
    instantiated = {o for o in world.objects(None, RDF.type) if isinstance(o, URIRef)}
    assert data_classes(ontology) - instantiated == set()
    used = {p for p in world.predicates() if isinstance(p, URIRef)}
    assert properties(ontology) - used == set()


# --------------------------------------------------------------------------
# The shapes say what this list says
# --------------------------------------------------------------------------
#
# Written by hand from the spec, not read from shapes.ttl: if a rule is
# dropped from the shapes, or a field is added, this list no longer matches.
# For each kind of thing: every field it may hold, and how many values.
#
#   "1"   exactly one      "1+"  one or more
#   "?"   none or one      "*"   any number

PROVENANCE = {"prov:wasDerivedFrom": "1+", "prov:wasGeneratedBy": "1"}
AGENT = {"rdfs:label": "1"}

EXPECTED_FIELDS: dict[str, dict[str, str]] = {
    "lp:SubjectPack": {"skos:prefLabel": "1", "lp:slug": "1", "lp:version": "1"},
    "lp:Topic": {
        "skos:prefLabel": "1",
        "skos:inScheme": "1",
        "skos:broader": "?",
        **PROVENANCE,
    },
    "lp:Concept": {
        "skos:prefLabel": "1",
        "skos:definition": "1",
        "skos:inScheme": "1",
        "skos:broader": "1+",
        "lp:requires": "*",
        **PROVENANCE,
    },
    "lp:Misconception": {
        "skos:prefLabel": "1",
        "skos:definition": "1",
        "lp:misconceptionOf": "1",
        **PROVENANCE,
    },
    "lp:Question": {
        "lp:prompt": "1",
        "lp:correctAnswer": "1",
        "lp:difficulty": "1",
        "lp:questionType": "1",
        "lp:assesses": "1+",
        "lp:hasWrongAnswer": "*",
        **PROVENANCE,
    },
    "lp:WrongAnswer": {"lp:answerText": "1", "lp:reveals": "*"},
    "lp:TeachingMaterial": {
        "lp:teaches": "1",
        "lp:using": "1",
        "lp:materialType": "1",
        "lp:hasBlock": "1+",
        **PROVENANCE,
    },
    "lp:ContentBlock": {"lp:blockOrder": "1", "lp:blockKind": "1", "lp:blockBody": "1"},
    "lp:TeachingApproach": {
        "skos:prefLabel": "1",
        "lp:startsFrom": "1",
        "lp:stepSize": "1",
        "lp:dialogueStyle": "1",
        "lp:usesInterestAnalogies": "1",
        "lp:usesContrastingCases": "1",
        "lp:usesErroneousExamples": "1",
        "lp:interleavingDose": "1",
        "lp:pacing": "1",
        "lp:sessionLength": "1",
    },
    "lp:Source": {"lp:citation": "1", "lp:licence": "1", "lp:passage": "1"},
    "lp:DraftingActivity": {"prov:wasAssociatedWith": "1+", "prov:endedAtTime": "1"},
    "lp:ReviewActivity": {
        "prov:wasAssociatedWith": "1+",
        "prov:endedAtTime": "1",
        "prov:wasInformedBy": "1",
        "lp:decision": "1",
    },
    "prov:Person": AGENT,
    "prov:SoftwareAgent": AGENT,
    # The whole of what privacy.md lets a learner graph say about a person.
    "lp:Learner": {
        "lp:pseudonymousId": "1",
        "lp:ageBand": "1",
        "lp:statedInterest": "*",
        "lp:accommodation": "*",
    },
    "lp:Accommodation": {"lp:accommodationType": "1", "lp:setBy": "1", "lp:setAt": "1"},
    "lp:Attempt": {
        "lp:packGraph": "1",
        "lp:by": "1",
        "lp:about": "1",
        "lp:during": "?",
        "xapi:timeStamp": "1",
        "xapi:response": "1",
        "xapi:success": "1",
        "xapi:duration": "1",
        "lp:confidence": "?",
        "lp:hintsUsed": "1",
        "lp:explanationScore": "?",
        "lp:errorType": "?",
        "lp:showedMisconception": "*",
    },
    "lp:MasteryEstimate": {
        "lp:packGraph": "1",
        "lp:forLearner": "1",
        "lp:forConcept": "1",
        "lp:probability": "1",
        "lp:canExplain": "1",
        "lp:canApply": "1",
        "lp:canRetain": "1",
        "lp:estimatedAt": "1",
        "lp:evidence": "*",
    },
    "lp:MemoryState": {
        "lp:packGraph": "1",
        "lp:forLearner": "1",
        "lp:forConcept": "1",
        "lp:stability": "1",
        "lp:memoryDifficulty": "1",
        "lp:lastReviewedAt": "?",
        "lp:nextReviewAt": "1",
    },
    "lp:Decision": {
        "lp:packGraph": "1",
        "lp:forLearner": "1",
        "lp:forConcept": "1",
        "lp:chosenApproach": "1",
        "lp:alternative": "*",
        "lp:propensity": "?",
        "lp:why": "1",
        "lp:reward": "?",
        "prov:endedAtTime": "1",
    },
    "lp:ProfileCorrection": {
        "lp:forLearner": "1",
        "lp:forConcept": "?",
        "lp:packGraph": "?",
        "lp:correctionKind": "1",
        "lp:statement": "1",
        "lp:correctedAt": "1",
    },
}

PREFIXES: dict[str, str] = {
    "lp": str(LP),
    "skos": str(SKOS),
    "prov": str(PROV),
    "rdfs": str(RDFS),
    "xapi": str(XAPI),
}


def short(term: Node) -> str:
    text = str(term)
    for prefix, namespace in PREFIXES.items():
        if text.startswith(namespace):
            return f"{prefix}:{text.removeprefix(namespace)}"
    return text


def full(name: str) -> URIRef:
    prefix, local = name.split(":", 1)
    return URIRef(PREFIXES[prefix] + local)


def how_many(shapes: Graph, field: Node) -> str:
    least = shapes.value(field, SH.minCount)
    most = shapes.value(field, SH.maxCount)
    required = least is not None and int(str(least)) == 1
    single = most is not None and int(str(most)) == 1
    assert least is None or required, "a count this list cannot express"
    assert most is None or single, "a count this list cannot express"
    if required:
        return "1" if single else "1+"
    return "?" if single else "*"


def fields_in_shapes(shapes: Graph) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for shape, target in shapes.subject_objects(SH.targetClass):
        fields: dict[str, str] = {}
        for field in shapes.objects(shape, SH.property):
            path = shapes.value(field, SH.path)
            if isinstance(path, URIRef):
                assert short(path) not in fields, f"{shape} lists {path} twice"
                fields[short(path)] = how_many(shapes, field)
        found[short(target)] = fields
    return found


def test_shapes_hold_exactly_the_fields_listed_here() -> None:
    assert fields_in_shapes(load_turtle("shapes.ttl")) == EXPECTED_FIELDS


def test_every_shape_is_closed() -> None:
    shapes = load_turtle("shapes.ttl")
    targeting = set(shapes.subjects(SH.targetClass, None))
    assert len(targeting) == 20
    for shape in targeting:
        assert (shape, SH.closed, Literal(True)) in shapes, f"{shape} must be closed"
        ignored = shapes.value(shape, SH.ignoredProperties)
        assert ignored is not None
        assert list(shapes.items(ignored)) == [RDF.type], (
            f"{shape} may ignore rdf:type only"
        )


def test_every_class_and_property_of_the_ontology_has_a_shape() -> None:
    """Data of a class with no shape would go in unchecked."""
    ontology = load_turtle("ontology.ttl")
    targets = {full(name) for name in EXPECTED_FIELDS}
    assert data_classes(ontology) - targets == set()
    constrained = {full(path) for fields in EXPECTED_FIELDS.values() for path in fields}
    # The catalog graph has no shapes: catalog-strays.rq checks its two relations.
    assert properties(ontology) - constrained == {LP.liveGraph, LP.publishedGraph}


def test_each_fixed_list_in_the_shapes_matches_the_ontology() -> None:
    """A fixed list names declared members of one value class.

    It names all of them, except where a rule narrows the list on purpose
    (the error types allowed for a wrong answer that is not conceptual).
    """
    ontology = load_turtle("ontology.ttl")
    shapes = load_turtle("shapes.ttl")
    lists = list(shapes.objects(None, SH["in"]))
    assert len(lists) >= 15
    whole = 0
    for head in lists:
        allowed = set(shapes.items(head))
        kinds = {
            kind for value in allowed for kind in ontology.objects(value, RDF.type)
        }
        assert len(kinds) == 1, (
            f"a fixed list mixes value classes: {sorted(map(str, allowed))}"
        )
        (kind,) = kinds
        members = set(ontology.subjects(RDF.type, kind))
        if allowed == members:
            whole += 1
        else:
            assert allowed == {LP.Slip, LP.Unclassified}
    assert whole == len(lists) - 1


# --------------------------------------------------------------------------
# Every field rule bites
# --------------------------------------------------------------------------
#
# For every field in the list above: take a conforming node from the good
# fixtures, spoil that one field, and the validator must object to exactly
# that field, for the right reason.


@dataclass(frozen=True)
class FieldRule:
    """One field of one kind of thing, with a conforming node to spoil."""

    graph: URIRef
    node: URIRef
    path: URIRef
    count: str

    def __str__(self) -> str:
        return f"{short(self.node).rsplit('/', 2)[-2]}:{short(self.path)}"


def holder(
    ds: Dataset, kind: URIRef, path: URIRef | None = None
) -> tuple[URIRef, URIRef]:
    """A fixture node of this kind (with this field set), and the graph it is in."""
    for name in (PACK_GRAPH, APPROACHES_GRAPH, LEARNER_GRAPH):
        for node in instances(ds.graph(name), kind):
            if path is None or (node, path, None) in ds.graph(name):
                return name, node
    raise AssertionError(f"no fixture node of kind {kind} has {path}")


def field_rules() -> list[FieldRule]:
    ds = load_dataset()
    rules: list[FieldRule] = []
    for kind, fields in EXPECTED_FIELDS.items():
        for path, count in fields.items():
            graph, node = holder(ds, full(kind), full(path))
            rules.append(FieldRule(graph, node, full(path), count))
    return rules


FIELD_RULES = field_rules()
NONSENSE = Literal("2020", datatype=XSD_NS.gYear)
COUNT_RULES = {str(MIN_COUNT), str(MAX_COUNT)}


def world_of(ds: Dataset, graph: URIRef) -> Graph:
    """The graphs a node's own graph is validated with."""
    if graph == LEARNER_GRAPH:
        return as_default_graph(ds, LEARNER_GRAPH)
    return as_default_graph(ds, PACK_GRAPH, APPROACHES_GRAPH)


def broken_rules(ds: Dataset, graph: URIRef, node: URIRef, path: URIRef) -> set[str]:
    """Which rules the spoiled field broke, by SHACL constraint component."""
    return {
        result.rule
        for result in shacl_results(world_of(ds, graph))
        if result.node == str(node) and result.where == str(path)
    }


def test_field_rules_cover_the_model() -> None:
    assert len(FIELD_RULES) == sum(len(fields) for fields in EXPECTED_FIELDS.values())
    assert len(FIELD_RULES) > 100


@pytest.mark.parametrize("rule", FIELD_RULES, ids=str)
def test_a_wrong_kind_of_value_is_refused(rule: FieldRule) -> None:
    ds = load_dataset()
    graph = ds.graph(rule.graph)
    graph.remove((rule.node, rule.path, None))
    graph.add((rule.node, rule.path, NONSENSE))
    # Refused for what the value is, not for how many values there are.
    assert broken_rules(ds, rule.graph, rule.node, rule.path) - COUNT_RULES != set()


# Relations between nodes of one graph, each with an existing node of the
# wrong kind to point at. A literal is refused by any rule about addresses;
# only a rule about kinds refuses these.
CONTENT = (
    "topic/finding-derivatives",
    "concept/power-rule",
    "misconception/power-keeps-power",
    "question/power-rule-recall",
    "material/power-rule-worked-example",
)
WRONG_POINTERS: list[tuple[str, URIRef, str]] = [
    (PACK + "topic/finding-derivatives", SKOS.broader, PACK + "concept/power-rule"),
    (PACK + "topic/finding-derivatives", SKOS.inScheme, PACK + "topic/differentiation"),
    (PACK + "concept/power-rule", SKOS.broader, PACK + "concept/first-principles"),
    (PACK + "concept/power-rule", SKOS.inScheme, PACK + "topic/differentiation"),
    (PACK + "concept/power-rule", LP.requires, PACK + "question/power-rule-recall"),
    (
        PACK + "misconception/power-keeps-power",
        LP.misconceptionOf,
        PACK + "topic/differentiation",
    ),
    (
        PACK + "question/power-rule-recall",
        LP.assesses,
        PACK + "misconception/power-keeps-power",
    ),
    (
        PACK + "question/power-rule-recall",
        LP.hasWrongAnswer,
        PACK + "material/power-rule-worked-example/block/1",
    ),
    (
        PACK + "question/power-rule-recall/wrong/1",
        LP.reveals,
        PACK + "concept/power-rule",
    ),
    (
        PACK + "material/power-rule-worked-example",
        LP.teaches,
        PACK + "topic/differentiation",
    ),
    (
        PACK + "material/power-rule-worked-example",
        LP.using,
        PACK + "concept/power-rule",
    ),
    (
        PACK + "material/power-rule-worked-example",
        LP.hasBlock,
        PACK + "question/power-rule-recall/wrong/1",
    ),
    *(
        (PACK + item, PROV.wasDerivedFrom, PACK + "concept/first-principles")
        for item in CONTENT
    ),
    *(
        (PACK + item, PROV.wasGeneratedBy, PACK + "source/teacher-notes")
        for item in CONTENT
    ),
    (PACK + "activity/draft", PROV.wasAssociatedWith, PACK + "source/teacher-notes"),
    (
        PACK + "activity/review-accepted",
        PROV.wasAssociatedWith,
        PACK + "agent/drafting-model",
    ),
    (
        PACK + "activity/review-accepted",
        PROV.wasInformedBy,
        PACK + "activity/review-edited",
    ),
    (LEARNER, LP.accommodation, LEARNER + "/attempt/1"),
    (LEARNER + "/attempt/2", LP.by, LEARNER + "/decision/1"),
    (LEARNER + "/attempt/2", LP.during, LEARNER + "/attempt/1"),
    (LEARNER + "/decision/1", LP.forLearner, LEARNER + "/attempt/1"),
    (LEARNER + "/correction/1", LP.forLearner, LEARNER + "/attempt/1"),
    (
        LEARNER + "/mastery/fixture-differentiation/power-rule",
        LP.forLearner,
        LEARNER + "/attempt/1",
    ),
    (
        LEARNER + "/mastery/fixture-differentiation/power-rule",
        LP.evidence,
        LEARNER + "/decision/1",
    ),
    (
        LEARNER + "/memory/fixture-differentiation/power-rule",
        LP.forLearner,
        LEARNER + "/attempt/1",
    ),
]
KIND_RULES = {str(SH.ClassConstraintComponent), str(SH.OrConstraintComponent)}


def wrong_pointer_id(case: tuple[str, URIRef, str]) -> str:
    return f"{case[0].removeprefix(BASE)}:{short(case[1])}"


@pytest.mark.parametrize("case", WRONG_POINTERS, ids=wrong_pointer_id)
def test_a_pointer_to_the_wrong_kind_of_node_is_refused(
    case: tuple[str, URIRef, str],
) -> None:
    node, path, wrong = URIRef(case[0]), case[1], URIRef(case[2])
    ds = load_dataset()
    graph = LEARNER_GRAPH if str(node).startswith(LEARNER) else PACK_GRAPH
    assert (wrong, RDF.type, None) in ds.graph(graph), "the wrong node must exist"
    ds.graph(graph).set((node, path, wrong))
    assert broken_rules(ds, graph, node, path) & KIND_RULES != set()


@pytest.mark.parametrize(
    "rule", [r for r in FIELD_RULES if r.count in ("1", "1+")], ids=str
)
def test_a_missing_required_field_is_refused(rule: FieldRule) -> None:
    ds = load_dataset()
    ds.graph(rule.graph).remove((rule.node, rule.path, None))
    assert str(MIN_COUNT) in broken_rules(ds, rule.graph, rule.node, rule.path)


@pytest.mark.parametrize(
    "rule", [r for r in FIELD_RULES if r.count in ("1", "?")], ids=str
)
def test_a_second_value_for_a_single_field_is_refused(rule: FieldRule) -> None:
    ds = load_dataset()
    graph = ds.graph(rule.graph)
    assert len(list(graph.objects(rule.node, rule.path))) == 1
    graph.add((rule.node, rule.path, NONSENSE))
    assert str(MAX_COUNT) in broken_rules(ds, rule.graph, rule.node, rule.path)


@pytest.mark.parametrize("kind", list(EXPECTED_FIELDS))
def test_every_kind_of_node_refuses_a_field_it_does_not_list(kind: str) -> None:
    ds = load_dataset()
    graph, node = holder(ds, full(kind))
    ds.graph(graph).add((node, LP.notAField, Literal("anything")))
    assert shacl_findings(world_of(ds, graph)) == {
        Finding(SHAPES, str(node), str(LP.notAField))
    }


# --------------------------------------------------------------------------
# Every value rule bites
# --------------------------------------------------------------------------
#
# Values of the right type that the model still refuses: out of range, too
# long, the wrong pattern, an address outside the pack. Written by hand, so
# that loosening a range or a pattern in shapes.ttl fails a test.


def text(value: str) -> Literal:
    return Literal(value)


def number(value: str) -> Literal:
    return Literal(value, datatype=XSD_NS.decimal)


def whole(value: int) -> Literal:
    return Literal(value)


BAD_VALUES: list[tuple[str, str, Node]] = [
    ("lp:SubjectPack", "lp:slug", text("Fixture Differentiation")),
    ("lp:SubjectPack", "lp:slug", text("fixture-differentiation\n")),
    ("lp:SubjectPack", "lp:version", text("1.0")),
    ("lp:SubjectPack", "lp:version", text("0.1.0\n")),
    ("lp:SubjectPack", "skos:prefLabel", text("")),
    ("lp:Concept", "skos:prefLabel", text("")),
    ("lp:Concept", "skos:definition", text("")),
    ("lp:Question", "lp:prompt", text("")),
    ("lp:Question", "lp:correctAnswer", text("")),
    ("lp:Question", "lp:difficulty", whole(0)),
    ("lp:Question", "lp:difficulty", whole(6)),
    ("lp:WrongAnswer", "lp:answerText", text("")),
    ("lp:ContentBlock", "lp:blockOrder", whole(0)),
    ("lp:ContentBlock", "lp:blockKind", text("Worked Step")),
    ("lp:ContentBlock", "lp:blockKind", text("text\n")),
    ("lp:ContentBlock", "lp:blockBody", text("")),
    ("lp:Source", "lp:citation", text("")),
    ("lp:Source", "lp:licence", text("")),
    ("lp:Source", "lp:passage", text("")),
    ("lp:Source", "lp:citation", text(" ")),
    ("prov:Person", "rdfs:label", text("")),
    ("prov:Person", "rdfs:label", text("  ")),
    ("lp:Learner", "lp:pseudonymousId", text("alex.example@school.example")),
    ("lp:Learner", "lp:pseudonymousId", text("Alex Example")),
    ("lp:Learner", "lp:pseudonymousId", text("l_short")),
    ("lp:Learner", "lp:pseudonymousId", text("l-7f3k9q2m")),
    ("lp:Learner", "lp:pseudonymousId", text("l_7f3k9q2m-notes")),
    ("lp:Learner", "lp:pseudonymousId", text("l_7f3k9q2m\n")),
    ("lp:Learner", "lp:statedInterest", text("")),
    ("lp:Learner", "lp:statedInterest", text("x" * 61)),
    (
        "lp:DraftingActivity",
        "prov:endedAtTime",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:ReviewActivity",
        "prov:endedAtTime",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:Accommodation",
        "lp:setAt",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:Attempt",
        "xapi:timeStamp",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:MasteryEstimate",
        "lp:estimatedAt",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:MemoryState",
        "lp:lastReviewedAt",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:MemoryState",
        "lp:nextReviewAt",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:Decision",
        "prov:endedAtTime",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    (
        "lp:ProfileCorrection",
        "lp:correctedAt",
        Literal("2026-11-12T16:20:00", datatype=XSD_NS.dateTime),
    ),
    ("lp:Attempt", "lp:about", URIRef("urn:something:else")),
    (
        "lp:Attempt",
        "lp:about",
        URIRef(PACK + "question/../../../learner/l_2b8d4w6x/attempt/1"),
    ),
    ("lp:Attempt", "lp:about", URIRef(PACK + "concept/power-rule")),
    ("lp:Attempt", "lp:showedMisconception", URIRef(PACK + "misconception/%2E%2E/x")),
    (
        "lp:MasteryEstimate",
        "lp:forConcept",
        URIRef(PACK + "concept/../../../learner/l_2b8d4w6x"),
    ),
    ("lp:MemoryState", "lp:forConcept", URIRef(BASE + "pack/Diagnosed_ADHD/concept/x")),
    ("lp:Decision", "lp:forConcept", URIRef(PACK + "question/power-rule-recall")),
    (
        "lp:Decision",
        "lp:chosenApproach",
        URIRef(BASE + "approach/../learner/l_2b8d4w6x"),
    ),
    ("lp:Decision", "lp:alternative", URIRef(BASE + "approach/Jane_Smith")),
    ("lp:Attempt", "lp:about", URIRef(OTHER_LEARNER + "/attempt/1")),
    ("lp:Attempt", "lp:packGraph", URIRef(BASE + "graph/learner/l_2b8d4w6x")),
    (
        "lp:Attempt",
        "lp:packGraph",
        URIRef(BASE + "graph/pack/fixture-differentiation/latest"),
    ),
    ("lp:Attempt", "lp:packGraph", URIRef(str(PACK_NODE))),
    ("lp:Attempt", "xapi:duration", Literal("-PT21S", datatype=XSD_NS.duration)),
    ("lp:Attempt", "lp:confidence", number("-0.1")),
    ("lp:Attempt", "lp:confidence", number("1.1")),
    ("lp:Attempt", "lp:hintsUsed", whole(-1)),
    ("lp:Attempt", "lp:explanationScore", number("-0.1")),
    ("lp:Attempt", "lp:explanationScore", number("1.1")),
    ("lp:Attempt", "lp:showedMisconception", URIRef("urn:diagnosis:something")),
    ("lp:MasteryEstimate", "lp:probability", number("-0.1")),
    ("lp:MasteryEstimate", "lp:probability", number("1.1")),
    ("lp:MasteryEstimate", "lp:forConcept", URIRef("mailto:someone@school.example")),
    ("lp:MemoryState", "lp:stability", number("0")),
    ("lp:MemoryState", "lp:memoryDifficulty", number("0.9")),
    ("lp:MemoryState", "lp:memoryDifficulty", number("10.1")),
    ("lp:Decision", "lp:chosenApproach", URIRef(PACK + "concept/power-rule")),
    ("lp:Decision", "lp:alternative", URIRef("urn:condition:something")),
    ("lp:Decision", "lp:propensity", number("0")),
    ("lp:Decision", "lp:propensity", number("1.1")),
    ("lp:Decision", "lp:why", text("")),
    ("lp:ProfileCorrection", "lp:forConcept", URIRef("urn:something:else")),
    ("lp:ProfileCorrection", "lp:packGraph", URIRef(BASE + "graph/learner/l_2b8d4w6x")),
    ("lp:ProfileCorrection", "lp:statement", text("")),
    ("lp:ProfileCorrection", "lp:statement", text("x" * 501)),
]


DECIMAL_FIELDS = [
    ("lp:Attempt", "lp:confidence"),
    ("lp:Attempt", "lp:explanationScore"),
    ("lp:MasteryEstimate", "lp:probability"),
    ("lp:MemoryState", "lp:stability"),
    ("lp:MemoryState", "lp:memoryDifficulty"),
    ("lp:Decision", "lp:propensity"),
    ("lp:Decision", "lp:reward"),
]
NOT_NUMBERS = ("NaN", "Infinity", "-Infinity", "sNaN")


@pytest.mark.parametrize("field", DECIMAL_FIELDS, ids=lambda field: field[1])
@pytest.mark.parametrize("written", NOT_NUMBERS)
def test_what_is_not_a_number_is_never_accepted(
    field: tuple[str, str], written: str
) -> None:
    """Refused by the shapes, or the validator fails; a failure is a refusal too."""
    kind, path = field
    ds = load_dataset()
    graph, node = holder(ds, full(kind), full(path))
    ds.graph(graph).set((node, full(path), Literal(written, datatype=XSD_NS.decimal)))
    try:
        broken = broken_rules(ds, graph, node, full(path))
    except ArithmeticError:
        return
    assert str(SH.PatternConstraintComponent) in broken


def bad_value_id(case: tuple[str, str, Node]) -> str:
    return f"{case[0]}.{case[1]}={str(case[2])[:24]!r}"


@pytest.mark.parametrize("case", BAD_VALUES, ids=bad_value_id)
def test_a_value_the_model_does_not_allow_is_refused(
    case: tuple[str, str, Node],
) -> None:
    kind, path, bad = case
    ds = load_dataset()
    graph, node = holder(ds, full(kind), full(path))
    ds.graph(graph).remove((node, full(path), None))
    ds.graph(graph).add((node, full(path), bad))
    assert broken_rules(ds, graph, node, full(path)) - COUNT_RULES != set()


def test_a_float_is_not_a_decimal() -> None:
    """Numbers are xsd:decimal. A Python float would be stored as xsd:double."""
    ds = load_dataset()
    ds.graph(LEARNER_GRAPH).set(
        (estimate_of("power-rule"), LP.probability, Literal(0.96))
    )
    assert learner_findings(ds) == {
        Finding(SHAPES, str(estimate_of("power-rule")), str(LP.probability))
    }
