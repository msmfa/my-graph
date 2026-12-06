# The learning engine

The engine keeps track of what each learner knows and remembers, decides what to do next and how to teach it, and says why in plain English. It knows nothing about maths or any other subject: a subject reaches it as a published pack of concepts, questions and misconceptions in the graph store.

It is a Python service (FastAPI). The app's own server is its only caller.

## What it does

| Endpoint | What it does |
|---|---|
| `POST /learners` | Creates a learner with an age band, interests and accommodations; returns a random id |
| `GET /learners/{id}/profile` | What the engine holds about the learner, in plain terms |
| `PATCH /learners/{id}/profile` | A correction from the learner: "I know this", "I don't know this", or a preference |
| `DELETE /learners/{id}` | Drops the learner's graph and what the engine holds about them (what is derived from their results and stays is in `../review.md`, item 7) |
| `POST /diagnostic/next` | The next placement question, or the placement (within 15 questions) |
| `GET /learners/{id}/map?pack=` | Mastery and readiness for each concept in a pack |
| `POST /sessions/{id}/next-step` | The next concept, activity and teaching approach, with the why |
| `POST /events` | An answer, a hint, a self-explanation grade or a confidence rating |
| `GET /learners/{id}/reviews/due?pack=` | Reviews due now, interleaved by topic |
| `POST /rewards` | The delayed result of an earlier decision |
| `GET /decisions/{id}` | One stored decision: what was chosen, over what, and why |

Every body carries a `kind` field. Every error, whatever its cause, is `{"kind": "error", "code": "not_found" | "invalid" | "store_unavailable" | "internal", "message": ...}`: 404 for something that is not there (an address the API does not have included), 422 for a request that does not fit (405 for a method an address does not take), 503 when the graph store cannot be reached, and 500 for a fault inside the engine, which says nothing of what went wrong. For such a fault the log gets only the kind of fault and where in the code it happened, never its message, which could name a learner. The full description is `../openapi.json`.

What a client sends is bounded: an answer's text to 4,000 characters, something in the learner's own words to 400, an address or id to 500, interests to 20 and accommodations to 12, an answer's duration to a day. An answer's time needs a time zone and must lie between 366 days ago and 5 minutes ahead of the engine's clock.

## How it is put together

| File | What it holds |
|---|---|
| `bkt.py` | Graph-aware Bayesian knowledge tracing: an answer moves belief in its concept and, less, in the concepts around it |
| `fsrs.py` | The FSRS-6 memory model (formulas and starting parameters from py-fsrs 6.3.4, MIT licence) and a per-learner speed fitted to that learner's own reviews |
| `diagnostic.py` | Picks the placement question that is expected to tell us the most |
| `bandit.py` | Chooses a teaching approach by Thompson sampling; the reward, and its short-term stand-in (the grade of the learner's explanations and unaided recall a day or more later, never whether an answer in the lesson was right) |
| `tracing.py` | Works a learner's estimates and memory out again from their whole history |
| `model.py` | Reading and writing the data model's records as RDF |
| `validation.py` | Checks a learner's graph against stage 02's shapes and queries before every write |
| `store.py` | The graph store behind an interface: in memory, and GraphDB over its REST interface |
| `service.py` | One method for each endpoint |
| `schemas.py`, `app.py` | The API's bodies and routes |
| `config.py` | Every number the engine can be tuned with |
| `seed.py`, `export_openapi.py` | Load the made-up fixtures; write `openapi.json` |

Three rules run through it. A learner's estimates are never patched: after every event they are worked out again from the learner's records, so what is stored can always be explained from the records beside it. Nothing is written without passing stage 02's checks. No query ever runs over the whole database: every query names the graphs it may read.

## Running the tests

From the workspace root:

```
uv run pytest stages/04_learning-engine/output/engine
uv run pyright stages/04_learning-engine/output/engine
```

Every test that touches a store runs twice: on the in-memory store, and on the GraphDB adapter talking to a stand-in written from the RDF4J protocol documentation. To run them a third time against a real GraphDB, start one (below) and set:

```
GRAPHDB_TEST_URL=http://localhost:7200 GRAPHDB_TEST_REPOSITORY=learning-platform-test \
  uv run pytest stages/04_learning-engine/output/engine
```

The tests empty that repository before each test. It must be one kept for tests; the tests refuse a repository whose name does not contain "test".

## Running it

From `stages/04_learning-engine/output`:

```
docker compose up --build
```

This starts GraphDB (free edition), creates two repositories with reasoning off (`learning-platform` and `learning-platform-test`), and starts the engine on http://localhost:8000 (interactive description at `/docs`). GraphDB starts empty. To load the made-up pack and learner from stage 02's fixtures:

```
docker compose exec engine /app/.venv/bin/python -m engine.seed
```

The settings are environment variables, listed in `../.env.example`.

## What it does not do yet

- **It trusts its caller.** There is no login on the API. It must sit behind the app's server and never be reachable from the internet.
- **One process.** Changes to one learner are kept in order by a lock inside the process, so it runs with one worker. Two engines writing the same learner at once could lose a record.
- **It has not met a real GraphDB.** See `../review.md`.
- **It keeps no access log in its container**, because a request's address holds the learner's id. Started by hand with uvicorn, pass `--no-access-log` too.
- **A preference of kind "other" is stored and shown, and changes nothing.** See `../review.md`.
- **When no approach fits everything on a profile**, each wish is kept, the weightiest first, if some approach still fits it with those already kept; one that cannot be kept is set aside and the learner is told which. See `../review.md`, item 17.
- **Writes slow down as a learner's history grows**, because the whole graph is checked and rewritten on every event. See `../review.md`, "write load".
