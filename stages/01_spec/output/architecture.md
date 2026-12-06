---
type: spec
source: https://claude.ai/artifact/Y36CcxEni92gtKirKP9tAZ
source_rev: 13
snapshot: 2026-12-06
---
# Architecture

The system has a thin web app, a TypeScript server that runs sessions and the tutor, a subject-agnostic Python learning engine, and GraphDB holding both the subject maps and each learner's graph.

*(The source doc has a diagram here; open the doc to see it.)*

Requests flow down from the web app to the graph; content flows in from the left only after review. The offline pipeline also uses Claude to draft and SymPy to check, but it never writes to the live graph without a person's approval.

## Stack choices

| Layer | Choice | Why |
|---|---|---|
| Front end | Vite + React single-page app; Tauri desktop app later | Fast to build; Tauri reuses the same code for desktop |
| Rendering | Plug-in registry of typed content blocks (KaTeX is the current maths plugin) | New subjects can add renderers (code, chemistry, diagrams) without touching the core |
| Front end to server | tRPC | Shared TypeScript types end to end, no hand-written API layer |
| Server | TypeScript (Node) | Same language as the front end; owns auth, sessions and Claude calls |
| Server to engine | REST with OpenAPI-generated types; gRPC optional later | Simple, typed, language-neutral |
| Learning engine | Python, FastAPI, Pydantic | Best ecosystem for BKT, FSRS, bandits and SymPy |
| Graph store | GraphDB (RDF), free edition to start | Standards-based ontology, named graphs per learner, SPARQL queries |
| AI | Claude with structured outputs | Typed, checkable replies restricted to known misconceptions |
| Hosting | Containers on Fly.io or AWS, UK or EU region | Data stays in the UK or EU |

The core is decoupled: the map view, the maths renderer and the language model each sit behind an interface, so any one can be swapped without changing the others.
