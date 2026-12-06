"""The REST API: one thin route for each endpoint in the spec.

The routes only translate between HTTP and the engine. Every error leaves in
the same shape as every other body: ``{"kind": "error", "code", "message"}``.
"""

from __future__ import annotations

import logging
import os
import random
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Body, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from engine import schemas
from engine.config import EngineSettings
from engine.service import Engine, Invalid, NotFound
from engine.store import GraphDBStore, StoreError
from engine.validation import Validator

ERRORS: dict[int | str, dict[str, object]] = {
    404: {
        "model": schemas.Error,
        "description": "No such learner, pack, attempt or decision.",
    },
    405: {
        "model": schemas.Error,
        "description": "This address does not take that method.",
    },
    422: {
        "model": schemas.Error,
        "description": "The request does not fit the data model.",
    },
    500: {
        "model": schemas.Error,
        "description": "Something went wrong inside the engine.",
    },
    503: {
        "model": schemas.Error,
        "description": "The graph store could not be reached.",
    },
}


LOG = logging.getLogger("engine")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"kind": "error", "code": code, "message": message}
    )


class _Faults:
    """Turns any fault inside the engine into an error of the one shape.

    It sits inside the web server's own handling of faults, which would
    otherwise write the whole fault to the log. A fault's message can name a
    learner or the graph store's address, and deleting a learner must leave
    nothing of them behind, so the log is given only the kind of fault and
    where in the code it happened.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = False

        async def sending(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self._app(scope, receive, sending)
        except Exception as fault:  # noqa: BLE001 - every fault leaves in one shape
            steps = traceback.extract_tb(fault.__traceback__)[-4:]
            where = ", ".join(
                f"{Path(step.filename).name}:{step.lineno} in {step.name}"
                for step in steps
            )
            LOG.error(
                "a fault inside the engine: %s at %s", type(fault).__name__, where
            )
            if not started:
                answer = _error(
                    500, "internal", "something went wrong inside the engine"
                )
                await answer(scope, receive, send)


def _where(location: tuple[object, ...]) -> str:
    return ".".join(str(part) for part in location if part != "body") or "body"


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(
        title="Learning engine",
        version="0.1.0",
        description=(
            "Tracks what each learner knows, schedules reviews, and chooses how to "
            "teach each concept, with a plain-English reason for every choice."
        ),
    )

    @app.exception_handler(NotFound)
    def _not_found(request: Request, error: NotFound) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return _error(404, "not_found", str(error))

    @app.exception_handler(Invalid)
    def _invalid(request: Request, error: Invalid) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return _error(422, "invalid", str(error))

    @app.exception_handler(RequestValidationError)
    def _malformed(request: Request, error: RequestValidationError) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        # Say where the request is wrong, without echoing what was sent.
        problems = sorted(
            {
                f"{_where(tuple(e.get('loc', ())))}: {e.get('msg', 'not valid')}"
                for e in error.errors()
            }
        )
        return _error(422, "invalid", "; ".join(problems))

    @app.exception_handler(StoreError)
    def _store_down(request: Request, error: StoreError) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return _error(503, "store_unavailable", "the graph store could not be reached")

    @app.exception_handler(HTTPException)
    def _no_such_route(request: Request, error: HTTPException) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        # An address or a method the API does not have.
        if error.status_code == 404:
            return _error(404, "not_found", "there is nothing at this address")
        if error.status_code == 405:
            return _error(405, "invalid", "this address does not take that method")
        return _error(error.status_code, "invalid", "the request could not be read")

    app.add_middleware(_Faults)

    @app.post(
        "/learners",
        status_code=201,
        responses=ERRORS,
        summary="Create a learner profile",
    )
    def create_learner(body: schemas.NewLearner) -> schemas.LearnerCreated:  # pyright: ignore[reportUnusedFunction]
        return engine.create_learner(body)

    @app.get(
        "/learners/{learner_id}/profile",
        responses=ERRORS,
        summary="The profile the learner can see",
    )
    def profile(learner_id: str) -> schemas.Profile:  # pyright: ignore[reportUnusedFunction]
        return engine.profile(learner_id)

    @app.patch(
        "/learners/{learner_id}/profile",
        responses=ERRORS,
        summary="A correction from the learner",
    )
    def correct_profile(  # pyright: ignore[reportUnusedFunction]
        learner_id: str, body: Annotated[schemas.Correction, Body()]
    ) -> schemas.Profile:
        return engine.correct_profile(learner_id, body)

    @app.delete(
        "/learners/{learner_id}",
        responses=ERRORS,
        summary="Delete everything held about a learner",
    )
    def delete_learner(learner_id: str) -> schemas.LearnerDeleted:  # pyright: ignore[reportUnusedFunction]
        return engine.delete_learner(learner_id)

    @app.post(
        "/diagnostic/next",
        responses=ERRORS,
        summary="The next placement question, or the placement",
    )
    def diagnostic_next(body: schemas.DiagnosticRequest) -> schemas.DiagnosticAnswer:  # pyright: ignore[reportUnusedFunction]
        return engine.diagnostic_next(body)

    @app.get(
        "/learners/{learner_id}/map",
        responses=ERRORS,
        summary="The learner's map of a pack",
    )
    def learner_map(  # pyright: ignore[reportUnusedFunction]
        learner_id: str, pack: Annotated[str, Query(description="The pack's slug.")]
    ) -> schemas.LearnerMap:
        return engine.learner_map(learner_id, pack)

    @app.post(
        "/sessions/{session_id}/next-step",
        responses=ERRORS,
        summary="What to do next, how to teach it, and why",
    )
    def next_step(session_id: str, body: schemas.NextStepRequest) -> schemas.NextStep:  # pyright: ignore[reportUnusedFunction]
        return engine.next_step(session_id, body)

    @app.post(
        "/events",
        responses=ERRORS,
        summary="An attempt, a hint, a self-explanation grade or a confidence rating",
    )
    def record_event(
        body: Annotated[schemas.Event, Body()],
    ) -> schemas.EstimatesUpdated:  # pyright: ignore[reportUnusedFunction]
        return engine.record_event(body)

    @app.get(
        "/learners/{learner_id}/reviews/due",
        responses=ERRORS,
        summary="The reviews that are due, interleaved by topic",
    )
    def reviews_due(  # pyright: ignore[reportUnusedFunction]
        learner_id: str, pack: Annotated[str, Query(description="The pack's slug.")]
    ) -> schemas.ReviewQueue:
        return engine.reviews_due(learner_id, pack)

    @app.post(
        "/rewards",
        responses=ERRORS,
        summary="The delayed result of a decision",
    )
    def record_reward(body: schemas.DelayedOutcome) -> schemas.RewardRecorded:  # pyright: ignore[reportUnusedFunction]
        return engine.record_reward(body)

    @app.get(
        "/decisions/{decision_id}",
        responses=ERRORS,
        summary="A stored decision: what was chosen, over what, and why",
    )
    def decision(decision_id: str) -> schemas.DecisionRecordView:  # pyright: ignore[reportUnusedFunction]
        return engine.decision(decision_id)

    return app


def from_environment() -> FastAPI:
    """The app as it runs in its container: GraphDB, the real clock, real chance.

    ``MODEL_DIR`` is the folder holding stage 02's ontology, shapes and queries.
    """
    settings = EngineSettings(
        base=os.environ.get("BASE_IRI", EngineSettings().base),
    )
    engine = Engine(
        store=GraphDBStore.from_environment(),
        validator=Validator(Path(os.environ["MODEL_DIR"]), settings.base),
        settings=settings,
        clock=lambda: datetime.now(UTC),
        rng=random.Random(),
    )
    return create_app(engine)
