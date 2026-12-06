"""Tests for the stage 02 data model.

Run from the workspace root:

    uv run pytest stages/02_data-model/output
    uv run pyright stages/02_data-model/output

The tests load the fixtures into named graphs the way GraphDB will hold them,
then run every check the model defines:

* ``shapes.ttl`` (SHACL) on the pack graph and on the learner graph;
* each query in ``queries/pack-checks``, ``queries/publish-checks`` and
  ``queries/learner-checks``. A check query returns one row per problem, with
  the offending node in ``?node``.

The good fixture must pass all of them. Each file in ``fixtures/broken`` is
added to the good fixture and must fail exactly the check it was written for,
and nothing else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal as Kind
from typing import cast

import pytest
from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
from rdflib import Dataset, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, SH, SKOS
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
LEARNER_ID = "l-7f3k9q2m"
LEARNER = BASE + "learner/" + LEARNER_ID
PACK_GRAPH = URIRef(BASE + "graph/pack/fixture-differentiation/0.1.0")
LEARNER_GRAPH = URIRef(BASE + "graph/learner/l-7f3k9q2m")
CATALOG_GRAPH = URIRef(BASE + "graph/catalog")

SHAPES = "shapes"

GraphKind = Kind["pack", "learner"]


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def load_dataset(broken: str | None = None, into: GraphKind = "pack") -> Dataset:
    """The good fixtures in their named graphs, plus one broken file if asked."""
    ds = Dataset()
    ds.graph(PACK_GRAPH).parse(FIXTURES / "good" / "pack.ttl", format="turtle")
    ds.graph(LEARNER_GRAPH).parse(FIXTURES / "good" / "learner.ttl", format="turtle")
    ds.graph(CATALOG_GRAPH).parse(FIXTURES / "good" / "catalog.ttl", format="turtle")
    if broken is not None:
        target = PACK_GRAPH if into == "pack" else LEARNER_GRAPH
        ds.graph(target).parse(FIXTURES / "broken" / f"{broken}.ttl", format="turtle")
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
    graph.parse(OUT / name, format="turtle")
    return graph


def instances(graph: Graph, kind: Node) -> list[URIRef]:
    """The named nodes of one class, in a fixed order."""
    found = {node for node in graph.subjects(RDF.type, kind) if isinstance(node, URIRef)}
    return sorted(found, key=str)


def rows(graph: Graph, query: Path) -> list[ResultRow]:
    result = graph.query(query.read_text(encoding="utf-8"))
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
    return {Finding(SHAPES, result.node, result.where) for result in shacl_results(data)}


def query_findings(data: Graph, folder: str) -> set[Finding]:
    queries = sorted((QUERIES / folder).glob("*.rq"))
    assert queries, f"no check queries in queries/{folder}"
    found: set[Finding] = set()
    for query in queries:
        for row in rows(data, query):
            found.add(Finding(query.stem, str(row["node"])))
    return found


def pack_findings(ds: Dataset) -> set[Finding]:
    """Everything wrong with the published pack graph."""
    pack = as_default_graph(ds, PACK_GRAPH)
    return (
        shacl_findings(pack)
        | query_findings(pack, "pack-checks")
        | query_findings(pack, "publish-checks")
    )


def learner_findings(ds: Dataset) -> set[Finding]:
    """Everything wrong with the learner graph."""
    learner = as_default_graph(ds, LEARNER_GRAPH)
    return shacl_findings(learner) | query_findings(learner, "learner-checks")


# --------------------------------------------------------------------------
# The good fixture conforms
# --------------------------------------------------------------------------


def test_good_pack_passes_every_check() -> None:
    assert pack_findings(load_dataset()) == set()


def test_good_learner_passes_every_check() -> None:
    assert learner_findings(load_dataset()) == set()


def test_good_pack_is_the_size_the_contract_asks_for() -> None:
    pack = load_dataset().graph(PACK_GRAPH)
    assert len(set(pack.subjects(RDF.type, LP.Concept))) == 8
    assert len(set(pack.subjects(RDF.type, LP.Misconception))) >= 8
    assert len(set(pack.subjects(RDF.type, LP.Question))) >= 8
    assert len(set(pack.subjects(RDF.type, LP.Source))) >= 2


# --------------------------------------------------------------------------
# Each broken fixture fails its own check, and only that one
# --------------------------------------------------------------------------


def pack_shape(node: str, path: URIRef) -> Finding:
    return Finding(SHAPES, node if node.startswith("http") else PACK + node, str(path))


def learner_shape(node: str, path: URIRef) -> Finding:
    return Finding(SHAPES, LEARNER + node, str(path))


PACK_CASES: dict[str, set[Finding]] = {
    # The six rules the stage contract names.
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
        Finding("misplaced-misconception-tags", PACK + "question/stationary-apply/wrong/2"),
    },
    "missing-source": {
        pack_shape("misconception/unsourced", PROV.wasDerivedFrom),
    },
    # Further rules the model enforces.
    "prerequisite-self-loop": {
        Finding("prerequisite-cycles", PACK + "concept/power-rule"),
    },
    "untagged-wrong-answer": {
        Finding("untagged-questions", PACK + "question/power-rule-recall"),
    },
    "source-is-not-a-source": {
        pack_shape("misconception/badly-sourced", PROV.wasDerivedFrom),
    },
    "unreviewed-content": {
        Finding("unreviewed-content", PACK + "misconception/only-drafted"),
    },
    "rejected-content": {
        Finding("unreviewed-content", PACK + "misconception/rejected"),
    },
    "misspelt-property": {
        pack_shape("concept/rational-powers", LP.require),
    },
    "unknown-question-type": {
        pack_shape("question/odd-type", LP.questionType),
    },
    "approach-missing-dimension": {
        pack_shape(BASE + "approach/no-pacing", LP.pacing),
    },
    "material-without-blocks": {
        pack_shape("material/empty", LP.hasBlock),
    },
    "wrong-answer-without-question": {
        pack_shape("question/nobody/wrong/1", SH.MinCountConstraintComponent),
    },
    "duplicate-block-order": {
        Finding("duplicate-block-order", PACK + "material/power-rule-worked-example/block/3"),
        Finding("duplicate-block-order", PACK + "material/power-rule-worked-example/block/4"),
    },
    "topic-cycle": {
        Finding("topic-cycles", PACK + "topic/differentiation"),
        Finding("topic-cycles", PACK + "topic/finding-derivatives"),
    },
    "two-packs-in-one-graph": {
        Finding("several-packs", BASE + "pack/fixture-differentiation"),
        Finding("several-packs", BASE + "pack/another-pack"),
    },
    "learner-data-in-pack-graph": {
        Finding("pack-graph-strays", BASE + "learner/l-5c1r8t3z"),
        Finding("pack-graph-strays", BASE + "learner/l-5c1r8t3z/attempt/1"),
    },
}

LEARNER_CASES: dict[str, set[Finding]] = {
    # The sixth rule the stage contract names.
    "learner-disallowed-field": {
        learner_shape("", FOAF.name),
        learner_shape("", SCHEMA.birthDate),
    },
    # Further rules the model enforces.
    "under-13-age-band": {
        learner_shape("", LP.ageBand),
    },
    "inferred-accommodation": {
        learner_shape("/accommodation/2", LP.setBy),
    },
    "wrong-attempt-without-error-type": {
        learner_shape("/attempt/5", SH.OrConstraintComponent),
    },
    "probability-out-of-range": {
        learner_shape("/mastery/rational-powers", LP.probability),
    },
    "duplicate-mastery-estimate": {
        Finding("duplicate-learner-state", LEARNER + "/mastery/power-rule"),
        Finding("duplicate-learner-state", LEARNER + "/mastery/power-rule-again"),
    },
    "stray-node-in-learner-graph": {
        Finding("learner-graph-strays", LEARNER + "/note/1"),
        Finding("learner-graph-strays", LEARNER + "/contact/1"),
    },
    "second-learner-in-graph": {
        Finding("several-learners", LEARNER),
        Finding("several-learners", BASE + "learner/l-2b8d4w6x"),
    },
}


def test_every_broken_fixture_has_a_test() -> None:
    on_disk = {path.stem for path in (FIXTURES / "broken").glob("*.ttl")}
    assert on_disk == set(PACK_CASES) | set(LEARNER_CASES)


@pytest.mark.parametrize("name", sorted(PACK_CASES))
def test_broken_pack_fixture_fails_only_its_own_check(name: str) -> None:
    ds = load_dataset(name, into="pack")
    assert pack_findings(ds) == PACK_CASES[name]
    assert learner_findings(ds) == set()


@pytest.mark.parametrize("name", sorted(LEARNER_CASES))
def test_broken_learner_fixture_fails_only_its_own_check(name: str) -> None:
    ds = load_dataset(name, into="learner")
    assert learner_findings(ds) == LEARNER_CASES[name]
    assert pack_findings(ds) == set()


def test_drafted_content_is_fine_until_it_is_published() -> None:
    """The proposed graph uses the same shapes and graph checks as a pack.

    Only the publish check tells drafted and reviewed content apart.
    """
    proposed = as_default_graph(load_dataset("unreviewed-content"), PACK_GRAPH)
    assert shacl_findings(proposed) == set()
    assert query_findings(proposed, "pack-checks") == set()
    assert query_findings(proposed, "publish-checks") != set()


# --------------------------------------------------------------------------
# The learner map view
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MapRow:
    mastery: Decimal | None
    mastered: bool
    ready: bool
    next_review: datetime | None = None


def learner_map(ds: Dataset) -> dict[str, MapRow]:
    world = as_default_graph(ds, PACK_GRAPH, LEARNER_GRAPH)
    result: dict[str, MapRow] = {}
    for row in rows(world, QUERIES / "views" / "learner-map.rq"):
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


EXPECTED_MAP: dict[str, MapRow] = {
    # Mastered: can explain, apply and retain.
    "gradient-of-a-curve": MapRow(Decimal("0.97"), mastered=True, ready=False),
    "first-principles": MapRow(Decimal("0.95"), mastered=True, ready=False),
    "power-rule": MapRow(
        Decimal("0.96"), mastered=True, ready=False, next_review=datetime(2026, 11, 23, 16, 20, tzinfo=UTC)
    ),
    # Started but shaky; its one prerequisite is mastered, so it is ready to learn.
    "differentiating-polynomials": MapRow(
        Decimal("0.62"), mastered=False, ready=True, next_review=datetime(2026, 11, 14, 16, 15, tzinfo=UTC)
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


def test_learner_map_shows_mastery_and_readiness() -> None:
    assert learner_map(load_dataset()) == EXPECTED_MAP


def test_learner_map_opens_concepts_when_the_last_prerequisite_is_mastered() -> None:
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    estimate = URIRef(LEARNER + "/mastery/differentiating-polynomials")
    for flag in (LP.canExplain, LP.canApply, LP.canRetain):
        learner.set((estimate, flag, Literal(True)))

    after = learner_map(ds)

    assert after["differentiating-polynomials"].mastered
    assert not after["differentiating-polynomials"].ready
    assert after["tangents-and-normals"].ready
    assert after["stationary-points"].ready
    assert not after["nature-of-stationary-points"].ready


def test_learner_map_needs_all_three_kinds_of_evidence() -> None:
    """Mastered means explain, apply and retain; any one missing is not mastered."""
    estimate = URIRef(LEARNER + "/mastery/power-rule")
    for flag in (LP.canExplain, LP.canApply, LP.canRetain):
        ds = load_dataset()
        ds.graph(LEARNER_GRAPH).set((estimate, flag, Literal(False)))
        after = learner_map(ds)
        assert not after["power-rule"].mastered
        assert not after["rational-powers"].ready


def test_learner_map_reads_booleans_by_value() -> None:
    """ "1" is as true as "true"; a store may hold either spelling."""
    ds = load_dataset()
    learner = ds.graph(LEARNER_GRAPH)
    for estimate in list(learner.subjects(RDF.type, LP.MasteryEstimate)):
        for flag in (LP.canExplain, LP.canApply, LP.canRetain):
            value = learner.value(estimate, flag)
            assert isinstance(value, Literal)
            spelling = "1" if value.toPython() else "0"
            learner.set((estimate, flag, Literal(spelling, datatype=XSD_NS.boolean)))
    assert learner_findings(ds) == set()
    assert learner_map(ds) == EXPECTED_MAP


def test_learner_map_for_a_new_learner_offers_only_the_starting_concept() -> None:
    ds = load_dataset()
    ds.remove_graph(ds.graph(LEARNER_GRAPH))
    fresh = learner_map(ds)
    assert set(fresh) == set(EXPECTED_MAP)
    assert {name for name, row in fresh.items() if row.ready} == {"gradient-of-a-curve"}
    assert all(row.mastery is None and not row.mastered for row in fresh.values())


# --------------------------------------------------------------------------
# Privacy: one learner, one graph
# --------------------------------------------------------------------------


def test_deleting_a_learner_is_dropping_one_graph() -> None:
    ds = load_dataset()
    assert any(LEARNER_ID in str(term) for quad in ds.quads() for term in quad)

    ds.remove_graph(ds.graph(LEARNER_GRAPH))

    left = [quad for quad in ds.quads() if any(LEARNER_ID in str(term) for term in quad)]
    assert left == []
    assert pack_findings(ds) == set()


def test_pack_graph_never_points_into_a_learner_graph() -> None:
    pack = load_dataset().graph(PACK_GRAPH)
    assert not [t for t in pack if any((BASE + "learner/") in str(term) for term in t)]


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
    classes = {c for c in ontology.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)}
    value_classes = {c for c in classes if (None, RDF.type, c) in ontology}
    return classes - value_classes - {LP.ContentItem}


def declared_terms(ontology: Graph) -> set[URIRef]:
    return {
        subject
        for subject in ontology.subjects(RDF.type, None)
        if isinstance(subject, URIRef) and subject.startswith(str(LP))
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
        assert "\n" not in str(definitions[0]), f"{term}: the definition must be one line"
        assert str(definitions[0]).strip(), term


def test_ontology_uses_one_namespace_for_our_own_terms() -> None:
    ontology = load_turtle("ontology.ttl")
    ours = {s for s in ontology.subjects(RDF.type, None) if isinstance(s, URIRef)}
    foreign = {s for s in ours if not s.startswith(str(LP)) and s != URIRef(BASE + "ontology")}
    assert foreign == set(), "the ontology must not declare terms in someone else's namespace"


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
        used[query.name] = {LP[name] for name in re.findall(r"\blp:([A-Za-z0-9]+)", text)}
    assert len(used) > 5
    for where, terms in used.items():
        assert terms - declared == set(), f"{where} uses undeclared terms"


def test_good_fixtures_use_every_class_and_property() -> None:
    """If the fixtures skip a term, no test proves the model can hold it."""
    ontology = load_turtle("ontology.ttl")
    ds = load_dataset()
    world = as_default_graph(ds, PACK_GRAPH, LEARNER_GRAPH, CATALOG_GRAPH)

    instantiated = {o for o in world.objects(None, RDF.type) if isinstance(o, URIRef)}
    assert data_classes(ontology) - instantiated == set()

    properties = {
        p
        for kind in PROPERTY_TYPES
        for p in ontology.subjects(RDF.type, kind)
        if isinstance(p, URIRef)
    }
    used = {p for p in world.predicates() if isinstance(p, URIRef)}
    assert properties - used == set()


# --------------------------------------------------------------------------
# The shapes cover the ontology
# --------------------------------------------------------------------------


def shape_targets(shapes: Graph) -> set[Node]:
    return set(shapes.objects(None, SH.targetClass))


def test_every_concrete_class_has_a_closed_shape() -> None:
    """Data of a class with no shape would go in unchecked."""
    ontology = load_turtle("ontology.ttl")
    shapes = load_turtle("shapes.ttl")
    assert data_classes(ontology) - shape_targets(shapes) == set()
    for shape in shapes.subjects(SH.targetClass, None):
        assert (shape, SH.closed, Literal(True)) in shapes, f"{shape} must be closed"


def test_every_property_is_constrained_by_a_shape() -> None:
    ontology = load_turtle("ontology.ttl")
    shapes = load_turtle("shapes.ttl")
    properties = {
        p
        for kind in PROPERTY_TYPES
        for p in ontology.subjects(RDF.type, kind)
        if isinstance(p, URIRef)
    }
    paths = set(shapes.objects(None, SH.path))
    # The catalog graph is not validated by shapes: it holds one kind of triple.
    assert properties - paths == {LP.liveGraph}


def test_each_fixed_list_in_the_shapes_matches_the_ontology() -> None:
    """Every sh:in list names exactly the declared members of one value class."""
    ontology = load_turtle("ontology.ttl")
    shapes = load_turtle("shapes.ttl")
    lists = list(shapes.objects(None, SH["in"]))
    assert len(lists) >= 10
    for head in lists:
        allowed = set(shapes.items(head))
        kinds = {kind for value in allowed for kind in ontology.objects(value, RDF.type)}
        kinds.discard(OWL.NamedIndividual)
        assert len(kinds) == 1, f"a fixed list mixes value classes: {sorted(map(str, allowed))}"
        (kind,) = kinds
        assert allowed == set(ontology.subjects(RDF.type, kind))


# --------------------------------------------------------------------------
# Every field rule in the shapes bites
# --------------------------------------------------------------------------
#
# The broken fixtures above cover the rules worth a named example. The tests
# below go through every field of every shape, so that no constraint in
# shapes.ttl is there untested: take a conforming node from the good fixture,
# spoil one field, and the validator must object to exactly that field.


@dataclass(frozen=True)
class FieldRule:
    """One field of one shape, with a conforming node to spoil."""

    graph: URIRef
    node: URIRef
    path: URIRef
    required: bool
    single: bool

    def __str__(self) -> str:
        return f"{self.node.rsplit('/', 2)[-2]}/{self.node.rsplit('/', 1)[-1]}:{self.path}"


def field_rules() -> list[FieldRule]:
    shapes = load_turtle("shapes.ttl")
    ds = load_dataset()
    rules: list[FieldRule] = []
    for shape, target in sorted(shapes.subject_objects(SH.targetClass), key=str):
        for field in shapes.objects(shape, SH.property):
            path = shapes.value(field, SH.path)
            if not isinstance(path, URIRef):
                continue  # inverse paths have their own broken fixture
            least = shapes.value(field, SH.minCount)
            most = shapes.value(field, SH.maxCount)
            # A conforming node of this class that has the field set.
            holder = next(
                (
                    (name, node)
                    for name in (PACK_GRAPH, LEARNER_GRAPH)
                    for node in instances(ds.graph(name), target)
                    if (node, path, None) in ds.graph(name)
                ),
                None,
            )
            assert holder is not None, f"no fixture node has {path} for {target}"
            rules.append(
                FieldRule(
                    graph=holder[0],
                    node=holder[1],
                    path=path,
                    required=least is not None and int(str(least)) >= 1,
                    single=most is not None and int(str(most)) == 1,
                )
            )
    return rules


FIELD_RULES = field_rules()
NONSENSE = Literal("2020", datatype=XSD_NS.gYear)


def spoiled(rule: FieldRule) -> tuple[Dataset, Graph]:
    ds = load_dataset()
    return ds, ds.graph(rule.graph)


def test_field_rules_cover_the_shapes() -> None:
    assert len(FIELD_RULES) > 90
    assert len({rule.path for rule in FIELD_RULES}) > 60


COUNT_RULES = {str(SH.MinCountConstraintComponent), str(SH.MaxCountConstraintComponent)}


def broken_rules(ds: Dataset, rule: FieldRule) -> set[str]:
    """Which rules the spoiled field broke, by SHACL constraint component."""
    return {
        result.rule
        for result in shacl_results(as_default_graph(ds, rule.graph))
        if result.node == str(rule.node) and result.where == str(rule.path)
    }


@pytest.mark.parametrize("rule", FIELD_RULES, ids=str)
def test_a_wrong_kind_of_value_is_refused(rule: FieldRule) -> None:
    ds, graph = spoiled(rule)
    graph.remove((rule.node, rule.path, None))
    graph.add((rule.node, rule.path, NONSENSE))
    # Refused for what the value is, not for how many values there are.
    assert broken_rules(ds, rule) - COUNT_RULES != set()


@pytest.mark.parametrize("rule", [r for r in FIELD_RULES if r.required], ids=str)
def test_a_missing_required_field_is_refused(rule: FieldRule) -> None:
    ds, graph = spoiled(rule)
    graph.remove((rule.node, rule.path, None))
    assert str(SH.MinCountConstraintComponent) in broken_rules(ds, rule)


@pytest.mark.parametrize("rule", [r for r in FIELD_RULES if r.single], ids=str)
def test_a_second_value_for_a_single_field_is_refused(rule: FieldRule) -> None:
    ds, graph = spoiled(rule)
    assert len(list(graph.objects(rule.node, rule.path))) == 1
    graph.add((rule.node, rule.path, NONSENSE))
    assert str(SH.MaxCountConstraintComponent) in broken_rules(ds, rule)


def test_every_kind_of_node_refuses_a_field_it_does_not_list() -> None:
    shapes = load_turtle("shapes.ttl")
    unknown = LP.notAField
    targets = sorted(shape_targets(shapes), key=str)
    assert len(targets) >= 19
    for target in targets:
        ds = load_dataset()
        name, node = next(
            (name, node)
            for name in (PACK_GRAPH, LEARNER_GRAPH)
            for node in instances(ds.graph(name), target)
        )
        ds.graph(name).add((node, unknown, Literal("anything")))
        found = shacl_findings(as_default_graph(ds, name))
        assert found == {Finding(SHAPES, str(node), str(unknown))}, target
