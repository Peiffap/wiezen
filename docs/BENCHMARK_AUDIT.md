# Benchmark handoff · 28 December 2026

## Compute schedule and interface requests

The existing frozen inference queue owns the timed match slot through
31050101. The two-worker position review already has a queued confirmation.
Leave both alone. No new strength or speed runs are reserved. Coordinate
the next slot with the benchmark and engine sessions after both jobs exit.
Use only short correctness checks until then.

With `--trace`, the evaluator opts into version 2 when the native module
advertises `RL_DUEL_TRACE_VERSION >= 2` (cleanup checkpoint `8dff3f1`).
It adds phase and P(positive seat settlement) to the six fields retained
by older wheels. Trace version 0 disables logging. A missing probability
remains unavailable. The legacy tournament exchange had 40 legal choices,
distinguishable from at most 13 cards. The old overnight play metric
excluded all closed Miserie cards. The monitor recovers those plays.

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

## Audit record

At 16:35 UTC on 28 December, the two-worker reviewer and four-worker
anchor match were active. The trainer was suspended. The reviewer launcher
already scheduled confirmation. League and overnight watchers were
running. The original checkout and worker files were read only. The
handoff was `00143d0`. The monitor source was committed in `d585bc6`.

### Paired boards

The two inference manifests identify `13684a891390` and binary SHA-256
`75873d2f3d9d…`, verified against the frozen file. Both use 1000 ms per
card, 15000 ms per bid, four workers and one Rayon thread per worker.
They are separate comparison blocks. The API 14 reader reproduced legal
prefixes for the four finished matches and the in-progress anchor match.
A legal replay on this build cannot authenticate the original choice
algorithm. The other three completed blocks used older builds.

| Candidate and opponent | Boards | W / D / L | Point gap per seat [95%] | Direct Δ Elo [95%] |
|---|---:|---|---|---|
| Inference vs uniform | 102 | 15 / 73 / 14 | −0.18 [−0.79, +0.40] | +3.37 [−33.84, +40.66] |
| Inference vs Rust A, interim | 14 | 3 / 8 / 3 | +0.68 [−1.71, +3.46] | 0 [−120.41, +120.41] |
| Rank grouping vs Rust A | 102 | 20 / 67 / 15 | +0.38 [−0.39, +1.30] | +16.88 [−20.26, +57.87] |
| Network 2,100,032 vs Rust A | 102 | 13 / 42 / 47 | −1.62 [−2.40, −0.90] | −119.15 [−171.16, −71.84] |
| Incumbent v2 vs Rust A | 102 | 13 / 76 / 13 | +0.14 [−0.41, +0.75] | 0 [−33.84, +33.84] |

Inference earned −72 points over 816 seats including 186 zero redeals.
Uniform earned +72. Subtracting both totals and dividing by 816 gives
−0.1765. Positive settlements were 214 vs 216. The extra board win only
affects the sign statistic. Just 29 boards were decisive. Keep Rust A
at 1500. There is no nomination or confirmation evidence here.

Inference joined 23 times vs 17, bid closed Miserie 11 vs 16 times and
played alone 13 times each. These counts mix different opportunities.
On identical prefixes the average fraction of differing cross-player
choices was 3.5% over 505 bid decisions including unjoined Vraag, and
58.7% over 175 card choices. Only prefixes that stayed together qualify.
On seed 31040016 after Vraag and two passes, seat 3 chose Piccolo twice
with inference (roughly +3.7 forecast, −15 and −10 settled) and Miserie
twice with uniform (+6.4 and +5.3 forecast, −21 both times). Inspect the
defense and other declarers before attributing the result to one bid.
On 31050000 Rust A's two Piccolo choices from the same observation
settled at opposite extremes, −15 and +15. Inference passed both times.

For searched card decisions inference forecast +1.52 points on average
against −0.09 realized, uniform +2.08 against +0.28. Mean absolute errors
were 4.34 and 4.62. Different auctions, correlated payouts and selection
of the highest forecast limit interpretation. Probabilities are absent
from the archived traces. There were 4 bid and 21 card clock overruns
combined. Concurrent builds and tests preclude attributing throughput
changes to a policy.

### Private position coverage

Library `bec929d7473b…` contains 3,048 distinct seeds and fingerprints.
All reproduced the stored view. The 1,000 bidding choices include 200
first actions, 660 responses and 140 unjoined decisions. The 2,000 card
choices include 81 opening leads and span tricks 1–12. Trick 13 is forced.
There are 32 forced moves and 16 exchanges in diagnostics. The original
library has 2,000 development and 1,000 held-out scored positions and no
separate validation set. Constructed scenarios include 100 reopened,
60 overcall, 60 void, 60 simultaneous-play, 30 swapped and 30 refused
cases. Scenario labels overlap actual game features. The archive lacks
structured role, trump opportunity and equivalent-card identity fields.
Add them to a future native view before claiming exact counts by role.

| Card contract | Decisions |
|---|---:|
| Vraag alone / joined | 416 / 373 |
| Troel / Troela | 402 / 41 |
| Piccolo / closed Miserie / open Miserie | 339 / 153 / 167 |
| Abondance 9 / 10 / 11 / 12 | 31 / 13 / 12 / 13 |
| Solo / Solo slim | 28 / 12 |

At 1,319 deep reviews, the 15 s / 1 s full-rollout run agreed with the
60 s / 10 s reviewer on 150/160 ordinary bids and 248/429 ordinary card
choices. Estimated gaps were −0.06 [−0.10, −0.01] and −0.18 [−0.24, −0.13]
seat points, respectively. These approximate intervals describe the
reviewed development subset. The reviewer's maximizing choice is subject
to selection bias. Recheck frozen choices on independent draws. A small
gap within paired noise does not prove equivalence.

The full and grouped runs each finished 2,000 cases. Their verified binary
digests start with `b4e0113a1605` (also reviewer and generator) and
`afdd9cc52b09`, respectively. Exact source commits are absent from those
settings. Do not isolate a grouping effect from this pair. Summed call
time minus native search time was 154 ms out of 11,302 s and 202 ms out
of 11,235 s, respectively, both below 0.002%. This includes replay but
excludes the separate view verification and rendering. Matches already
cross the boundary once per game. Keep search in Rust and reporting in
Python. No measured case for another native orchestration layer emerged.

The fixed-work self-check used cases 0 and 11 twice in opposite orders
with two draws per decision. Identical binaries returned identical choices,
values, counts and visits (145,056 and 357,196). Timings varied even here.
The four-clock interface check on 20261227 gave two declined redeals and
two failed Piccolos. One complete board cannot estimate strength.
