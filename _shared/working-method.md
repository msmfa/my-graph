---
type: factory
source: https://github.com/jasonku09/agents-md-snippets (Jason Ku's AGENTS.md snippets, adapted)
---
# Working method

How every build stage (02 to 05) gets its work done. Each stage's contract says *what* to build and which tests come first; this file says *how*. Adapted from Jason Ku's AGENTS.md snippets.

## TDD is mandatory

Every change follows **failing test first, then implement, then verify**:
1. Write the tests that capture the behaviour the contract asks for, run them and watch them **fail** (red). Each contract's "Tests first" list names the ones to start from.
2. Write the least code that makes them pass.
3. Run the stage's whole test suite and the typecheck, and confirm both are green.

No implementation before a failing test exists. To fix a bug, first reproduce it with a failing test. For data (02) the tests are fixtures and the checks that must accept or reject them. For prompts (05) the tests are eval cases, written before the prompt.

## Verify before claiming "done"

Never report something as working without running it. "Done" means the stage's tests are green, the typecheck is clean, and any flow a person uses has been run end to end (Playwright for web flows). If a test fails or a step was skipped, say so plainly and include the output.

## One worktree per piece of work

The workspace is a git repository. Start each feature or fix in a new git worktree from the latest main branch, and do all the work there, so that agents working in parallel (for example on 03 and 04) never overwrite each other. Remove the worktree once its work is merged. Never reuse an old one.

## Builders hand off; the no-mistakes gate reviews

Every change reaches a pull request only through Kun Chen's no-mistakes gate (set up once: [setup](../setup/no-mistakes.md)). Never `git push origin`; the gate pushes and opens the PR.

- **The builder never drives the gate.** When the stage's tests and typecheck are green, the builder commits on its branch and writes `output/handoff.md`, starting with the line `HANDOFF: INTENT`, followed by what changed and why, written for a reviewer who has seen nothing else. Its large transcript is not resumed to drive the gate.
- **A fresh, small driver agent drives the gate**, one per worktree, on a cheap model with a context of a few thousand tokens. It runs `/no-mistakes` on the committed branch with `handoff.md` as the intent (or `git push no-mistakes <branch>`), watches the run, and answers the gate. This saves tokens: a park, decide and resume round trip costs about 30k tokens on a driver and about 200k on the builder.
- **Models.** The builder is `claude-fable-5-2` at high effort. The adversarial reviewer inside the gate is `claude-opus-5-5` at xhigh effort, set in `~/.no-mistakes/config.yaml` (see [setup](../setup/no-mistakes.md)). The reviewer's job is to try to break the change: hunt for wrong behaviour, missing tests and broken contract rules, not to approve it. (Jason Ku's cross-provider review, such as Codex reviewing Claude's work, is replaced here by Michael's choice of a different Claude model at a higher effort.)
- **What the driver does with findings:** lets the gate apply auto-fix findings, approves findings that are information only, and *parks* anything that needs Michael's decision: it quotes the finding word for word in `output/review.md` and ends its task. Once Michael decides, the driver is resumed with his answer. The builder is resumed only for a finding that needs a real code fix.
- A driver never ends its turn while a gate run is active: its background processes die when the turn ends.
- The stage's check runs only once the gate has opened the PR with every step green.

## Reporting to Michael

Michael juggles several projects and usually comes back with no memory of the last message. Write every message to him so that it makes sense on its own:
- Start with two or three plain sentences: what was being worked on, why, and where it stands.
- Use plain language. No codenames, and no references back like "the earlier fix": say what you mean in full.
- Ask one question at a time, and put everything needed to answer it in the question itself: background, options, trade-offs and your recommendation. If several decisions are waiting, say how many and give only the first.
- Name the stage, branch and PR.
- End with the one thing waiting on him, or say that nothing is.

## Before compacting

Watch the context meter. At around 200K tokens, quality starts to slip even on models with a 1M-token window, so compact then: run `/precompact` (the skill in `.claude/skills/precompact/`), wait for it to finish, then run `/compact`. Before compacting, the skill saves anything a later session would otherwise have to work out again (what is half-done, decisions and why they were made, dead ends, commands that finally worked) to [`_memory/`](../_memory/MEMORY.md): one small file per fact, with one line for each in `_memory/MEMORY.md`. Status that lives on disk (`check.md`, pack `status:`) is not copied there.
