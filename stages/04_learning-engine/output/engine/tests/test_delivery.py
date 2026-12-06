"""What ships beside the code: the exported API description and the fixture loader."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from engine.export_openapi import description
from engine.seed import load_fixtures
from engine.store import InMemoryStore
from engine.tests.conftest import (
    APPROACHES_GRAPH,
    BASE,
    CATALOG_GRAPH,
    FIXTURE_LEARNER,
    MODEL,
    PACK_GRAPH,
)

OUTPUT = Path(__file__).resolve().parents[2]


def test_the_exported_api_description_is_the_apps(client: TestClient) -> None:
    exported = json.loads((OUTPUT / "openapi.json").read_text())
    assert exported == client.get("/openapi.json").json()
    assert exported == description()


def test_every_body_in_the_api_description_is_tagged_with_its_kind() -> None:
    schemas = description()["components"]["schemas"]
    untagged = [
        name
        for name, schema in schemas.items()
        if name
        in {
            "NewLearner",
            "LearnerCreated",
            "LearnerDeleted",
            "Profile",
            "KnowsThis",
            "DoesNotKnowThis",
            "PreferenceChange",
            "DiagnosticRequest",
            "DiagnosticQuestion",
            "DiagnosticDone",
            "LearnerMap",
            "NextStepRequest",
            "Decision",
            "ReviewsFirst",
            "PackComplete",
            "AttemptEvent",
            "HintEvent",
            "SelfExplanationGrade",
            "ConfidenceRating",
            "EstimatesUpdated",
            "ReviewQueue",
            "DelayedOutcome",
            "RewardRecorded",
            "DecisionRecordView",
            "Error",
        }
        and "kind" not in schema.get("properties", {})
    ]
    assert untagged == []
    assert len(schemas) >= 25


def test_the_fixture_loader_fills_an_empty_store() -> None:
    store = InMemoryStore()
    loaded = load_fixtures(store, MODEL, BASE)
    assert loaded == sorted(
        [
            APPROACHES_GRAPH,
            CATALOG_GRAPH,
            f"{BASE}graph/learner/{FIXTURE_LEARNER}",
            PACK_GRAPH,
        ]
    )
    assert all(len(store.read(name)) > 0 for name in loaded)


def test_the_container_keeps_no_log_of_who_asked_for_what() -> None:
    """A request's address holds the learner's id, and delete must leave none behind."""
    dockerfile = (OUTPUT / "engine" / "Dockerfile").read_text()
    command = next(line for line in dockerfile.splitlines() if line.startswith("CMD "))
    assert "--no-access-log" in json.loads(command.removeprefix("CMD "))


def test_the_container_is_built_without_secrets_or_history() -> None:
    ignored = (OUTPUT / "engine" / "Dockerfile.dockerignore").read_text().splitlines()
    for name in (".git", ".venv", "**/.env", "_memory"):
        assert name in ignored
    # What the Dockerfile copies must not be ignored.
    dockerfile = (OUTPUT / "engine" / "Dockerfile").read_text()
    copied = [
        part
        for line in dockerfile.splitlines()
        if line.startswith("COPY ")
        for part in line.split()[1:-1]
    ]
    assert copied
    for path in copied:
        assert (OUTPUT.parents[2] / path).exists(), path
        assert not any(path.startswith(name.rstrip("/")) for name in ignored if name)
