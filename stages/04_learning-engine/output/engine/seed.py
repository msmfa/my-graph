"""Load stage 02's good fixtures into a store, to try the engine out.

    MODEL_DIR=... GRAPHDB_URL=... uv run python -m engine.seed

The fixtures are a made-up pack, its approaches, the catalog and one made-up
learner. Real packs are published by the content pipeline, never by this.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from rdflib import Graph

from engine.model import Vocabulary
from engine.store import GraphDBStore, GraphStore

FIXTURE_PACK = "fixture-differentiation/0.1.0"
FIXTURE_LEARNER = "l_7f3k9q2m"


def load_fixtures(store: GraphStore, model_dir: Path, base: str) -> list[str]:
    """Write the four fixture graphs; return their names."""
    vocabulary = Vocabulary(base)
    good = model_dir / "fixtures" / "good"
    graphs = {
        f"{base}graph/pack/{FIXTURE_PACK}": "pack.ttl",
        vocabulary.approaches_graph: "approaches.ttl",
        vocabulary.catalog_graph: "catalog.ttl",
        vocabulary.learner_graph(FIXTURE_LEARNER): "learner.ttl",
    }
    for name, file in graphs.items():
        store.write(name, Graph().parse(good / file))
    return sorted(graphs)


def main() -> None:
    model_dir = Path(os.environ["MODEL_DIR"])
    base = os.environ.get("BASE_IRI", "https://learning-platform.example/")
    for name in load_fixtures(GraphDBStore.from_environment(), model_dir, base):
        sys.stdout.write(f"loaded {name}\n")


if __name__ == "__main__":
    main()
