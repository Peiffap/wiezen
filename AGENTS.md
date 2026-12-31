# Wiezen development guide

This Streamlit app supports manual and bot tables for four-player Wiezen. Work from
the repository root. Read [architecture](docs/ARCHITECTURE.md),
[table rules](docs/RULES.md) and [roadmap](docs/ROADMAP.md) before changing
game logic. The agreed table rules take precedence over other variants.
Record product decisions in [decisions](docs/DECISIONS.md).

## Compatibility and breaking changes

The compatibility boundary for code is this repository. Change internal
interfaces freely and fix every caller, test, script and document in the
same change. Do not retain a shim or ask for approval for hypothetical
external users. Check both ends of native calls and reject stale binaries
clearly. Pin historical experiments to their original revisions.

Keep the user's saved data, downloads and active games safe. Surface
changes to agreed rules or user-visible behavior that need a product
decision. Permission to break a code interface does not authorize data
loss or an unsafe restart.

## Git checkpoints

For concurrent sessions, follow [parallel work](docs/PARALLEL_WORK.md).
Use a separate worktree and named branch per chat. Check the current
branch before pushing and keep experimental work off the playing checkout.

Commit and push each semantically meaningful checkpoint to the current
branch on origin after relevant checks. Verify the remote commit ID. Stage
only intended changes and keep personal data and generated logs out of Git.
Report any push failure immediately. Respect later requests to work locally.

The orchestrator owns the [PR queue](docs/PARALLEL_WORK.md#recurring-review)
through verification and handoff. Clear work blocking another chat first.
Explain each decision to its owner and notify dependent chats when they can
proceed. Never let a change of topic silently drop a request or dependency.

## Protect the table

- Check `git status --short` before and after work. Preserve unrelated edits.
  Keep obsolete ZIPs and the nested `wiezen_latest` copy out of the project.
- Treat `wiezen_game_history.json` and `practice_history.sqlite3` as personal
  data. Never modify, delete or commit either unless the user specifically requests it. Tests must use temporary
  history paths. Preserve existing `tournament_results/` and the active
  `.venv`. Give experiments fresh output paths. Check in
  the code, configuration and reproduction steps for tools and studies we
  run. Use portable paths and synthetic fixtures. Keep machine-specific
  settings, generated results and personal data out of Git.
- `WIEZEN_DATA_DIR` can select an existing data directory outside the
  checkout. Keep development and tests separate from the playing directory.
  Point test subprocesses at temporary data, including review workers.
- Use one scoring system, the IWWA table plus Piccolo as specified in
  `docs/RULES.md`. Persist explicit seat changes. A scoring change needs a
  rules update and independent expected results for every boundary.

## Rust engine merge rule

Give each piece of game logic one authoritative implementation in Rust.
This includes the meaning of recorded actions, evaluation, comparison and
coaching decisions. UI, storage and experiment adapters consume its results.
If a second caller needs the same calculation, expose the existing Rust
operation. Two copies inside Rust also violate this rule.

**Block any change that implements production engine behavior outside Rust.**
This includes opt-in models and experimental policies. If a change can alter
a legal action, a simulated trajectory, a belief about a hand, the search
budget allocation, a recommendation, a tie break or a payout, implement
that behavior once in Rust. Reuse it across Play, Assist, Review, training
games and benchmarks. Extend the shared implementation when a caller
needs more information. Never add a second implementation or fallback.

Python and JavaScript may collect inputs, select a native policy and clock,
call it, persist results and display them. Offline tools may schedule runs,
fit parameters and audit or summarize recorded outputs. They must not
supply game decisions, duplicate feature definitions or adjust Rust rankings.
Use the native card codec. Keep the engine independent of PyO3.

For each engine change, identify the Rust entry point in the PR and show
that affected callers agree on a fixed synthetic position. Test the actual
native code. When promoting an experiment, remove any superseded decision
path and keep historical reproduction pinned to its original revision.
Check all in-repository callers together.

## Reference changes and maintenance

Follow [reference selection](docs/EVALUATION.md#choosing-the-reference).
A clear mechanism and credible evidence against meaningful harm can justify
promotion even when Elo is inconclusive. Build a test of the mechanism
from first principles whenever the broad comparison is insensitive.

At each PR and after each experiment, look for both algorithmic and
implementation savings. Check allocations, copying, repeated validation,
conversions and caches as well as search quality. Prefer the smallest
shared path. Give temporary alternatives an owner, a comparison and an exit
condition. When the decision is made, collapse to the winner and remove
dead flags, branches, adapters, fixtures and instructions in the same change.
Retain regression coverage, recorded identifiers and pinned historical builds.

## Implementation

- `practice.py`, `practice.js` and `practice.css` render both live modes.
  Share the seat layout, cards and styling with replay via `table_ui.py`,
  `table.js` and `table.css`.
  Keep hidden cards and action validation in `rust/src/table/practice.rs`.
  Reuse the native tournament Game and policy selection. Keep bot results
  out of manual standings. `practice_review.py` reconstructs turns and queues
  background Rust searches. Only confirmed Assist games trigger automatic
  reviews. Saving or opening a Play game must never request analysis.
  `review_store.py` owns SQLite snapshots, review
  runs and checkpoints. Preserve original results and publish personal
  runs only when complete. Load estimates only for the selected deal.
  `practice_coach.py`, `review.js` and `review.css` render the replay.
  Use temporary databases and isolate workers in tests. Never expose a hidden deal before settlement
  or use actual-deal estimates to grade a player's decision.
  Test the app build with Cargo feature `rl` as well as the base build.
- `app.py` drives manual entry. Check legality before mutating session state.
  `live_advice.py` renders live decisions. `game_review.py` exports the selected
  SQLite game and review for both tables.
  Require `strategy.require_native()` for both tables, scoring and simulations.
  Keep recorded results and downloads accessible without the engine.
  `rules.py` passes auction records and known cards to the Rust table rules.
  Use `validate_play` or `validate_open_hands` for deterministic feasibility.
  `scoreboard.py` owns both table sessions and derives standings from saved SQLite deals.
- `strategy.py` is the Python entry point for scoring, simulation, advice
  and replay. `rust/src/sampling.rs` handles hidden hands. Keep declarations,
  forced leads, observed voids and the timing of open hands consistent.
- `rust/src/bidding.rs` owns native auction rules. `scoring.rs` owns native
  settlement and the payout cutoff. `evidence.rs` validates supplied hands
  and public ownership. Keep these separate from search policy.
- `rust/src/bindings.rs` extracts named `Observation` and `SearchConfig`
  fields for `auction::evaluate` and `decision::cards`. Keep field names,
  results and exceptions compatible across the extension, dispatch, tests and consumers. Test manual and
  native tables for repeated bidding and anonymous Troel.
  Simultaneous contracts, exchanges, refusals and hindsight must use Rust.
  Keep open hands public from the first lead in both search and the
  private simulations (`rust/src/search.rs`). Keep the outer deal fixed.
  Give each future actor only their hand and public evidence. Use the
  full-depth tree in `rust/src/tree.rs` and the shared deadline in
  `rust/src/budget.rs` at all budgets. Use the current full-rollout
  reference for advice and review. Keep unpromoted policies explicitly opt-in.
- Run offline tools as `python -m experiments.<module>` from the root. Keep
  duplicate rotations together when comparing performance. Use paired
  evidence-weighted seat points for new card-decision benchmarks as
  specified in [evaluation](docs/EVALUATION.md#default-score-for-card-decisions).
  Share the live scoreboard during a run. After each benchmark give a short review
  of how players differed, the uncertainty and any surprising decisions
  worth checking against the recorded hands. See
  [evaluation](docs/EVALUATION.md) and [experiments](docs/EXPERIMENTS.md).
- Distinguish actor value, contract success and actual seat settlement.
  Monte Carlo estimates depend on bounded inner searches. Keep revealed-deal
  hindsight separate from advice based on information available at the time.

## Verification

Use the project Python via uv. Run focused tests, Ruff, then `uv run pytest -q`.
After native edits run `uv sync --locked --reinstall-package wiezen-assistant`
to rebuild the extension. Run rustfmt in check mode, release check and tests,
strict Clippy, and the real-extension benchmark. Follow the exact commands
in [architecture](docs/ARCHITECTURE.md). Run `tests/test_native_required.py`
in a clean checkout without the extension. Fake bridge tests alone cannot
establish PyO3 compatibility.
Run the separate [locked RL tests](rl/README.md#install-alongside-the-app)
after changing dependencies or native packaging. Check seeded archives after
a generator upgrade. Do not commit build products or generated logs.
