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

## Recurring review

At each handoff and scheduled pass, the orchestrator checks **all** open
PRs, including drafts, oldest blockers first. Review the current diff,
checks, dependencies and unresolved comments. Give the owner a decision
and its reason on the PR or in their chat.

- Merge ready, verified work in dependency order. Verify the landed tree,
  then tell downstream owners which revision to use and what to recheck.
- Close an obsolete or superseded change with the evidence and replacement,
  preserving its branch and reproduction instructions.
- For a defect or conflict, specify the failing case, requested change and
  acceptance check. Recheck the fix promptly.
- When a check, review or experiment is pending, record the owner, precise
  blocker, next action and recheck trigger in the active request list.
  Revisit it on the next pass and on new evidence. If it stalls, investigate
  or reassign the blocker. A reminder alone does not resolve a dependency.

Keep the queue separate from deployment. A merged UI request remains open
until verified on the serving release. Never bypass checks or a hand guard
to reduce queue age.

At each integration pass, check the [merge rules](../AGENTS.md#rust-engine-merge-rule)
and [reference decision](EVALUATION.md#choosing-the-reference). Assign one owner
for each duplicate calculation, stale experiment or performance regression.
Review the diff for repeated work and unnecessary conversions. Keep findings
in the PR queue until the code and its callers are simplified and tested.
After each comparison, record the outcome and delete the losing runtime path
when a winner is chosen. Use Git revisions to reproduce retired experiments.

The launcher for a staged UI sets `WIEZEN_REVISION` to the full Git commit
and `WIEZEN_RELEASED_AT` to the local release time. The sidebar links to
that exact commit. Local checkouts without a revision omit the badge.

### Check for unfinished hands before a local release

On the managed POSIX server set `WIEZEN_HAND_GUARD` to an absolute, private,
local path unique to the serving release. Leave it unset for normal development.
Each tab holds a shared lock while rendering or retaining a Play deal, an
Assist hand or an entered draft, including while viewing Review. A temporarily
disconnected session may retain its lock until Streamlit drops the session.
The lock file stays empty. Do not remove or replace it while the server runs.

Use `python release_guard.py "$WIEZEN_HAND_GUARD"` from the serving release
for an advisory status. For a cutover, hold `release_guard.between_hands(path)`
as a context manager. Proceed only when it yields true. While holding it,
verify the serving process and review worker state again and stop the old
server before releasing the lock. A new deal cannot start during the switch.
Check pending reviews separately. Missing or unverified guards give no
clearance. Defer a busy deployment. If safety cannot be established, ask
before risking an unsaved hand. The guard covers input received by the
server. A browser edit that has not been submitted is invisible to it.
