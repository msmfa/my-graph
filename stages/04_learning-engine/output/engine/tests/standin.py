"""A stand-in for GraphDB's REST interface, for testing the adapter.

It answers the few RDF4J protocol calls the adapter makes: the graph store
(``rdf-graphs/service``), the list of contexts, the repository's size, and a
query posted as a form.
It is written from the RDF4J REST API documentation, not from a running
GraphDB, so it shows the adapter sends what the protocol asks for; it cannot
show that GraphDB itself behaves as documented. The same tests run against a
real GraphDB when ``GRAPHDB_TEST_URL`` is set (see the README).

Like GraphDB, a query that names no graph reads every graph together, so a
query the adapter failed to restrict would show other learners' rows.
"""

from __future__ import annotations

from urllib.parse import parse_qs

import httpx
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.term import Node

from engine.store import InMemoryStore

NT = "application/n-triples"
RESULTS = "application/sparql-results+json"


def _json_term(term: Node) -> dict[str, str]:
    if isinstance(term, URIRef):
        return {"type": "uri", "value": str(term)}
    if isinstance(term, BNode):
        return {"type": "bnode", "value": str(term)}
    assert isinstance(term, Literal)
    found = {"type": "literal", "value": str(term)}
    if term.language:
        found["xml:lang"] = term.language
    elif term.datatype is not None:
        found["datatype"] = str(term.datatype)
    return found


def _results(names: list[str], rows: list[dict[str, Node]]) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": RESULTS},
        json={
            "head": {"vars": names},
            "results": {
                "bindings": [
                    {name: _json_term(value) for name, value in row.items()}
                    for row in rows
                ]
            },
        },
    )


class StandIn:
    """Holds the graphs, and counts the requests it has answered."""

    def __init__(
        self, repository: str = "learning-platform", missing_graph_status: int = 200
    ) -> None:
        self.memory = InMemoryStore()
        self._missing = missing_graph_status
        self.requests: list[httpx.Request] = []
        self._root = f"/repositories/{repository}"

    def client(self) -> httpx.Client:
        return httpx.Client(
            base_url="http://graphdb.test:7200",
            transport=httpx.MockTransport(self._answer),
        )

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path, method = request.url.path, request.method
        accept = request.headers.get("accept", "")

        if path == f"{self._root}/rdf-graphs/service":
            graph = request.url.params.get("graph")
            if not graph:
                return httpx.Response(400, text="no graph named")
            asked_for = method in ("GET", "DELETE") and self._missing != 200
            if asked_for and len(self.memory.read(graph)) == 0:
                return httpx.Response(self._missing)
            if method == "GET":
                if NT not in accept:
                    return httpx.Response(406)
                body = self.memory.read(graph).serialize(format="nt")
                return httpx.Response(200, headers={"content-type": NT}, text=body)
            if method == "PUT":
                if request.headers.get("content-type") != NT:
                    return httpx.Response(415)
                self.memory.write(
                    graph, Graph().parse(data=request.content.decode(), format="nt")
                )
                return httpx.Response(204)
            if method == "DELETE":
                self.memory.drop(graph)
                return httpx.Response(204)
            return httpx.Response(405)

        if path == f"{self._root}/size" and method == "GET":
            count = sum(len(self.memory.read(name)) for name in self.memory.graphs(""))
            return httpx.Response(200, text=str(count))

        if path == f"{self._root}/contexts" and method == "GET":
            if RESULTS not in accept:
                return httpx.Response(406)
            rows: list[dict[str, Node]] = [
                {"contextID": URIRef(name)} for name in self.memory.graphs("")
            ]
            return _results(["contextID"], rows)

        if path == self._root and method == "POST":
            if RESULTS not in accept:
                return httpx.Response(406)
            form = parse_qs(request.content.decode())
            queries = form.get("query", [])
            if len(queries) != 1:
                return httpx.Response(400, text="no query")
            graphs = form.get("default-graph-uri") or self.memory.graphs("")
            try:
                rows = self.memory.select(queries[0], graphs)
            except Exception as refused:  # noqa: BLE001 - a malformed query is a 400
                return httpx.Response(400, text=str(refused))
            names = sorted({name for row in rows for name in row})
            return _results(names, rows)

        return httpx.Response(404)
