# Adaptive learning platform

The build workspace for an AI tutor on a knowledge graph that adapts how it teaches each learner (13+, launching with A level Maths Y12 differentiation). Agents build it from the spec, one checked stage at a time; working software leaves it.

## Where things live

| Folder | What it holds |
|---|---|
| `stages/` | the build, in order: spec, data model, content pipeline, learning engine, app |
| `stages/01_spec/output/` | the spec, one file per section: every later stage reads its sections from here |
| `packs/` | one folder per subject pack, each with its brief and status ([index](packs/_index.md)) |
| `_shared/` | how every build stage works ([working method](_shared/working-method.md): TDD first, worktrees, hand-off review) and the code [conventions](_shared/conventions.md) |
| `_memory/` | what earlier sessions learned; read [MEMORY.md](_memory/MEMORY.md) before starting |
| `_templates/` | blank starters: a new pack is a copy of `_templates/pack/` |
| `.claude/skills/precompact/` | Jason Ku's precompact skill: saves what a session learned to `_memory/` before compacting |
| `setup/` | one-time setup on Michael's computer: [the no-mistakes gate](setup/no-mistakes.md) |
| `_tools/` | `links.py` checks links and inputs, `index.py` rebuilds `packs/_index.md`, `viz.py` draws the workspace |

## Route by what just happened

| If | Go to | Then stop at |
|---|---|---|
| before the first build stage (02) | [no-mistakes setup](setup/no-mistakes.md) | `no-mistakes doctor` passes |
| starting, or the spec doc changed | [01_spec](stages/01_spec/CONTEXT.md) | Michael's read-through |
| a stage's `check.md` says pass | the next numbered stage | that stage's check |
| adding a subject pack | copy `_templates/pack/` into `packs/<slug>/`, then [03_content-pipeline](stages/03_content-pipeline/CONTEXT.md) | the pack's review |
| asked for status | [the pipeline](CONTEXT.md), then `stages/*/output/check.md` and `packs/_index.md` | report what exists |
| asked to change a decision | the spec doc, then rerun 01_spec | never edit spec files in place |

## The rules

- **Models.** The builder is `claude-fable-5-2` at high effort. The adversarial reviewer, which drives the no-mistakes gate review, is `claude-opus-5-5` at xhigh effort. No other model builds or reviews.
- Nothing moves to the next stage until the last one's `check.md` says `pass`. Load only the inputs your stage's `CONTEXT.md` names.
- Every change is test first: a failing test, then the code, then green tests and a clean typecheck. Nothing is "done" until it has been run. Each piece of work gets its own git worktree, and reaches a PR only through the no-mistakes gate (`/no-mistakes`), driven by a fresh small agent after the builder hands off. Never push to `origin` directly.
- Write every message to Michael so it makes sense on its own: a short recap first, one question at a time, and the one thing waiting on him at the end. At about 200K tokens of context, run `/precompact`, then `/compact`. The details of all of this are in [working method](_shared/working-method.md).
