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
