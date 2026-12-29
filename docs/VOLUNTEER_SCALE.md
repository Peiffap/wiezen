# Does a sharper bid model correct overprediction?

Freeze before generation. This is one independent development check of
an existing hypothesis, separate from [the depth study](VOLUNTEER_CALIBRATION.md).
At four worlds and width two, compare the current softmax scale of two
points with one point. Keep the 5% uniform component, full legal menu,
paired seeds, and all other settings unchanged. No scale sweep, fitting,
selection by predictions or change to the reference.

Use the same pinned b94b789 probe, config and 144-deal scheme as the
depth study. Shift every seed domain by hexadecimal 10 to dca0–dcaa.
Take up to 64 actual opening Vraag deals in order, keep every exit
and all voluntary opportunities to join, and report any shortfall.
Match all original 192-sweep Rust A actions, draws, visits, fingerprints,
actors and legal IDs on replay. Keep the original label separate from
the three independent search repeats. Pair all three price streams.
Use a fresh ROOT outside Git.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.volunteer "$PROBE" "$ROOT" --study scale
```

The two inputs must differ only at field nine. Require identical case
headers and exact price and meter tokens except the final price
probability and meter probability column 24. This includes every
ticket digest, visit charge and option value. Check positive normalized
probabilities and agreement across both outputs. A highest-priced option
including a tie cannot lose mass beyond numerical tolerance. Check that
unequal prices actually change probabilities.

## Endpoints

Primary contrast is scale one minus two in single-call join Brier loss
against the observed Rust A response. Also report binary and full-menu
negative natural log loss (lower is better), join bias, within-view
spread, three-price average loss and same-menu cross-hand rank, counting
ties half. Show the same losses separately against the average over the
three independent Rust A labels. Do not count the parity run as a label.
Retain harms, all nonjoins and rare alternatives. Account for all visits
including teacher generation and parity separately from price costs.

Use paired observations. Average the three single-call losses within
offer and offers within hand, then weight hands equally. Report 95%
percentile intervals with 10,000 paired hand resamples and leave-one-hand
sensitivity. Keep the previous matched rank estimator. For each price
stream split Meegaan below, exactly tied with or above the highest rival
on recorded values. Show support, mass changes and mistaken favorites
against both label sets. Give the same weight to each contributing
hand within a split. Sparse subsets can explain errors but cannot
establish transfer or justify promotion.

## Analysis command

After the generation seal appears, run the reader on a new REPORT
directory. This calls the [independent price audit](ORDERED_PROBE.md#price-scale-audit)
before emitting estimates. A failed gate invalidates the comparison.

```sh
uv run --no-sync python -m experiments.mechanism.scale_report "$ROOT" "$REPORT"
```

For secondary comparisons with fresh choices, score each of three
forecasts against all three independent labels at the same prefix.
Average the resulting nine losses before weighting hands. Count
mistaken top prices separately for strict favorites and ties. These
are counts of stream and label pairs, never independent samples.
