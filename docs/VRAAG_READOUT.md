# Reading the paired Vraag forecasts

**Archived.** Use clean `b77da63` for these two commands. See
[results and immutable pins](VRAAG_RESULT.md#evidence-and-reproduction).

The [assessment](VRAAG_ASSESSMENT.md) compares variation from four
repricings of the same 128 proposals. This reader is for simulated
bids only. It has no human choices, playing-strength outcomes or
selection rules for another experiment.

Use the [registered audit](VRAAG_REGISTRATION.md) on the original clean
`52e704a` checkout first. Preserve that checkout and all files in the
absolute study directory `ROOT`. The reader binds the same freeze
`fc195d1a89ca7a90586d24d5dc9b606ea5bc2aa0c222965dacfdfa28779b945e`,
the original binary and both stage ledgers. Incomplete collections and
failed pricing work checks have no replay path.

## Gate 1 · replay

Wait for the independent forecast audits and explicit approval naming
the full completion digest and reader commit. Set `COMPLETE_SHA` and
`READER` from that approval. Use a separate clean checkout at the exact
reader commit. Keep a single low-priority worker throughout. The output
must be a fresh sibling of the study directory.

```sh
set -eu
test "$(git rev-parse HEAD)" = "$READER"
test -z "$(git status --porcelain)"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
PARENT="$(dirname "$ROOT")"
nice -n 15 uv run --no-sync python -B -m experiments.mechanism.vraag_seal \
  "$ROOT" "$COMPLETE_SHA" "$PARENT/truth"
```

The only native call is the existing ordered label replay, once for
each selected prefix in one file. No pricing, new proposals or play.
Check the returned seal independently against the five files. Match
the actor, menu, view, bids and original deal to the forecast records.
Check all four repricings against the feasible owner masks. Across
generators the original deal must agree for a given hand and redraw.
Across redraws the observer's original hand must agree. Keep the
sealed files in place. Stop here until the independent readback and
a separate reporting decision.

## Gate 2 · report

Use the approved replay digest as `LABEL_SHA` and the same approved
completion and clean reader. This step makes no native call. A fresh
sibling directory is required. Never overwrite or resume a partial
export or report.

```sh
set -eu
test "$(git rev-parse HEAD)" = "$READER"
test -z "$(git status --porcelain)"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
PARENT="$(dirname "$ROOT")"
nice -n 15 uv run --no-sync python -B -m experiments.mechanism.vraag_report \
  "$ROOT" "$COMPLETE_SHA" "$PARENT/truth" "$LABEL_SHA" "$PARENT/report"
```

The printed digest covers `seal.json` with both approval pins, the
reader revision, freeze and four file hashes.

- `report.md` gives the strong-bid comparison against ordinary A and
  independent orientation I, work checks and adverse examples.
- `summary.json` retains all recorded work, missing views, exposure,
  repeat pair order, bootstrap settings and both decisions.
- `views.jsonl` preserves all signed view differences. For each uncertain
  card in `cards` the matching row in `half_squared` follows the six
  repeat pairs in the summary. Each repeat retains raw zero cases,
  support, count losses and calibration totals. The range is maximum
  minus minimum over the four repeat estimates.
- `groups.jsonl` gives all generator and history groups, including
  empty groups. CA is balanced minus ordinary, CI balanced minus
  independent, CB balanced minus v2, CU balanced minus uniform and IA
  independent minus ordinary. Positive loss differences mean harm.
  The two margins instead subtract 90% of the respective control.
  Positions follow clockwise order from the opening seat. Hand signs
  are negative, zero and positive counts, in that order. Histories
  can belong to several groups. Common support matches hand and redraw
  across generators without requiring the same auction prefix.

Only cards with at least two feasible owners enter owner comparisons.
Every such card contributes all of its feasible seats to calibration
in each repeat, including feasible seats with zero sampled mass. Tenth
bins retain counts, mean forecast and observed frequency. Null means
the summary is unavailable. These counts describe the pool of predictions.
For losses, average applicable cards or other seats within a view,
keeping repeats paired, then applicable redraws and finally equal hands.
Views without uncertain cards still contribute strength and work.

The registered 10,000 paired resamples use PCG64 seed 20261229 and
multinomial counts on sorted hand IDs within each position. Keep the
two redraws of each sampled hand together. Neither the six pairs nor
the three generators multiply the number of independent hands. The two
variance criteria and both work checks only determine eligibility for
review. Retain the current player even if all four pass.
