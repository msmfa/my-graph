"""Check before writing (rule 6 of named-graphs.md).

A learner's graph is validated with stage 02's shapes and check queries
before it reaches the store. The validation runs here, in our own code, so
the rules are the same whatever the graph store is. If the validator itself
fails, the error is raised and the write does not happen.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.sparql import Query
from rdflib.query import ResultRow

from engine.model import Vocabulary
from engine.store import GraphStore

SH = Namespace("http://www.w3.org/ns/shacl#")
Reader = Callable[[str], Graph]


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


class Validator:
    def __init__(
        self, model_dir: Path, base: str = "https://learning-platform.example/"
    ) -> None:
        self._vocabulary = Vocabulary(base)
        self._shapes = Graph().parse(model_dir / "shapes.ttl")
        self._queries: dict[str, list[tuple[str, Query]]] = {}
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
            self._queries[folder] = [
                (f.stem, prepareQuery(f.read_text())) for f in files
            ]
        self.view_queries = {
            file.stem: file.read_text()
            for file in (model_dir / "queries" / "views").glob("*.rq")
        }

    def _run(self, folder: str, world: Graph) -> list[str]:
        found: list[str] = []
        for name, query in self._queries[folder]:
            for row in world.query(query):
                if isinstance(row, ResultRow):
                    found.append(f"{name}: {row[0]}")
        return found

    def findings(self, learner_id: str, learner: Graph, read: Reader) -> list[str]:
        """Everything wrong with a learner graph. An empty list means it may be written."""
        vocabulary = self._vocabulary
        lp = vocabulary.lp
        found: list[str] = []
        holders = set(learner.subjects(RDF.type, lp.Learner))
        if holders != {vocabulary.learner(learner_id)}:
            found.append("graph-name: the graph does not hold exactly its own learner")

        outcome = cast(
            "tuple[bool, object, str]",
            validate(
                learner, shacl_graph=self._shapes, inference="none", advanced=False
            ),
        )
        report = outcome[1]
        if not isinstance(report, Graph):
            raise TypeError("the shapes validator gave no report")
        for result in report.subjects(RDF.type, SH.ValidationResult):
            focus = report.value(result, SH.focusNode)
            where = report.value(result, SH.resultPath)
            if where is None:
                where = report.value(result, SH.sourceConstraintComponent)
            found.append(f"shapes: {focus} {where}")
        if outcome[0] != (not any(f.startswith("shapes") for f in found)):
            raise RuntimeError("the shapes validator contradicted its own report")

        found += self._run("learner-checks", learner)
        found += self._run(
            "learner-catalog-checks", merged(learner, read(vocabulary.catalog_graph))
        )
        approaches = read(vocabulary.approaches_graph)
        versions = {
            str(o) for o in learner.objects(None, lp.packGraph) if isinstance(o, URIRef)
        }
        for version in sorted(versions):
            found += self._run(
                "learner-pack-checks", merged(learner, read(version), approaches)
            )
        return sorted(found)

    def check(self, learner_id: str, learner: Graph, read: Reader) -> None:
        found = self.findings(learner_id, learner, read)
        if found:
            raise InvalidGraph(found)

    def learner_findings(self, learner_id: str, store: GraphStore) -> list[str]:
        """The same checks, on the graph as it is stored."""
        stored = store.read(self._vocabulary.learner_graph(learner_id))
        return self.findings(learner_id, stored, store.read)
