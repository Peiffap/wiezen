# Constrained sampling comparison

This is a fixed synthetic development study. Run one pair and one stage at
a time in a separately coordinated slot. Keep Rust A, the app checkout,
the active extension and personal data untouched. The three historical
experiments have different parents. Do not pool their ratios or add them
to estimate playing strength.

| Pair | Before → after | What changes | Main comparisons |
| --- | --- | --- | --- |
| outer | 73afc04 → d1ddc86 | Reuse exact void partitions | Construction including drop, one draw, 32 draws, fixed decisions |
| private | c279af1 → 01119aa | Prepare repeated private views once | One draw, 32 draws and fixed decisions |
| picker | 2b6cd0a → 8cb2302 | Stop after a feasibility witness | Possible card menus and possible exchange owners |

Use the [outer and picker adapters](../experiments/sampling/ADAPTERS.md)
and [private adapter](PRIVATE_DRAWS.md) with one common driver. All
fixtures, deals, bids, observation constraints, search and measurements
are native. The Python side installs the archived overlays, invokes
isolated test processes and verifies the returned records.

## Freeze

Take the first 12 eligible independent shuffles per block in
[manifest order](../experiments/sampling/groups.txt) from at most 16,384
candidates. Store all shortfalls and explicit zero support for inapplicable
blocks. The smoke check stops at the first qualifying deal in each block
and is excluded from all estimates. Never change selection after seeing
cost, scores or parity. Treat the position generator's ordinary cases
separately from structured stress cases. Neither estimates live frequency.

* Zero-based group i searches 0xdc40800000000000 + 65536 i + j in increasing
  j. This excludes the earlier 0xdc40000000000001 regression test. View
  identifiers are 32 i + 2 k + part, where k is the accepted index.
  The three pairs use the same generator. The picker excludes auctions
  and has its own eligibility constraints.
* Include ordinary bidding and play, negative ace constraints, unjoined
  choices, early play without voids, late play, late forced cards, both
  compulsory declarations and overcalls, exchanges, refusals, exposed
  holdings and one or multiple voids. The native standing contract
  identifies the opening actor as a potential partner or other noncaller
  for stratification only. Both observations are anonymous during bidding.
  No future card, caller's partner or private ownership label goes into
  an auction search.
* Keep both the compulsory lead and next decision and both sides of the
  first void in a generated void history. Each pair stays in one deal
  cluster. Actors and legal choices can change across that transition.
  Compare identical views across software versions only. These stress
  strata do not identify a causal effect of the discard.
* For Assist the observer is seat zero. Keep only Play with another seat
  to move and Exchange. The acting-seat fingerprint and menu are harness
  labels. Compare the separate seat-zero input digest and the four returned
  masks exactly. An exchange query contains three owner menus. Its dealer
  slot is empty. Validation does not draw a hand.
* Use one continuous RNG per micro batch from (0xdc41 << 48) + ID.
  Reuse this key deliberately across software, regular and stratified
  variants and batch sizes. Stratification starts at ordinal zero with
  a fresh shift per construction. For whole decisions use (0xdc42 << 48)
  + ID across both revisions. Reserve dc43 for statistical resampling,
  dc4c–dc4f for independent adapter controls and all other dc4x domains
  against reuse.

## Archive and verify

Use a clean combined checkout including all three overlays and harness
modules. Record its full commit and tree. Keep the same pinned checkout
for both builds, the controls and every collection stage of a comparison.
For the original binaries this is fc0c354 on codex/verify-sampling-pins.
That checkout predates the independent report command below.
The compiler, CPython 3.15.3, Cargo.lock,
features, source and binary digests, exact overlay bytes and flags go
in the two manifests. Staged sources are disposable. All commands below
require explicit coordination, even when resuming an incomplete review.

Set ROOT to a fresh absolute directory outside Git for one PAIR. Choose
outer, private or picker. The CLI installs one adapter and shared tests
under cfg(test) in a fresh archive per side. One invocation builds only
one side. Review and retain each printed SHA-256 before proceeding.

```bash
set -euo pipefail
PAIR=outer
KIND=counted
uv run --no-sync python -m experiments.sampling.build "$ROOT" "$PAIR" "$KIND" before
uv run --no-sync python -m experiments.sampling.build "$ROOT" "$PAIR" "$KIND" after
```

Set LEFT and RIGHT to the independently verified manifest hashes for this
kind, in order. The controls step runs the adapter's named fixtures and
checks the precise pass count. Outer also requires the three historical
stream, exact mass and indexed sampling tests including the 12 reference
fingerprints. Run the separate smoke and counted stages only after their
own clearance. They repeat the controls, discover views independently
on both sides and require byte equality. Complete output files end with a
verified marker. Keep faulty or interrupted results for inspection only.

```bash
uv run --no-sync python -m experiments.sampling.run "$ROOT" "$PAIR" controls "$LEFT" "$RIGHT" "$ROOT/controls"
uv run --no-sync python -m experiments.sampling.run "$ROOT" "$PAIR" smoke "$LEFT" "$RIGHT" "$ROOT/smoke"
uv run --no-sync python -m experiments.sampling.run "$ROOT" "$PAIR" counted "$LEFT" "$RIGHT" "$ROOT/counts"
```

Only the counted build records path and ticket instrumentation. Use
table::sampler_bench::panel with one native test thread and one Rayon
thread. For each micro row, validate every emitted hand using native
ownership, void, swap, declaration and forced lead checks. Compare the
ordered digest, final output digest, next RNG word, ticket/rejection
counts and assignments between revisions. Treat unavailable counters as
missing. Plans, positive split preparation work and summed capacity may
differ. A change to the RNG mapping or legal outputs fails the comparison.

For each non-picker view with at least two distinct action groups, use
baseline::select at 96 fixed sweeps with adaptive allocation and the
original private effort. Preserve alias entries without adding samples.
Check ordered legal IDs, estimates and positive settlement bits, paired
gaps, selection, sample counts, visits, pruned and grouped counts.
Retain zero-work and adverse cases separately. A difference in any
decision output, even one that does not change the winner, fails parity.
Compulsory decisions remain in the sampler measurements.

## Heap and quiet windows

Rebuild each side with KIND=heap and later KIND=plain, changing LEFT and
RIGHT each time. Set REF to the prior counted seal digest. Both stages
use those exact saved views. Each heap process calibrates the shared
allocator in a separate test invocation before collecting data. Record
one construction per micro row, peak incremental requested bytes, net
change, gross requests, resizes and the live plan boundary when available.
The private control has no retained plan. There is no plan boundary for
validation or whole search. Persistent spare capacity carried into a
decision is outside its incremental peak. These measurements exclude
stack usage, allocator overhead and resident memory. Keep the sum of
split payload capacities separate.

```bash
uv run --no-sync python -m experiments.sampling.run "$ROOT" "$PAIR" heap "$LEFT" "$RIGHT" "$ROOT/memory" --counted "$ROOT/counts" --seal "$REF"
```

For plain runs, choose micro or search as SUITE. Picker only supports
micro. Reserve one quiet block at a time for BLOCK 0 through 7. Keep
the table responsive. The existing guard requires full CPU limits, no
warnings or competing jobs, maximum outside load below 25% and total
below 60%. Retain vetoed blocks separately and coordinate any replacement.
Use each block's index.html for progress. No claim until all eight valid
blocks, both orders and the counted parity checks agree.

```bash
uv run --no-sync python -m experiments.sampling.run "$ROOT" "$PAIR" plain "$LEFT" "$RIGHT" "$ROOT/$SUITE-$BLOCK" --counted "$ROOT/counts" --seal "$REF" --suite "$SUITE" --block "$BLOCK"
```

Each block warms up both versions in fresh processes and compares a full
panel in each order. Swap the leading order on odd blocks. Timing covers
the native loop including construction and drop or the direct search
call. It excludes process startup, replay and report formatting. Use
256 iterations for construction or single draw, 32 iterations of 32
draws, 16 validations or one whole decision per row. The private control
cannot separate construction. Use the same keys in every block to
measure system variation at fixed work. Report absolute cost, throughput
change, both orders, slow tails and uncertainty from 10,000 paired
resamples of entire deals and separately of balanced blocks. Flag
opposite order effects or intervals crossing zero as unresolved. Report
outcomes by mode, draw count, fixture and phase. A short sampler loop
does not establish any improvement at equal clock or in playing strength.

## Recheck the sealed results

Run the read-only report from 6e79ca4 or a later verified checkout with
identical reader inputs. For the original binaries the command below
creates a separate reader checkout, confirms that the parsers used to
verify the original files are unchanged and uses the existing project
environment. Run it from the pinned generation checkout with its uv
environment already active or UV_PROJECT_ENVIRONMENT set to its absolute
path. Do not switch the generating checkout in place.

```bash
READER=$(mktemp -d)/reader
git worktree add --detach "$READER" 6e79ca441588ceec083c06edbd214713f0573963226dbe9ecc3a9fe4bc730e07
git diff --exit-code fc0c354 "$(git -C "$READER" rev-parse HEAD)" -- experiments/sampling/{audit.py,build.py,groups.txt,run.py}
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$PWD/.venv}"
cd "$READER"
```

A fresh combined pin containing all the same sources and the report can
run every step in place. Set REF to the counted seal hash. For a memory
report add the verified
heap path and seal. For timing add eight --block DIR SEAL pairs in block
order. A missing block or mismatched seal fails the timing audit. Keep
each report outside the sealed evidence folders.

```bash
uv run --no-sync python -m experiments.sampling.report "$ROOT/counts" "$REF" "$SUITE" > "$ROOT/$SUITE-counts.json"
uv run --no-sync python -m experiments.sampling.report "$ROOT/counts" "$REF" "$SUITE" --heap "$ROOT/memory" "$HEAP_SEAL" > "$ROOT/$SUITE-heap.json"
```

All arm arrays are before, after. The search rows named active and
no_draws are additional summaries across groups by phase, defined by
whether any draw of the tested sampler occurred. A single assignment in
an already determined position can still have preparation cost. Retain
the per-group breakdown and the raw trace. Do not sum overlapping rows.

For the throughput estimates, sum paired native times in the stratum
then report 100 × (before / after − 1). The absolute times divide each
batch by its iteration count. A single iteration of the 32-draw variant
includes all 32 draws plus preparation and drop. The two intervals
independently resample whole deal clusters or two-order time blocks,
keeping the original request streams together. Report the slowest view
and number of slower views even if the total improves. Single-deal
strata have no deal interval. No statistical claim follows from a
fixed panel of rare constructed positions about ordinary play frequency.

## Private overflow storage on the current sampler

The separate buffer comparison checks whether carrying an empty split
vector across replies in one rollout reduces allocation work. Use
`dec28cd` and `336764d` as recorded in build.PINS. Both already have
the reusable plan. Use the same candidate flag and private adapter and patches on
each side. Keep native sample tracing intact for the counted profile.
Only the heap overlay applies search.patch to this pair. Require exact
decision summaries between the two instrumentation modes. The updated context
in private-after.patch also applies to 01119aa without changing its
staged source. Keep all existing historical studies on fc0c354.

Use a fresh ROOT and set ORIGINAL to the archived private sampler root.
The original counted seal is
`48a6f491ad469cb5ef785c23d6f5a4909e589b66f34d6956d6460665cddabab8`.
The original smoke and full before.views hashes are pinned separately.
The new driver copies those files, replays the exact prefixes, asserts
all native view fields, and skips discovery. It never uses historical
decisions as reference labels. Reuse the common build and verification
commands above with PAIR=buffer, KIND=counted. After the corresponding
clearances, supply the two verified manifest pins in LEFT and RIGHT.

```bash
uv run --no-sync python -m experiments.sampling.run "$ROOT" buffer controls "$LEFT" "$RIGHT" "$ROOT/controls"
uv run --no-sync python -m experiments.sampling.run "$ROOT" buffer smoke "$LEFT" "$RIGHT" "$ROOT/smoke" --views "$ORIGINAL/smoke/before.views"
uv run --no-sync python -m experiments.sampling.run "$ROOT" buffer counted "$LEFT" "$RIGHT" "$ROOT/counts" --views "$ORIGINAL/counts/before.views"
```

The controls stage compares ten dc30 private profile cases under both A
and B, retaining ticket, deal and path digests and the full decisions.
Both builds must replay the same 300 views, 600 one-draw and 32-draw
batches, and 242 fixed searches. Require the exact plan and positive
split counts, attempts, draws, sampled hand and path digests, visits,
choices and ordered estimate bits. Summed final overflow capacity may
differ on search rows because it includes previously allocated space.
The isolated micro path never reuses a vector across plans. Its counters
and heap measurements must agree in full.

Build both heap versions after counted validation. Use the existing
calibration, heap and report commands above with PAIR=buffer, the fresh
counted reference seal, and both new heap pins. The report's
`allocation_effects` lists each row, including view 128, and summaries
by phase without counting overlapping strata twice. Compare request
counts and gross requested bytes overall, in play and on view 128.
Require reductions in both measures in all three comparisons. Inspect
each increase in peak memory and each regression. The first fixed search
can leave 19,456 bytes in the historical worker's tree storage. Both
arms must have the same residual and subsequent searches must have zero
change. Report capacity separately from requests and peak. No clock
stages are supported for this pair.

## Compact suit splits on the current sampler

Compare `703bf6f` with `00fb779` using the counted and heap stages only.
Set ORIGINAL to the archived outer sampler root. Its original full
counted seal is
`3b90a7f3b0622a223371723ba06ef6aa381df29da17a2ebe9ca827ef3c71209d`.
Reuse the 300 original views and their fixed seeds, including views
631 and 98. The new comparison needs a fresh ROOT, fresh manifests and
its own control, smoke, counted and heap seals. Keep the historical
results and harness at their original revisions.

Use the archive commands above with PAIR=compact and KIND=counted. Both
sides use the same search patch, driver and outer adapter. The counted
patch applies after copying the modules and checks every fallback in
Rust. Verify that only `rust/src/sampling.rs` differs between the two
staged archives. Check both manifest pins before each stage. Run the
following steps separately after clearance, stopping on any discrepancy.

```bash
uv run --no-sync python -m experiments.sampling.run "$ROOT" compact controls "$LEFT" "$RIGHT" "$ROOT/controls"
uv run --no-sync python -m experiments.sampling.run "$ROOT" compact smoke "$LEFT" "$RIGHT" "$ROOT/smoke" --views "$ORIGINAL/smoke/before.views"
uv run --no-sync python -m experiments.sampling.run "$ROOT" compact counted "$LEFT" "$RIGHT" "$ROOT/counts" --views "$ORIGINAL/counts/before.views"
```

Require five native controls on both sides, the twelve reference stream
digests and the two additional candidate tests in
[the adapter guide](../experiments/sampling/ADAPTERS.md#compact-suit-rows).
The full comparison covers 1,800 component rows and 242 fixed searches
per version. Require all count fields except payload bytes to match,
including ticket, deal and path hashes. Also check the next RNG words,
choices, visits, ordered estimates and full decision fields. Each
positive split contributes 32 bytes before and 24 after.

Use the regular construction-only batches to recover the exact number
of splits per public plan. Check it against every other component batch
on that view. In each search subtract this root from total splits and
show the cumulative remainder separately for the one-draw private
fallbacks. The number of fallbacks must agree with the excess plans
over one and the excess draws over 96. A plan can have zero splits.

Only after verifying the counted seal, stage both heap builds with
PAIR=compact and KIND=heap. The private patches disable six sampler
hooks and the ticket and tree hooks. The test module remains available
to unrelated callers. Verify allocator calibration on both builds and
use the heap and report commands above for both suites. Compare the
fresh counted decisions against both heap decisions. Each heap
component row measures one plan. Counted payloads accumulate across
all plans in the row. Use the per-view heap results to inspect allocation
counts, gross bytes, retained bytes, peak and residuals. Record every
peak increase, including any regression on 631 or 98. The same initial
19,456-byte worker spare is allowed as in the buffer comparison.
This comparison makes no throughput estimate.
