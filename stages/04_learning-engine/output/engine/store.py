"""The graph store, behind an interface with two implementations.

The engine reads and writes whole named graphs and runs the data model's
view queries over graphs it names. Nothing else: no query ever runs over
the whole database, so one learner's data cannot leak into another's
answer (rule 1 of named-graphs.md).
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Protocol

import httpx
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.query import ResultRow
from rdflib.term import Node

Row = dict[str, Node]


class StoreError(RuntimeError):
    """The store refused or failed. The engine never guesses past this."""


class GraphStore(Protocol):
    def read(self, graph: str) -> Graph:
        """A copy of one named graph; empty if there is no such graph."""
        ...

    def write(self, graph: str, data: Graph) -> None:
        """Replace one named graph with ``data``, all at once."""
        ...

    def drop(self, graph: str) -> None:
        """Remove one named graph and everything in it."""
        ...

    def graphs(self, prefix: str) -> list[str]:
        """The names of the graphs whose name starts with ``prefix``."""
        ...

    def select(self, query: str, graphs: Sequence[str]) -> list[Row]:
        """Run a SELECT query over exactly the named graphs, read together."""
        ...


def _must_name_graphs(graphs: Sequence[str]) -> None:
    if not graphs:
        raise StoreError("a query must name the graphs it may read")


class InMemoryStore:
    """Named graphs held in memory. For tests, the simulation and local runs."""

    def __init__(self) -> None:
        self._graphs: dict[str, Graph] = {}

    def read(self, graph: str) -> Graph:
        copy = Graph()
        for triple in self._graphs.get(graph, Graph()):
            copy.add(triple)
        return copy

    def write(self, graph: str, data: Graph) -> None:
        # Stored as the library writes it out, never as the caller's object.
        self._graphs[graph] = Graph().parse(
            data=data.serialize(format="nt"), format="nt"
        )

    def drop(self, graph: str) -> None:
        self._graphs.pop(graph, None)

    def graphs(self, prefix: str) -> list[str]:
        return sorted(name for name in self._graphs if name.startswith(prefix))

    def select(self, query: str, graphs: Sequence[str]) -> list[Row]:
        _must_name_graphs(graphs)
        world = Graph()
        for name in graphs:
            for triple in self._graphs.get(name, Graph()):
                world.add(triple)
        rows: list[Row] = []
        for row in world.query(query):
            if isinstance(row, ResultRow):
                rows.append({str(name): value for name, value in row.asdict().items()})
        return rows


class GraphDBStore:
    """A GraphDB (RDF4J) repository, over its REST interface.

    Create the repository with inference off (rule 7 of named-graphs.md).
    The address and login come from the environment; see ``.env.example``.
    """

    def __init__(self, client: httpx.Client, repository: str) -> None:
        self._client = client
        self._repository = f"/repositories/{repository}"

    @classmethod
    def from_environment(cls) -> GraphDBStore:
        user = os.environ.get("GRAPHDB_USER")
        password = os.environ.get("GRAPHDB_PASSWORD")
        client = httpx.Client(
            base_url=os.environ["GRAPHDB_URL"],
            auth=(user, password) if user and password else None,
            timeout=30.0,
        )
        return cls(client, os.environ.get("GRAPHDB_REPOSITORY", "learning-platform"))

    def _checked(self, response: httpx.Response) -> httpx.Response:
        if response.status_code >= 400:
            raise StoreError(f"graph store answered {response.status_code}")
        return response

    def read(self, graph: str) -> Graph:
        response = self._checked(
            self._client.get(
                f"{self._repository}/rdf-graphs/service",
                params={"graph": graph},
                headers={"Accept": "application/n-triples"},
            )
        )
        return Graph().parse(data=response.text, format="nt")

    def write(self, graph: str, data: Graph) -> None:
        self._checked(
            self._client.put(
                f"{self._repository}/rdf-graphs/service",
                params={"graph": graph},
                content=data.serialize(format="nt").encode(),
                headers={"Content-Type": "application/n-triples"},
            )
        )

    def drop(self, graph: str) -> None:
        self._checked(
            self._client.delete(
                f"{self._repository}/rdf-graphs/service", params={"graph": graph}
            )
        )

    def graphs(self, prefix: str) -> list[str]:
        response = self._checked(
            self._client.get(
                f"{self._repository}/contexts",
                headers={"Accept": "application/sparql-results+json"},
            )
        )
        names = [
            binding["contextID"]["value"]
            for binding in response.json()["results"]["bindings"]
        ]
        return sorted(name for name in names if name.startswith(prefix))

    def select(self, query: str, graphs: Sequence[str]) -> list[Row]:
        _must_name_graphs(graphs)
        response = self._checked(
            self._client.post(
                self._repository,
                data={"query": query, "default-graph-uri": list(graphs)},
                headers={"Accept": "application/sparql-results+json"},
            )
        )
        rows: list[Row] = []
        for binding in response.json()["results"]["bindings"]:
            rows.append({name: _term(value) for name, value in binding.items()})
        return rows


def _term(value: dict[str, str]) -> Node:
    kind = value["type"]
    if kind == "uri":
        return URIRef(value["value"])
    if kind == "bnode":
        return BNode(value["value"])
    datatype = value.get("datatype")
    return Literal(
        value["value"],
        lang=value.get("xml:lang"),
        datatype=URIRef(datatype) if datatype else None,
    )
