# Registering paired Vraag forecasts

**Archived.** Use clean `52e704a` for the forecast commands below.
See [results and immutable pins](VRAAG_RESULT.md#evidence-and-reproduction).

The [assessment plan](VRAAG_ASSESSMENT.md) fixes the population, work
limits and later comparisons. The source review covers the forecast
stage only. The independently checked pins below identify the materials.
Registration and collection each require separate approval.
Use the archived [pilot instructions](VRAAG_COUPLING_COST.md)
at `82f3c51` for the older cost-only experiment.

## Before registration

Use the same clean archived checkout of `113d1b0` and paths described
in the [pilot audit](VRAAG_COUPLING_COST.md#read-only-checks).
Keep `PILOT_STUDY` as the earlier auction-length pilot. Supply the
original five control files in `COST`, the sealed #212 study directory
in `VRAAG` and a separate assessment control pack in `NEW`. After
approval, check seven synthetic Vraag tests, one fallback test and
the teacher and four bank files in plain, exact-cap and one-short
forms. Preserve the 37 original files and the new 37 files separately.

The #215 synthetic pack on `c75d564` passed the seven tests and fallback
control. Teacher and four bank charges were 288,064, 792,632, 781,924,
795,492 and 789,216 visits. Each one-short run failed by one visit.
These checks use synthetic positions only.

| Verified artifact | SHA-256 |
|---|---|
| Probe | `2a9dfffdf7cc2d2727396bcc9826fee56704ff74c449aa2b8b8ca8a8e27bfbd6` |
| Manifest | `43640628d247f762c110029389ee4fa9ebddccd3b6746342bf16cfa8bdcb0348` |

Only after clearance for offline verification, use a fresh inventory path.

```sh
uv run --no-sync python -m experiments.mechanism.vraag_assessment controls "$NEW/smoke"
uv run --no-sync python -m experiments.vraag_history \
  "$ARCHIVE_201" "$ASSESSMENT_201" "$LEAD_ARCHIVE" "$PATHS" \
  "$LIBRARY" "$RESPONDER_FREEZE" "$PILOT_STUDY" "$OUTER" "$PRIVATE" "$PICKER" \
  "$COST/smoke/teacher.in" "$COST"/smoke/bank{0,1,2,3}.in "$VRAAG" \
  "$NEW/smoke/teacher.in" "$NEW"/smoke/bank{0,1,2,3}.in > "$INVENTORY"
```

Reconstruct the original 752-file inventory and compare it to the
sealed pilot. Check both pilot stage requests against the ledger.
The five new controls raise the expected total to 759 paths, including
the repeated teacher fixture. Preserve all earlier reservations, even
skipped slots. Check 1,359,840 proposed slots against each other and
the prior direct and derived keys. Review any intervening requests
before accepting this inventory. Keep dd7b–dd7f unused.

## Forecast audit

A separately approved registration binds the input order, synthetic
controls, inventory, source and binary to a clean checkout. Collection
requires another approval. The only capped stages are the teacher and
the assessment probe. The second stage receives exactly what remains
of 36 billion visits. Every A, I, C and B call counts, including views
that cannot change. Retain the stop record, failed work, unknown costs
and all partial files on failure. Never retry a failed collection.

The reader checks every ordinal, absolute event, menu, direct trace,
orientation and work record. For full blocks it inverts the permutation
to check for repeated independent index sequences even when the words
change. It recomputes mass and effective sample
size from emitted log weights, checks distributions in absolute seat
order and compares all five arms at identical shifted log weights.
Every repeat shares the same proposals and U distribution. Unknown
cards and nonempty histogram bins must agree across positive weightings.
For each cell U supplies the number k of contributing proposals.
The weighted probability must lie between the sums of the k smallest
and k largest normalized weights, including k equal to zero or the
entire bank. This is a necessary check and cannot reconstruct which
proposals contributed. The reader keeps one view's forecasts at a time.

The ledger includes output file bytes. The summary records actual and
skipped proposals, shuffles and independent selections. These counters
do not establish allocator or CPU costs. Ratios use pooled A visits,
including unchanged views. Each position and generator retains exposed
and unexposed counts, zero-view hands and null ratios at zero A.
Only the two strong work comparisons determine `passed`. The cost
pilot's exposure thresholds have already served their purpose.

A completion seal alone gives no access to labels. Require independent
readback, both work gates and separate approval before native replay.
Use a separately verified replay seal and another approval before
scoring. Future calibration must retain feasible owner probabilities
of zero, count every feasible seat-card prediction by stratum and
show empty bins with zero denominators. Only replay determines hard
feasibility. No assessment request, label or score belongs in Git.

## Archived launch and readback

The exclusion audit at `7c9be36` matched all 759 paths, 43,702 distinct
large request and library keys, 883 sampler streams and 3,785 synthetic
slots. These sets can overlap. It retained every earlier reservation
including 226,640 dd60 slots. The inventory reader uses only archived
requests, metadata and reservation formulas.

| Record | SHA-256 |
|---|---|
| Inventory | `aa28ece8617d25b2943e1bf21093e5ca826baabebea1abbf98439728dae0ae83` |
| 1,359,840 slots in reservation order | `0df25d16124b2123faad78ad023e09937529f13bf2494d6caa97f36f7d94b189` |

These commands correspond to three separately reviewed steps.
For registration, use the reviewed clean harness with the inventory
pin in source, the original compiler record and binary in `NEW`, and
a fresh absolute `ROOT` outside the repository. Check the harness commit
and status before each step. The earlier inventory audit revision is
insufficient for registration.

```sh
test "$(git rev-parse HEAD)" = "$HARNESS"
test -z "$(git status --porcelain)"
nice -n 15 uv run --no-sync python -m experiments.mechanism.vraag_assessment freeze \
  "$ROOT" "$NEW/probe" "$INVENTORY" \
  aa28ece8617d25b2943e1bf21093e5ca826baabebea1abbf98439728dae0ae83
```

Record the resulting freeze digest. Require independent confirmation
of the digest, all 576 ordered requests and the exact binary before a
separate launch decision. On launch approval only, start one serial
worker and share `ROOT/index.html`. Use the approved digest, not a hash
taken from an unchecked directory.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.vraag_assessment run \
  "$ROOT" "$FREEZE_SHA"
```

On clean exit, give reviewers the exact completion and ledger digests.
For readback keep the original directory in place because the native
manifests record absolute paths. Restore the exact clean harness given
by `probe.json` and compare against the reviewed commit. The audit never
invokes the executable. Verify the independently supplied completion
digest both before and after readback.

```sh
test "$(git rev-parse HEAD)" = "$HARNESS"
test -z "$(git status --porcelain)"
printf '%s  %s\n' "$COMPLETE_SHA" "$ROOT/complete.json" | shasum -a 256 -c -
nice -n 15 uv run --no-sync python -m experiments.mechanism.vraag_assessment audit \
  "$ROOT" "$FREEZE_SHA"
printf '%s  %s\n' "$COMPLETE_SHA" "$ROOT/complete.json" | shasum -a 256 -c -
```

Stop on any discrepancy. An incomplete collection remains in place for
failure review only. Never invoke `run` to verify an archive.

See the [separate replay and reporting gates](VRAAG_READOUT.md) for a
completed and independently verified forecast collection.
