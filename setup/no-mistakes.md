# Setup - the no-mistakes gate

One-time setup Michael does on his own computer, so every change reaches a pull request only through Kun Chen's no-mistakes gate (https://github.com/kunchenguid/no-mistakes). Agents never install it for him.

The gate is a local git remote. `git push no-mistakes <branch>` runs review, test, docs, lint, push, PR and CI in a disposable worktree, applies safe fixes, and stops on anything that needs a person. The initial branch reaches GitHub only when every local check is green, and the gate opens the PR.

## Steps

1. **A git repository with a GitHub remote.** The workspace must be a git repository whose `origin` is a GitHub repository, with `main` pushed. The gate reads its settings from `main`.
2. **Install no-mistakes.** On macOS or Linux:
   `curl -fsSL https://raw.githubusercontent.com/kunchenguid/no-mistakes/main/docs/install.sh | sh`
   (Windows, Go, Nix: see the installation guide at https://kunchenguid.github.io/no-mistakes/start-here/installation/). It also starts a background daemon. Optional: set `NO_MISTAKES_TELEMETRY=0` to turn its telemetry off.
3. **Set the reviewer model.** The gate's agent is Claude Code (`agent: claude` in `.no-mistakes.yaml`). Model and effort can only be set globally, so add this to `~/.no-mistakes/config.yaml`:
   ```yaml
   agent_config:
     claude:
       model: claude-opus-5-5
       effort: xhigh
   ```
   The builder (`claude-fable-5-2`, high effort) runs outside the gate, in Claude Code itself.
4. **Initialise the gate** in the workspace root: `no-mistakes init`. This adds the `no-mistakes` remote and installs the `/no-mistakes` skill for Claude Code and other agents.
5. **Commit `.no-mistakes.yaml` to `main`** and push it to `origin` once, directly. That is the only direct push; from then on every change goes through the gate. Its `commands` and `agent` only count from `main`.
6. **Check it works:** `no-mistakes doctor`.

Until the repository has a CI workflow, `.no-mistakes.yaml` declares `no_ci: true`. Remove that line when CI is added.
