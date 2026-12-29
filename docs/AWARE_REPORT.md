# Checking frozen auction forecasts

Use the Rust `frozen_pilot` test from the [auction experiment](AWARE_AUCTION.md)
and an empty output directory. Keep the executable digest, revision, global
visit cap and all three input files with the outputs. Run from the repo root.

```sh
uv run --no-sync python -m experiments.aware_report "$WIEZEN_AWARE_DIR" > "$WIEZEN_AWARE_DIR/summary.json"
```

The Python reader never replays a deal, computes a likelihood or fits a
policy. It checks each ordered menu, raw forecast, observed label, inherited
source, actor fingerprint, effort and visit balance. A failed stage or
missing completion marker invalidates the run. The report fingerprints all
files. Treat the independent proxy seeds as predictors and the native search
choices as labels. A proxy probability for an action need not equal how often
a bot actually chooses it.

The outer forecasts use four worlds (sixteen for V16 and G16). The
one-world diagnostic addresses the proxy used for private replies.
A, V2, V16, G0 and G16 have no fitted action labels. Their standalone
forecasts at each common resolution provide identical raw controls.
G1 consumes the complete G0 fit. G2 consumes the complete separate G1 fit.

## Reading the JSON

- `forecasts[worlds][predictor].cross[target]` reports mean log probability
  (higher is better), multiclass Brier score (lower is better), then their
  paired changes against the raw forecast at that resolution. Score the
  same target label under each forecast. Compare different target
  generations as well as an arm's own choices.
- `support` gives matching training examples, total kernel mass and the
  fraction without donors. A missing menu leaves the raw prediction intact.
  This standalone support differs from coverage of historical bidder
  forecasts inside the search, reported under `work`.
- `prefixes` reports predicted and observed join rates only where the join
  option is available. `discrimination` compares the two scripted hands at
  the same prefix, ordered menu and leading raw action. It gives the absolute
  difference in first-to-second price margin and the total variation
  distance between forecasts. Compare the same pairs before and after transfer.
- `repeat` reports choice disagreement and forecast total variation between
  independent streams on the same actor view. `transitions` uses identical
  streams across policies. `returns` counts G0 and G2 agreeing while G1
  differs. A return can arise from noisy decisions.
- `work` separates decision visits, embedded outer and inner evidence,
  invitation and opt-out subsets, standalone proxy visits and search ESS.
  The four Vraag branch totals count simulated joins, acceptances alone,
  declines and displacement. They do not measure naturally observed rates.

Means first average repeats within each deal. Intervals use 10,000 paired
whole-deal resamples. They describe the sampled mix of synthetic fixtures.
The native pilot uses two sweeps at private effort two and intentionally
contrasting hands. It cannot establish calibration on naturally generated
histories, point regret under an independent reviewer, cycles, equilibrium,
or playing strength. Keep follow-up natural observations, deeper reviews
and validation deals separate from this development check.

## Independent review

Reuse the same Rust test executable and a fresh destination. Set
`PROBE` to that executable and `SHA` to its pinned SHA-256 digest.
Only run in a coordinated fixed-work slot.

```sh
RAYON_NUM_THREADS=1 nice -n 15 uv run --no-sync python -m experiments.aware_review \
  "$PROBE" "$WIEZEN_AWARE_DIR" "$WIEZEN_AWARE_DIR-review" --sha "$SHA"
```

This prices the full legal menu at 128 sweeps and private effort four.
The two reviewers use the same two fresh streams per view (da1e and
standalone proxy da1f). Every selected action receives both prices.
Only accept a directory with `complete.json`. Per reviewer the summary
columns give estimated loss to its own noisy selected action, then point
gains over V2 and G0, then the fractions where its two streams disagree
on the sign of those gains. The comparison to a reviewer's own choice
can overstate regret through maximization bias. Prefer paired differences.
Both reviewers use a different model of future bidding from G0 through G2.
