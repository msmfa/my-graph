"""Check before writing (rule 6 of named-graphs.md).

A learner's graph is validated with stage 02's shapes and check queries
before it reaches the store. The validation runs here, in our own code, so
the rules are the same whatever the graph store is. If the validator itself
fails, the error is raised and the write does not happen.

The check queries run on Oxigraph, which answers them many times faster than
rdflib; a test compares the two on every one of stage 02's broken fixtures.
The shapes are applied by pyshacl to the whole graph on every write, so that
cost still grows with a learner's history (see review.md, "write load").
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

import pyoxigraph as ox
from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
from rdflib import BNode, Graph, Namespace, URIRef
from rdflib.namespace import RDF
from rdflib.term import Node

from engine.model import Vocabulary
from engine.store import GraphStore

SH = Namespace("http://www.w3.org/ns/shacl#")
Reader = Callable[[str], Graph]
_LEARNER = "urn:check:learner"


class InvalidGraph(ValueError):
    """A graph that would break the data model's rules. It is not written."""

    def __init__(self, findings: list[str]) -> None:
        super().__init__("; ".join(findings))
        self.findings = findings


def merged(*graphs: Graph) -> Graph:
    world = Graph()
    for graph in graphs:
        for triple in graph:
            world.add(triple)
    return world


def path_name(report: Graph, path: Node | None) -> str:
    """A path as text. A backwards path is a blank node; name it by what it reverses."""
    if isinstance(path, BNode):
        return f"inverse of {report.value(path, SH.inversePath)}"
    return str(path)


def _name(term: Node | None) -> str:
    """A node as text. Blank nodes have no lasting name, so they are all called the same."""
    return "a blank node" if isinstance(term, BNode) else str(term)


class Validator:
    def __init__(
        self, model_dir: Path, base: str = "https://learning-platform.example/"
    ) -> None:
        self._vocabulary = Vocabulary(base)
        self._shapes = Graph().parse(model_dir / "shapes.ttl")
        self._queries: dict[str, list[tuple[str, str]]] = {}
        for folder in (
            "learner-checks",
            "learner-pack-checks",
            "learner-catalog-checks",
        ):
            files = sorted((model_dir / "queries" / folder).glob("*.rq"))
            if not files:
                raise FileNotFoundError(
                    f"no check queries in {model_dir}/queries/{folder}"
                )
            self._queries[folder] = [(f.stem, f.read_text()) for f in files]
        self.view_queries = {
            file.stem: file.read_text()
            for file in (model_dir / "queries" / "views").glob("*.rq")
        }

    def _shape_findings(self, learner: Graph) -> list[str]:
        outcome = cast(
            "tuple[bool, object, str]",
            validate(
                learner, shacl_graph=self._shapes, inference="none", advanced=False
            ),
        )
        report = outcome[1]
        if not isinstance(report, Graph):
            raise TypeError("the shapes validator gave no report")
        found: list[str] = []
        for result in report.subjects(RDF.type, SH.ValidationResult):
            where = report.value(result, SH.resultPath)
            if where is None:
                where = report.value(result, SH.sourceConstraintComponent)
            focus = _name(report.value(result, SH.focusNode))
            found.append(f"shapes: {focus} {path_name(report, where)}")
        if outcome[0] != (not found):
            raise RuntimeError("the shapes validator contradicted its own report")
        return found

    def _run(self, folder: str, world: ox.Store, graphs: Sequence[str]) -> list[str]:
        found: list[str] = []
        names: list[ox.NamedNode | ox.BlankNode | ox.DefaultGraph] = [
            ox.NamedNode(name) for name in graphs
        ]
        for name, query in self._queries[folder]:
            rows = world.query(query, default_graph=names)
            if not isinstance(rows, ox.QuerySolutions):
                raise TypeError(f"the check {name} is not a SELECT query")
            for row in rows:
                first = row[0]
                if isinstance(first, ox.BlankNode):
                    found.append(f"{name}: a blank node")
                else:
                    found.append(f"{name}: {None if first is None else first.value}")
        return found

    def findings(self, learner_id: str, learner: Graph, read: Reader) -> list[str]:
        """Everything wrong with a learner graph. An empty list means it may be written."""
        vocabulary = self._vocabulary
        lp = vocabulary.lp
        found: list[str] = []
        holders = set(learner.subjects(RDF.type, lp.Learner))
        if holders != {vocabulary.learner(learner_id)}:
            found.append("graph-name: the graph does not hold exactly its own learner")

        found += self._shape_findings(learner)

        world = ox.Store()

        def load(name: str, graph: Graph) -> None:
            world.load(
                graph.serialize(format="nt").encode(),
                format=ox.RdfFormat.N_TRIPLES,
                to_graph=ox.NamedNode(name),
            )

        catalog, approaches = vocabulary.catalog_graph, vocabulary.approaches_graph
        try:
            load(_LEARNER, learner)
        except (SyntaxError, UnicodeError):
            # An address or value that cannot be written down as N-Triples (a line
            # break inside an address, half of a surrogate pair in some text)
            # cannot be sent to the store either.
            return sorted(
                [*found, "unreadable: the graph holds something no store can hold"]
            )
        load(catalog, read(catalog))
        load(approaches, read(approaches))
        found += self._run("learner-checks", world, [_LEARNER])
        found += self._run("learner-catalog-checks", world, [_LEARNER, catalog])
        versions = {
            str(o) for o in learner.objects(None, lp.packGraph) if isinstance(o, URIRef)
        }
        for version in sorted(versions - {catalog, approaches, _LEARNER}):
            load(version, read(version))
        for version in sorted(versions):
            found += self._run(
                "learner-pack-checks", world, [_LEARNER, version, approaches]
            )
        return sorted(found)

    def check(self, learner_id: str, learner: Graph, read: Reader) -> None:
        found = self.findings(learner_id, learner, read)
        if found:
            raise InvalidGraph(found)

    def learner_findings(self, learner_id: str, store: GraphStore) -> list[str]:
        """Every check, over the whole graph as it is stored."""
        stored = store.read(self._vocabulary.learner_graph(learner_id))
        return self.findings(learner_id, stored, store.read)
