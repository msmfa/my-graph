"""Shared set-up for the API tests: a store holding stage 02's good fixtures."""

from __future__ import annotations

import os
import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from rdflib import Graph

from engine.app import create_app
from engine.config import EngineSettings
from engine.service import Engine
from engine.store import GraphDBStore, GraphStore, InMemoryStore
from engine.tests.standin import StandIn
from engine.validation import Validator

MODEL = Path(__file__).resolve().parents[4] / "02_data-model" / "output"
BASE = "https://learning-platform.example/"
PACK_SLUG = "fixture-differentiation"
PACK = f"{BASE}pack/{PACK_SLUG}/"
PACK_GRAPH = f"{BASE}graph/pack/{PACK_SLUG}/0.1.0"
APPROACHES_GRAPH = f"{BASE}graph/approaches"
CATALOG_GRAPH = f"{BASE}graph/catalog"
FIXTURE_LEARNER = "l_7f3k9q2m"
WORKED = f"{BASE}approach/worked-example-first"
SOCRATIC = f"{BASE}approach/socratic-contrast"


@dataclass
class Clock:
    """A clock the tests can move."""

    now: datetime = field(
        default_factory=lambda: datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    )

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **delta: float) -> None:
        self.now = self.now + timedelta(**delta)


def seed(store: GraphStore) -> None:
    good = MODEL / "fixtures" / "good"
    for name, file in (
        (PACK_GRAPH, "pack.ttl"),
        (APPROACHES_GRAPH, "approaches.ttl"),
        (CATALOG_GRAPH, "catalog.ttl"),
        (f"{BASE}graph/learner/{FIXTURE_LEARNER}", "learner.ttl"),
    ):
        store.write(name, Graph().parse(good / file))


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _real_graphdb() -> GraphDBStore:
    """A real GraphDB, in a repository the tests may empty."""
    client = httpx.Client(base_url=os.environ["GRAPHDB_TEST_URL"], timeout=30.0)
    repository = os.environ["GRAPHDB_TEST_REPOSITORY"]
    client.delete(f"/repositories/{repository}/statements").raise_for_status()
    return GraphDBStore(client, repository)


STORES = ["memory", "graphdb-stand-in"] + (
    ["graphdb"] if os.environ.get("GRAPHDB_TEST_URL") else []
)


@pytest.fixture(params=STORES)
def store(request: pytest.FixtureRequest) -> GraphStore:
    """Every test that touches a store runs once for each kind of store."""
    kind: str = request.param
    if kind == "memory":
        found: GraphStore = InMemoryStore()
    elif kind == "graphdb-stand-in":
        found = GraphDBStore(StandIn().client(), "learning-platform")
    else:
        found = _real_graphdb()
    seed(found)
    return found


@pytest.fixture(scope="session")
def validator() -> Validator:
    return Validator(MODEL)


@pytest.fixture
def engine(store: GraphStore, clock: Clock, validator: Validator) -> Engine:
    return Engine(
        store=store,
        validator=validator,
        settings=EngineSettings(),
        clock=clock,
        rng=random.Random(2026),
    )


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app(engine)) as test_client:
        yield test_client
