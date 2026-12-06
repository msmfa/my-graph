---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Engine API

The Python learning engine exposes a small, generic REST API that knows nothing about maths or any one subject. FastAPI publishes an OpenAPI description, from which the TypeScript server's types are generated, so both sides stay in step. Request and response bodies are Pydantic *tagged unions*: each payload carries a `kind` field, so new event or content types can be added without breaking old clients.

| Method and path | Purpose | Returns |
|---|---|---|
| `POST /learners` | Create a learner graph with age band, interests and accommodations | Learner id |
| `GET /learners/{id}/profile` | The learner model in plain terms: mastery, memory, preferences, recent "why" notes | Profile |
| `PATCH /learners/{id}/profile` | Learner corrections ("I know this", "no sport analogies") | Updated profile |
| `DELETE /learners/{id}` | Drop the learner's named graph and all derived data | Confirmation |
| `POST /diagnostic/next` | Next diagnostic question, chosen to reduce uncertainty most | Question id, or done with a placement |
| `GET /learners/{id}/map` | Mastery and readiness for each concept in a pack | Graph view model |
| `POST /sessions/{id}/next-step` | Next concept, activity and teaching approach, with the "why" | Decision |
| `POST /events` | Record an attempt, hint, self-explanation grade or confidence rating (xAPI shaped) | Updated estimates |
| `GET /learners/{id}/reviews/due` | FSRS reviews due now, interleaved | Review queue |
| `POST /rewards` | Delayed outcome for an earlier decision (recall and transfer result) | Acknowledged |
| `GET /decisions/{id}` | One decision with alternatives considered and its explanation | Decision record |

The TypeScript server is the only caller. The browser talks to the TypeScript server through tRPC, which shares types end to end with React. gRPC can replace REST between server and engine later if call volume needs it, and a GraphQL API can be added for outside clients without changing the engine.
