# Architecture audit against 00143d0

Keep the native table and search in one Rust library. Keep the two durable
records and worker scheduling in Python. The largest measured avoidable
cost in this review was materializing estimates that the Patterns page
never displays. The changes below preserve API 14, table rules, archive
formats and the live policy.

## Who should own each state?

| Responsibility | Owner and reason | Failure to guard against |
| --- | --- | --- |
| Real deal, actions, search | Rust `Game` holds hidden cards. `Position` holds a search position including the unfinished trick. Both use shared legality and public transitions. | Passing a real table to a future actor would expose opponents' holdings. Keep private draws local and the outer deal fixed. |
| Manual input | Python `rules` checks the ordered prefix, including whether any hidden allocation could still be legal. It must work offline. | Reject bad input before changing session state. Opponent ownership can become clear only later. |
| Manual standings | Python `game_history` owns the portable JSON log, name matching and recorded seat changes. | Never derive past standings from today's seat order. The lock and stale-write check protect sessions in one process. Separate servers need separate histories. |
| Review persistence | Python `review_store` uses SQLite transactions for snapshots, queue coordination and independent checkpoints. | A crash must preserve earlier estimates. Keep searches outside the write transaction. |
| Orchestration | `practice_review` starts a separate Python worker with one Rayon thread. Rust evaluates each decision. Python also schedules whole native matches. | A web rerun must neither spawn a duplicate reviewer nor hold a write lock for the duration of a search. |
| Coaching and exports | Python reconstructs decisions and renders stored data without needing a working extension. | Grade only the original information set. Keep actual-deal estimates separate. |

A Rust SQLite library would still need a Python read and write path when
the extension fails. A separate service adds a protocol, a second deployment
and recovery across process failures. Neither removes the need to project
the data read by the UI. Reconsider storage ownership if a native writer
becomes the primary producer or measured serialization dominates after
projection. For independent benchmark evidence, the benchmark team's
audit at `codex/bench` commit `91acc34` measured under 0.002% of summed
call time outside native search on two 2,000-case runs. That measurement
excludes report rendering and separate view verification.

## Native rules and repeated work

- [Bidding](../rust/src/bidding.rs) owns legal menus, response resets,
  declarations and contract resolution. Search remains in `auction.rs`.
  [Evidence](../rust/src/evidence.rs) checks external facts. Shared
  [transitions](../rust/src/transitions.rs) handle changes as play proceeds.
  The crate root went from 1,850 to 716 lines, mostly by moving code.
- [Settlement](../rust/src/scoring.rs) computes all four changes together.
  A completed table previously requested four separate seat calculations.
  The tree and search use the same settlement for simultaneous contracts.
  PyO3 scoring lives alongside the other adapters in `bindings.rs`. Removed
  a repeated partner check and temporary rank string and ace collection.
  No search speedup is inferred from counting removed operations.
- Keep the manual cutoff and scoring fallback. The independent
  [test vectors](../tests/test_strategy_conformance.py) assign final payouts
  before propagating them backwards. A partial total is settled only when
  all four possible next recipients lead to the same fixed vector.
  The check covers 2,380 distributions per profile and 19 profiles
  including double and triple Piccolo and both Miseries. All 45,220 states
  agreed with Python and the built extension. This checks totals with
  representative seat assignments, without asserting card reachability.
- Keep one `Observation` and `SearchConfig` per advice call. A Python
  caller can supply inconsistent totals or turn order. Rust also needs to
  reconstruct legal state from the ordered plays for direct callers.
  Native practice already bypasses that conversion.

The next useful simplification is a typed constructor from a resolved bid.
`standing_contract` passes labels back through `ContractSpec::new`, and the
card adapter validates several of its arguments twice. Preserve rejection
of bad external inputs, especially the mandatory opening lead. The auction
constructor's custom order is only exercised in tests. `Game::step`
regenerates legal bids to validate an action ID. Profile those paths before
caching menus or adding a second trusted action API.

## Archives, scheduling and coaching

The manual JSON write reads the prior list and decodes the saved JSON once
to normalize tuples and integer keys for the next comparison. It is a whole
file write per save. A manual review snapshot duplicates selected fields so
it can replay independently, including deals without a standings entry.
Keep the single adapter in `manual_view`. Practice games stay out of the
manual leaderboard.

The extracted [store](../review_store.py) has no dependency on Streamlit or
the engine. The scheduler still owns job transitions under the store's
write transaction. The old imports remain available to UI and offline
callers. A selected replay reads one full deal. Patterns reads human results
only, replaces option arrays with null in SQLite and skips decoding fixed
results. Key presence preserves forced-turn and hindsight completion.
Legacy inline estimates still require decoding. No database migration or
backfill is needed.

| Local measurement | Before | With projection |
| --- | ---: | ---: |
| Load human results for Patterns | 621.7 ms | 301.2 ms |
| Load, compute patterns and check completion | 753.8 ms | 487.4 ms |
| Peak Python allocation during load | 40.4 MiB | 4.1 MiB |

The same synthetic SQLite file contained 200 copies of the Solo fixture,
14 turns per seat, four seats, both estimate views and 28 bid options then
13 down to one card option. Each path ran once to warm up and seven times
for the median, with collection before each run. A separate `tracemalloc`
pass measured allocations, excluding SQLite's native memory. Both paths
returned the same 200-deal tendency and complete results. These shared-host
times exclude Streamlit rendering. They measure a different query from the
earlier single-deal replay comparison.

Keep `decisions` shared between live hints and postgame estimates.
`lesson` and `patterns` are pure aggregations. The next profile should
count turns reconstructed by both `complete` and `patterns` on refresh.
A combined traversal could save work but must handle partially reviewed
deals. The offline `experiments.search_profile --deal` reader can select
one key from summaries before loading one deal. That change belongs to
the benchmark owner.

The worker checks PID existence on enqueue or resume. An unrelated process
can reuse a PID and delay recovery. A process can also die after a check.
Never terminate a process solely because its PID is in SQLite. If this
recurs, add a worker identity and heartbeat with explicit reclaim tests.

## Compatibility and builds

No tracked nested project, ZIP, personal archive, tournament output,
compiled extension or model checkpoint was found in the baseline. Retain
the auction diagram source, fitted likelihoods and historical reports.
Retired mode IDs must continue to fail. The display aliases, old inline
estimates, forced-move placeholders and six-field traces have legacy
readers or fixtures. Removing any needs a tested import boundary. Review
options still write both `positive` and `positive_probability`. Agree on
one field with replay and export consumers before changing saved records.

A duel can now request phase and positive-settlement probability from the
existing match trace. The benchmark owner negotiates the
[optional format](ARCHITECTURE.md#shared-decision-path) and versions the logs.
Keep search telemetry with the engine owner. Frozen artifacts do not need
replacement to read old logs.

Cold Python-only tests reproduced two 15-second interaction timeouts
during image and dataframe imports. Loading these dependencies in the
AppTest fixture before timing interactions gave 221 passes and 132 skips
on the first clean rerun. The test deadline is unchanged. This isolates
startup from widget behavior and says nothing about first-page latency.

**Build identity proposal.** API 14 describes compatibility. A digest
identifies the exact binary. A revision read from the running checkout
only identifies the harness. Embedding Git HEAD alone mislabels dirty
inputs, can survive a cached build and changes the binary for unrelated
commits. A wheel may also be built without Git metadata.

For the next frozen build, generate a manifest alongside the wheel in
the build job. Hash the extension actually packaged and record that
digest alongside the wheel digest, native source digest (including
manifests, lockfile, generated inputs and any untracked compiled files),
revision if available, clean/dirty/unknown status, toolchain, target,
features and build flags. Check inputs again after the build. Reject a
changed source snapshot for a frozen release. Store the manifest with
the artifact and accept its attribution only when the loaded file matches.
Record harness identity separately. If a standalone binary must identify
itself, embed a native input digest with explicit Cargo invalidation
and test dirty edits, cached builds, archives and worktrees. Neither
embedding nor automatic manifest production is part of this change.

### Safe update of a playing installation

1. Have the playing checkout owner verify the integrated revision in
   isolation. Leave the existing checkout, environment and server alone
   while a hand is in progress. Browser refresh cannot swap a loaded library.
2. Finish and save hands. Let queued reviews drain and verify job status.
   A worker can outlive Streamlit. If it is still running, postpone the
   update. Keep the matching previous source and build available. Use a
   consistent backup of both histories before a planned deployment.
3. At an agreed restart, stop only the intended server. Update to the
   verified revision, run `uv sync --locked --reinstall-package wiezen-assistant`
   there, then check `strategy.require_native()`, API 14, `PracticeTable`
   and the optional trace version in a fresh interpreter.
   For separate release directories, set [`WIEZEN_DATA_DIR`](../README.md#keep-data-across-releases)
   to the existing data location. Verify the expected files before launch.
   Keep the same setting for rollback to a compatible release. An older
   version without this setting uses its own checkout-local paths.
4. Start a fresh Streamlit process on the intended port (8506 for the
   original table). Check standings, a saved replay and review progress.
   Allow normal recovery of pending jobs. Retry failures explicitly.
   Checkpoints lack per-estimate build IDs, so note any review spanning
   revisions. Never erase completed estimates to force a rerun.
5. On failure, stop the updated process after checking its worker and
   restore the matching previous source and build. This release requires
   no data rollback. Preserve all games and estimates written since startup.

## Reproducing the architecture check

With one Rayon thread, generate a fresh development library from
`00143d0` using `uv run --no-sync python -m experiments.positions generate DIR`.
Reuse those cases for each rebuilt checkout. Run
`uv run --no-sync python -m experiments.positions run DIR --workers 1 --name NAME --engine ENGINE --fixed 16 --limit 144`
with distinct names for each version of `rust_a` and `contract_ranks`.
Use the default starting seed 2^60 and search stream 43 × 2^56 + case ID.

Library `bec929d7473b`, binaries `74a73236a67c` and `2b991c3dee23`
at baseline and the native refactor `794e094` matched on every record
field except the two excluded timings (`elapsed_ms`, `wall_ms`). Across
144 cases each, Rust A made 124,818,908 visits and rank grouping made
94,966,320. This verifies choices, values, positive probabilities and work
for those development cases only. The [full verification suite](ARCHITECTURE.md#build-and-verification)
also exercises the application and a four-rotation duplicate smoke test.
