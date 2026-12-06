---
name: precompact
description: Save anything worth keeping from this session to memory before the context is compacted.
disable-model-invocation: true
---

# Precompact

Compaction is about to throw away the transcript and keep only a short summary. The compact
step itself can't write files, so sweep this session **now** and write down anything that
would be expensive to reconstruct from the summary alone.

## Where to write

- If this project already has a memory setup (a `MEMORY.md`, a `memory/` folder, notes your
  instruction file points to, or your tool's built-in memory), follow it.
- Otherwise create a `memory/` folder at the project root: one small markdown file per fact,
  plus a `memory/MEMORY.md` index with one line per file (`- [Title](file.md) — one-line hook`).
  Add a line to `AGENTS.md` / `CLAUDE.md` telling future sessions to read `memory/MEMORY.md`
  first, so the notes actually get used.

## Procedure

1. **Re-read the memory index** for this project. It may have changed since the session
   started, and it tells you what already exists.
2. **Scan the session from the start**, not just the recent turns. The useful thing is
   often a correction or a dead end from an hour ago.
3. **Write or update the files.** Prefer updating an existing note over creating a
   near-duplicate; if a note turned out to be wrong this session, fix or delete it.
4. **Report back**: one line per file written, updated, or deleted. If nothing qualified,
   say so plainly. An empty sweep is a valid outcome; don't manufacture entries.

Then the user runs the compact.

## What to capture

The bar is: *a future session with only the compacted summary would have to redo work to
learn this.* That usually means:

- **In-flight state**: branch, worktree, PR numbers, what is half-done, what is blocked,
  what is waiting on whom. Convert relative dates ("tomorrow") to absolute ones.
- **Decisions and their why**: what was chosen, what was rejected, and the reasoning, so
  it doesn't get re-argued.
- **Corrections the user gave**: how they want the work done, in their own framing.
- **Dead ends already ruled out**: the approach that looked right and wasn't, with the
  reason it failed. This is the cheapest thing to save and the most expensive to rediscover.
- **Recipes found by trial and error**: the exact command, flag, path, or sequence that
  finally worked, including the gotcha that made the obvious version fail.

## What to skip

- Anything the repo, git history, or the instruction file already records.
- Anything that only matters for the next few messages.
- Speculation, plans not yet acted on, and running commentary on the session itself.
