"""The graph store, behind an interface with two implementations.

The engine reads and writes whole named graphs and runs the data model's
view queries over graphs it names. Nothing else: no query ever runs over
the whole database, so one learner's data cannot leak into another's
answer (rule 1 of named-graphs.md).
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import Any, Protocol, cast

import httpx
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.query import ResultRow
from rdflib.term import Node

Row = dict[str, Node]
NTRIPLES = "application/n-triples"
RESULTS = "application/sparql-results+json"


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
        address = os.environ.get("GRAPHDB_URL")
        if not address:
            raise StoreError("GRAPHDB_URL is not set")
        user = os.environ.get("GRAPHDB_USER")
        password = os.environ.get("GRAPHDB_PASSWORD")
        client = httpx.Client(
            base_url=address,
            auth=(user, password) if user and password else None,
            timeout=30.0,
        )
        return cls(client, os.environ.get("GRAPHDB_REPOSITORY", "learning-platform"))

    def _send(
        self, method: str, path: str, *, missing_ok: bool = False, **details: Any
    ) -> httpx.Response:
        """One request. Whatever goes wrong, the caller sees a StoreError.

        ``missing_ok`` lets a 404 through, for a graph that is not there.
        """
        try:
            response = self._client.request(method, self._repository + path, **details)
        except httpx.HTTPError as failed:
            # The reason is kept out of the message: it can hold the store's address.
            raise StoreError(
                f"the graph store could not be reached ({type(failed).__name__})"
            ) from failed
        if response.status_code == 404 and missing_ok:
            return response
        if not 200 <= response.status_code < 300:
            # A redirect is no answer either: the request was not carried out here.
            raise StoreError(f"the graph store answered {response.status_code}")
        return response

    def _bindings(self, response: httpx.Response) -> list[dict[str, dict[str, object]]]:
        try:
            found = response.json()["results"]["bindings"]
        except (ValueError, KeyError, TypeError) as unreadable:
            raise StoreError(
                "the graph store's answer was not query results"
            ) from unreadable
        if not isinstance(found, list):
            raise StoreError("the graph store's answer was not query results")
        # Whatever came over the wire: what is in it is checked where it is used.
        return cast("list[dict[str, dict[str, object]]]", found)

    def read(self, graph: str) -> Graph:
        response = self._send(
            "GET",
            "/rdf-graphs/service",
            missing_ok=True,
            params={"graph": graph},
            headers={"Accept": NTRIPLES},
        )
        if response.status_code == 404:
            self._repository_must_be_there()
            return Graph()
        if not response.headers.get("content-type", "").startswith(NTRIPLES):
            raise StoreError("the graph store's answer was not a graph")
        try:
            return Graph().parse(data=response.text, format="nt")
        except Exception as unreadable:
            raise StoreError("the graph store's answer was not a graph") from unreadable

    def write(self, graph: str, data: Graph) -> None:
        self._send(
            "PUT",
            "/rdf-graphs/service",
            params={"graph": graph},
            content=data.serialize(format="nt").encode(),
            headers={"Content-Type": NTRIPLES},
        )

    def drop(self, graph: str) -> None:
        response = self._send(
            "DELETE", "/rdf-graphs/service", missing_ok=True, params={"graph": graph}
        )
        if response.status_code == 404:
            self._repository_must_be_there()
        elif len(self.read(graph)) > 0:
            # Something in between can answer a delete without carrying it out.
            # A delete is a promise to a learner, so look before saying it is done.
            raise StoreError("the graph store did not drop the graph")

    def _repository_must_be_there(self) -> None:
        """After a 404 for a graph: make sure it is the graph that is missing.

        A misspelled repository also answers 404. Read as "no such graph",
        that would make every learner look as if they did not exist, and a
        delete look as if it had worked. Asking the repository its size
        tells the two apart: a repository that is not there cannot answer.
        """
        size = self._send("GET", "/size").text.strip()
        if not size.isascii() or not size.isdigit():
            raise StoreError("the graph store's answer was not a repository's size")

    def graphs(self, prefix: str) -> list[str]:
        response = self._send("GET", "/contexts", headers={"Accept": RESULTS})
        try:
            found = [
                binding["contextID"]["value"] for binding in self._bindings(response)
            ]
        except (KeyError, TypeError) as unreadable:
            raise StoreError(
                "the graph store's answer was not a list of graphs"
            ) from unreadable
        names = [name for name in found if isinstance(name, str)]
        if len(names) != len(found):
            raise StoreError("the graph store's answer was not a list of graphs")
        return sorted(name for name in names if name.startswith(prefix))

    def select(self, query: str, graphs: Sequence[str]) -> list[Row]:
        _must_name_graphs(graphs)
        response = self._send(
            "POST",
            "",
            data={"query": query, "default-graph-uri": list(graphs)},
            headers={"Accept": RESULTS},
        )
        try:
            return [
                {name: _term(value) for name, value in binding.items()}
                for binding in self._bindings(response)
            ]
        except (KeyError, TypeError, AttributeError) as unreadable:
            raise StoreError(
                "the graph store's answer was not query results"
            ) from unreadable


def _term(term: Mapping[str, object]) -> Node:
    # The store's answer is whatever came over the wire: check it is text
    # before it is made into a term, which would take a number as readily.
    value = {name: part for name, part in term.items() if isinstance(part, str)}
    if len(value) != len(term):
        raise TypeError("a term whose parts are not all text")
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
