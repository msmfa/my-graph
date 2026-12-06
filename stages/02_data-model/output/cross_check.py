"""Print what every query returns under rdflib, for a second SPARQL engine to compare.

The tests run the queries with rdflib. GraphDB runs them with RDF4J, a
different engine, and the two could read a query differently. This script
prints rdflib's rows for the good fixtures and for every broken fixture;
cross-check/ holds a small RDF4J program that runs the same queries over the
same named graphs and reports any difference. From the workspace root:

    uv run python stages/02_data-model/output/cross_check.py > /tmp/rdflib-rows.tsv
    mvn -q -f stages/02_data-model/output/cross-check/pom.xml compile exec:java \
        -Dexec.args="stages/02_data-model/output /tmp/rdflib-rows.tsv"

It needs Java 17 and Maven, so it is not part of the test run. It compares
query results only: the SHACL shapes are checked by pyshacl in our own code,
whatever the graph store is.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from rdflib import Graph, Literal
from rdflib.query import ResultRow
from rdflib.term import Node
from test_model import (
    APPROACHES_GRAPH,
    LEARNER_CASES,
    LEARNER_GRAPH,
    PACK_CASES,
    PACK_GRAPH,
    QUERIES,
    GraphKind,
    as_default_graph,
    load_dataset,
)

# Which graphs each folder of queries is run over (named-graphs.md).
WORLDS = {
    "pack-checks": (PACK_GRAPH, APPROACHES_GRAPH),
    "publish-checks": (PACK_GRAPH, APPROACHES_GRAPH),
    "learner-checks": (LEARNER_GRAPH,),
    "learner-pack-checks": (LEARNER_GRAPH, PACK_GRAPH, APPROACHES_GRAPH),
    "views": (PACK_GRAPH, LEARNER_GRAPH),
}


def plain(value: Node | None) -> str:
    """One value in a form that does not depend on how an engine writes it."""
    if value is None:
        return "-"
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
    scenarios: list[tuple[str, GraphKind]] = [("good", "pack")]
    scenarios.extend((name, "pack") for name in sorted(PACK_CASES))
    scenarios.extend((name, "learner") for name in sorted(LEARNER_CASES))
    for name, into in scenarios:
        ds = load_dataset(None if name == "good" else name, into)
        for folder, graphs in WORLDS.items():
            world = as_default_graph(ds, *graphs)
            for query in sorted((QUERIES / folder).glob("*.rq")):
                lines = result_lines(world, query.read_text(encoding="utf-8"))
                print("\t".join(["Q", name, into, f"{folder}/{query.name}", str(len(lines))]))
                for line in lines:
                    print(line)


if __name__ == "__main__":
    main()
