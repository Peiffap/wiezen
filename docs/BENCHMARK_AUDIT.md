# Benchmark handoff · 28 December 2026

## Compute schedule and interface requests

The existing frozen inference queue owns the timed match slot through
31050101. The two-worker position review already has a queued confirmation.
Leave both alone. No new strength or speed runs are reserved. Coordinate
the next slot with the benchmark and engine sessions after both jobs exit.
Use only short correctness checks until then.

Engine and integration owners, please keep the six-field `rl_duel` trace
readable. An opt-in version of the eight-field `four_clock_match` trace
would preserve phase and P(positive seat settlement) already available in
`play_match`. Add feature detection before a consumer opts in. Keep auction,
alone, exchange and play separate, and leave absent forecasts null.
For overhead-sensitive counters, first test an optional collector on
identical fixed work. We need attempted and completed outer comparisons,
actual contract continuations after cache reuse, private searches and
draws, forced turns, early exits and hits, separately from legal options,
grouped aliases, eliminated roots, evaluated actions and repeated tree
visits. Measure interrupted work separately. Include the build revision
in the wheel so an old binary can identify its source independently of Git.

## Evidence boundaries

New logs pin the checkout, dirty state, loaded binary digest, API, rules,
scoring label, worker and Rayon settings. A checkout SHA alone cannot
authenticate an extension. Preserve its build record. Freeze the planned
endpoint before running. Use separate pools for different binaries or
worker counts. Legacy logs lack this identity and remain a historical
series whose revisions need external verification. Retain the old reference
for an overlap comparison before moving an anchor.

Use the [league protocol](EXPERIMENTS.md#clockwise-reopening-league).
Direct Elo uses a single board sign, half credit for draws and one
additional draw. It differs from the anchored fit with a prior. The
four-clock fit instead centers the field on 1500. Its six paired point
intervals are exploratory. Unavailable intervals never satisfy nomination.
The neural benchmark escalation rule is separate from changing Rust A.

## Monitoring frozen jobs

Run from the root with a fresh output directory outside the source tree.
The monitor only reads the league and library. It never schedules a game,
changes a log, resumes a job or loads a frozen player. Omit either input
for a single study. Run a separate one-shot check with `--verify` instead
of the watch flags to replay the positions and complete game prefixes on
the installed API. This tests legality, actor, menu size, play contract,
terminal state and observation compatibility. It does not reconstruct
historical estimates or independently recalculate each payout.

```sh
R="$HOME/Documents/wiezen/tournament_results"
OUT="$(mktemp -d "$HOME/Documents/wiezen-audit.XXXXXX")"
uv run --no-sync python -m experiments.monitor --library "$R/positions-001" --league "$R/reopen-league" --output "$OUT/live" --watch --until-complete
```

Open the output's index.html. The overview refreshes every 30 seconds.
Match details are snapshots at the last log change. Reopen them to refresh.
The reader records settings, estimates and any validation errors in
audit.json. The file activity heuristic flags possible stalls after four
minutes without a position or 20 minutes without a game. It cannot prove
that a process is alive. Inspect process state and the writer's log before
intervening. The four-board worker pool can wait for an earlier slow board.
Timings estimate continuous capacity, excluding scheduler delays and pauses.

The match inspector compares the same seat on the same board after an
identical sequence of actions. Once histories differ the resulting decisions
are separate. Each observation contributes the fraction of different choices
over all candidate–reference rotation pairs. Repeated decisions share a
settlement. Forecast errors describe decisions, while points and Elo count
each complete board just once. Exported match examples contain replay seeds.
Keep them local. Position exports contain case IDs, moves, estimates,
uncertainty and a library digest. They omit deal seeds and hidden hands.

For future libraries use `experiments.positions generate DIR --validation`
with a fresh seed range. This appends 600 new stratified decisions without
reassigning the original development, holdout or diagnostic cases. Use
`--split validation` under a distinct run name. Never treat previously
inspected development cases as validation. Reports suppress cross-policy
pairs on different binaries and require matching workers, budgets and streams.
Same-policy comparisons across builds can diagnose implementation changes.

## Fixed work

Use trusted copies of two release extensions from the same Python ABI.
Record the source revisions from their build records. The following example
uses only development positions. Reserve the machine before timing.

```sh
uv run --no-sync python -m experiments.fixed_pair --library "$R/positions-001" \
  --baseline "$REV_A" "$BINARY_A" --candidate "$REV_B" "$BINARY_B" \
  --cases 0 3 6 11 --draws 16 --repeats 8 --output "$OUT/parity"
```

Each extension stays in a separate process with one Rayon thread. Run
one at a time, alternating first player by case and reversing each repeat.
Both use Rust A and the same stream per case. Check the actor, legal menu
and observation before timing. Native search time excludes prefix replay.
Wall time includes one replay and the Python call, excluding process
startup and transport. A difference in any returned non-time field stops
the run and suppresses speed estimates. Inspect pairs.jsonl for that case.
The summary uses A seconds divided by B seconds for each phase and round,
then reports median and range. Repeats measure timing variation on those
cases. They do not increase the number of independent deals. There is
no claim about unreported actions or uninstrumented inner work.
