# Cumulative search throughput for changes 27 through 29

Reproduce the 28 December reservation on [128 development IDs](fixed_development.txt).
This is an isolated historical comparison. No current engine, table, saved
games or training data is needed. Use only a verified copy of positions-001
with library SHA-256 `bec929d7473b0f5410e3932dd557fa8fdcc203fd11fbe17fe57482d602f5ac59`.
Do not consult the held-out results.

The harness and baseline are 7e7ad87 before #27. The candidate is
34cd65f after #29. Use two new clean checkouts and empty target directories
with uv 0.14.0, CPython 3.15.3 and Rust 1.101.0 on the same host.
For each build, remove any local compiler overrides, run
`CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=1 uv sync --locked --reinstall-package wiezen-assistant`
and check the release profile (level 3, fat LTO, one codegen unit,
feature rl). Save two dedicated extension copies and a manifest per
copy with binary digest, source, Rust tree, cleanliness, lockfiles,
toolchain, flags and host. Check that the only intended difference
is source. Leave both checkouts unchanged and cool the host.

On a coordinated idle Mac set BUILDS to a fresh directory,
LIBRARY to the frozen library directory, OUT to a second unused directory.
From the analysis checkout run the following.

```sh
uv run --no-sync python -m experiments.fixed_build "$BUILDS"
# Inspect the two manifests and wait for the quiet slot after cooling.
uv run --no-sync python -m experiments.quiet_pair "$BUILDS" "$LIBRARY" "$OUT"
uv run --no-sync python -m experiments.fixed_audit "$LIBRARY" "$OUT"
```

The guard checks before launch, every five seconds and at completion.
Both CPU limits must be 100 with no warnings. Defer active searches,
reviews and builds. Reject a sampled external process using 25% of a
core or aggregate load reaching 60% of a core. Only aggregate load is
saved. Sampled checks can miss short spikes. Reject any known disruption.
The guard stops only its own isolated comparison. Keep interrupted
artifacts and start a fresh run in a new directory when clear.

The unmodified runner alternates AB/BA within and between rounds.
Validate all 2,816 pairs, including two warmup rounds. Require 32 draws,
the exact phase, case, stream and order, and all non-time fields identical
across builds and repeats. Discard warmups for timing. Report native
throughput change as 100 times the ratio of summed A to B durations
minus 100. Show wall, order, round range and source sensitivity.
Resample ten adjacent two-round blocks for timing, separately resample
cases with replacement within their original selection cells for mix
sensitivity. Keep all repeats of a selected case together. Use 10,000
draws with seed 20261230 and descriptive 95% percentile intervals.

The panel has 40 bids, 16 unjoined decisions and 72 plays. Each phase
is half constructed and half ordinary. Use the original constructed
scenario as the cell. For ordinary play cross early, middle and late
(0–15, 16–31, 32–47 played) with the offset within the trick. Separate
opening bids from replies. Use one cell for ordinary unjoined decisions.
The deliberately balanced sample cannot estimate the natural mix or
predict playing strength. Withhold speed conclusions after any failed
guard, parity check or unresolved order effect.

For an interrupted run with complete pair records, leave its outputs
unchanged beside the original builds (sibling directory named `builds`).
Use `--parity-only` on the audit command to check each recorded pair
against the planned order, original builds and earlier repeats. This
path always withholds timing. Never stitch together interrupted runs.

## Separate private tree comparison for #31

Use new dedicated copies for A at 34cd65f and B at 327d0e8. The only
intervening change in #30 was documentation. Keep the clean measurement
checkout at 7e7ad87 in HARNESS, including its own Python environment.
The first experiment's baseline checkout can supply HARNESS read-only.
Choose a fresh parent outside Git, including a new builds directory.
Run each step separately after coordination. Keep build, cool-down and
timing slots distinct. No prior measurements enter this comparison.

```sh
uv run --no-sync python -m experiments.fixed_build --study 31 "$PARENT/builds"
# Verify both manifests and host conditions before the reserved slot.
uv run --no-sync python -m experiments.quiet_pair --study 31 --harness "$HARNESS" "$PARENT/builds" "$LIBRARY" "$PARENT/run"
uv run --no-sync python -m experiments.fixed_audit --study 31 "$LIBRARY" "$PARENT/run"
```

All guard thresholds, draws, ordered IDs, repeats, parity gates and
primary intervals above apply. The default commands still reproduce
the original #27–29 comparison. An interrupted run requires the same
study argument with `--parity-only`.

For play, also report 54 cases with 21–52 cards remaining, 11 with
11–20 and seven with 1–10. Count cards still to be played from the
recorded pre-action position. Report the 18 late cases together as
an overlapping summary. For each band the exploratory case interval
resamples within ordinary and constructed sources. The timing interval
still resamples paired blocks. For the shortest seven give each case's
mean B minus A milliseconds per decision and the throughput change
without that case. Flag reversals across orders or case exclusions.
These seven positions contain six to nine remaining cards and cannot
establish an effect across all endgames. Created record bytes, retained
capacity and peak memory are separate from throughput.

## Private reply memory at #59

Use a separate allocation probe on the exact historical base
`af769ace363c64cbedf50d9a9ac97fc6fb27c3394570995c0b1189164de636ac`
(Rust tree `b31a8823340dd034ca05544361a4ace814c70baab337cd3277d739e5499604e8`).
Record the instrumented source and compiler settings separately and
verify the executable against the build record before and after each
process. The reader records its digest but cannot authenticate the
source code from the binary alone. This is separate from all timing.

Follow the [historical memory audit](REPLY_MEMORY.md) for the canonical
build, panel, run and verification commands. Use the same frozen
library, keep the 40 bids and 16 unjoined decisions in original order,
and choose fresh PANEL, LOGS and OUT paths. Both arms use 96 fixed
sweeps and the same streams, fingerprints, actors and legal order.
Require the original hashes for both input formats. Do not select by
cost. Use a fresh directory for any retry.

Require bitwise point and positive-settlement estimates, actions,
initial and confirmation counts, full evaluations and eliminations
to agree. Allow only unchanged or fewer visits in bounded replies.
Check spare capacity carried between successive decisions, including
the empty start on ID 614. Reject unexplained residual bytes.
Keep the cold observation separate as well as in the complete panel.
Report medians, nearest-rank 95th percentiles and maxima with IDs by
phase, plus paired B minus A changes. Distinguish total requested
bytes from peak live requested bytes and retained capacity. Parked
tree bytes already contribute to the peak and must never be added
again. These counters do not measure process RSS or elapsed time.

## Uninstrumented reply timing at #59

Use a **separate** release build of historical af769ac. Later cache changes,
including #149, are outside this comparison. The memory executable contains
allocation hooks and must stay out of timing. Use the same positions-001
library, 56 decisions, fixed 96 sweeps and streams as above. Reserve
separate serial build and quiet measurement slots. Check app health,
load and thermal status before either. Do not time under contention.

### Prepare after build clearance

From a clean, pinned analysis checkout with the toolchain above, set ROOT
to a new absolute directory outside Git and LIBRARY to positions-001.
The build command creates one clean detached af769ac worktree and
dedicated extension copy. Verify the printed manifest SHA-256, revision,
Rust tree, compiler settings and binary digest independently. Record PIN
as that approved manifest digest and preserve this analysis revision.

```sh
uv run --no-sync python -m experiments.reply_timing prepare "$ROOT" "$LIBRARY"
```

The allocation comparison supplies a fixed-work checksum across both
policies. To reproduce it offline from the [memory guide](REPLY_MEMORY.md)
set MEMORY to that study's output directory. The projection preserves
order, observations, choices, raw float bits, both stages, evaluations,
eliminations and visits. It excludes machine-specific allocation sizes.

```sh
uv run --no-sync python - "$MEMORY/memory.jsonl" <<'PY'
import sys
from pathlib import Path

from experiments.reply_audit import REFERENCE, signature
from experiments.reply_timing import read

assert signature(read(Path(sys.argv[1]))) == REFERENCE
PY
```

### Compare only after separate quiet clearance

Cool the host and use a new OUT for every attempt. Keep the playing app
responsive. The same guard as #27–29 rejects warnings, throttling, competing
workers and material load every five seconds. Discard known disruptions
even between samples. Share OUT/index.html while running. Keep all partial
records. A failed attempt cannot produce an accepted audit.

```sh
uv run --no-sync python -m experiments.reply_timing run "$ROOT" "$PIN" "$OUT"
uv run --no-sync python -m experiments.reply_timing audit "$ROOT" "$PIN" "$OUT" > "$OUT/audit.json"
```

One persistent process per policy loads the same copied API 14 binary.
Only one search runs at a time. Rust A and bounded replies alternate
first by case and reverse every round. A traced round compares the legal
menu, all estimates, paired uncertainties and allocation records. For
unjoined Vraag, Rust returns both actions with one searched acceptance.
Two plain warmup rounds and ten measured rounds follow. Each of the
13 rounds must reproduce the memory projection, including the exact
visit count of its own arm. The only permitted cross-policy work
difference is a visit reduction. Verify all 728 pairs before interpreting
the 560 measured ones. The saved audit checks the build, harness, panel,
guard readings and output digests again.

### Interpret by phase

Report bidding and unjoined decisions separately, then pooled. Primary
throughput change is 100 × (A seconds / B seconds − 1). Elapsed reduction
is 100 × (1 − B seconds / A seconds). Report both native seconds,
milliseconds per decision, visits and rates using each arm's own count.
The wall sensitivity includes the Python call and excludes IPC and
observation validation. Inspect both orders, ordinary and constructed
cases, round ranges, individual slowdowns and one-case exclusions.

Use 10,000 paired resamples of the five adjacent two-round blocks for
the timing interval. Separately resample whole cases within phase and
source, keeping all rounds for each case. Reset NumPy's generator to
20261230 per phase. Five blocks give limited precision. Treat conflicting
orders or intervals spanning zero as unresolved. A faster decision here
does not establish any change in game strength or current production cost.
