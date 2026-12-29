# Working on Wiezen in parallel

Keep the original checkout for playing and integration. Start four Codex
chats from the same tested `main` commit. Choose **Worktree** under the
composer for each. Start a named branch in that worktree before editing
or pushing. Codex can start on a detached HEAD. Use a fresh branch name
if another worktree already owns the proposed one.

| Chat | Example branch | Work to own |
| --- | --- | --- |
| UI and review | `codex/ui` | Streamlit, table and replay controls, coaching presentation, browser tests |
| Benchmark tools | `codex/bench` | Fixtures, clocks, rotations, metrics, ratings, dashboards and report formats |
| Engine research | `codex/engine` | Rust search, sampling, inference and candidate policies. Keep neural training paused until requested. |
| Cleanup and integration | `codex/cleanup` | Shared interfaces, persistence, performance parity, builds and integration checks |

## Start a chat

Use the matching row above in this prompt.

> Read AGENTS.md and docs/PARALLEL_WORK.md. Own the UI and review scope
> on codex/ui. Verify the worktree and branch first. Push tested checkpoints
> to your branch. If you need a shared interface change, describe the
> dependency and keep working on independent parts. My first task is …

Set the [local environment](https://developers.openai.com/codex/app/local-environments/)
setup script to `uv sync --locked` for fresh worktrees. Rebuild after Rust
changes with `uv sync --locked --reinstall-package wiezen-assistant`. Keep
each checkout's own `.venv`, native extension and Rust build directory.
Give the UI server a free port. Restart that server after a native rebuild.
Keep personal histories in the original checkout. Use fixtures and fresh
temporary databases for development. See [Codex worktrees](https://developers.openai.com/codex/app/worktrees/).

## Coordinate only where work overlaps

- Give shared changes one owner. For example, the engine chat implements
  an extra statistic and updates its PyO3 adapter and tests together.
  The UI and benchmark chats can use a small fixture until that commit lands.
- Hand off the branch, exact commit, changed interface, verification results,
  artifact locations and any remaining dependency. Git commits and pull
  requests are the shared record. Separate chats can have different context.
- Merge prerequisites first. Update dependent branches from the tested
  integration commit. Run the [verification suite](ARCHITECTURE.md#build-and-verification)
  on the combined tree before promoting it to `main`.
- Pin both engine and harness revisions for every comparison. Share immutable
  inputs by path, with a unique output directory per run. Keep valuable
  ignored artifacts outside disposable worktrees. Record the seeds, clock
  settings, worker count and result path so another chat can reproduce a run.
- Worktrees share CPU, memory and disk. Reserve the machine for one timed
  strength or throughput experiment at a time. Use fixed work for parity
  checks during other activity. Keep development cases separate from held-out
  deals used to decide whether to promote a candidate.

The launcher for a staged UI sets `WIEZEN_REVISION` to the full Git commit
and `WIEZEN_RELEASED_AT` to the local release time. The sidebar links to
that exact commit. Local checkouts without a revision omit the badge.
