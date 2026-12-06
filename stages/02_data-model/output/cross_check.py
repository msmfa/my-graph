"""Print what every query returns under rdflib, for a second SPARQL engine to compare.

The tests run the queries with rdflib. GraphDB runs them with RDF4J, a
different engine, and the two could read a query differently. This script
prints rdflib's rows for the good fixtures and for every broken fixture;
cross-check/ holds a small RDF4J program that runs the same queries over the
same named graphs and reports any difference. From the workspace root:

    uv run python stages/02_data-model/output/cross_check.py > /tmp/rdflib-rows.tsv
    mvn -q -f stages/02_data-model/output/cross-check/pom.xml compile exec:java \
        -Dexec.args="stages/02_data-model/output /tmp/rdflib-rows.tsv"

The broken fixtures whose addresses end in a line break are left out: RDF4J
will not even load an address with a line break in it. The cross-check needs
Java 17 and Maven, so it is not part of the test run. It compares query
results only: the SHACL shapes are checked by pyshacl in our own code,
whatever the graph store is.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from rdflib import BNode, Graph, Literal
from rdflib.query import ResultRow
from rdflib.term import Node
from test_model import (
    ALL_CASES,
    QUERIES,
    QUERY_WORLDS,
    GraphKind,
    as_default_graph,
    load_dataset,
)


def plain(value: Node | None) -> str:
    """One value in a form that does not depend on how an engine writes it."""
    if value is None:
        return "-"
    if isinstance(value, BNode):
        return "(no address)"
    if isinstance(value, Literal):
        native = value.toPython()
        if isinstance(native, bool):
            return "true" if native else "false"
        if isinstance(native, Decimal):
            return format(native.normalize(), "f")
        if isinstance(native, datetime):
            return str(int(native.timestamp()))
    return str(value)


def result_lines(world: Graph, query_text: str) -> list[str]:
    result = world.query(query_text)
    names = sorted(str(name) for name in (result.vars or []))
    lines: list[str] = []
    for row in result:
        if isinstance(row, ResultRow):
            lines.append("\t".join(["R", *(plain(row[name]) for name in names)]))
    return sorted(lines)


def main() -> None:
    scenarios: list[tuple[GraphKind, str | None]] = [
        ("pack", None),
        *ALL_CASES,
        ("pack", "blank-node-in-pack-graph"),
        ("learner", "blank-node-in-learner-graph"),
    ]
    for into, name in scenarios:
        if name is not None and name.endswith("-ending-in-a-line-break"):
            continue  # RDF4J refuses to load an address with a line break in it at all
        ds = load_dataset(name, into)
        for folder, graphs in QUERY_WORLDS.items():
            world = as_default_graph(ds, *graphs)
            for query in sorted((QUERIES / folder).glob("*.rq")):
                lines = result_lines(world, query.read_text(encoding="utf-8"))
                head = [
                    "Q",
                    name or "good",
                    into,
                    f"{folder}/{query.name}",
                    str(len(lines)),
                ]
                print("\t".join(head))
                for line in lines:
                    print(line)


if __name__ == "__main__":
    main()
