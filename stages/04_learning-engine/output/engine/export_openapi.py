"""Write the API's OpenAPI description, from which the app's types are generated.

    uv run python -m engine.export_openapi > openapi.json

Run from ``stages/04_learning-engine/output``. The description depends only on
the routes and the schemas, so no store is needed to produce it.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from engine.app import create_app
from engine.config import EngineSettings
from engine.service import Engine
from engine.store import InMemoryStore
from engine.validation import Validator

MODEL = Path(__file__).resolve().parents[3] / "02_data-model" / "output"


def description(model_dir: Path = MODEL) -> dict[str, Any]:
    engine = Engine(
        store=InMemoryStore(),
        validator=Validator(model_dir),
        settings=EngineSettings(),
        clock=lambda: datetime.now(UTC),
        rng=random.Random(),
    )
    return create_app(engine).openapi()


def main() -> None:
    json.dump(description(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
