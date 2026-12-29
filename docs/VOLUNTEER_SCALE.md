# Does a sharper bid model correct overprediction?

> Run the archived `experiments.mechanism` commands from [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).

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

## Decision on scale

**Keep scale two in the opt-in model and keep Rust A as reference.**
Sharpening moved the average join probability closer to the observed
rate, but made individual predictions worse. The model became more
confident even when it favored the wrong action.

The [frozen launch](https://github.com/Peiffap/wiezen/commit/aa0a484f7c1fa1d06bb521f4ef540644d2ec9586d03627d238e4a8ebfa88e144)
used the b94b789 Rust test executable. The e3dc5c9 audit and 3742dbc
reader checked all 166 opportunities from the first 64 of 107 opening
Vraag hands in 144 consecutive deals. All 166 original searches replayed
exactly. In 498 paired menus, prices, option order, tickets and work
matched across 13,446 options. Pricing took 1,770,316 visits per scale.
The whole study used 22,620,572,228 visits including generation, replay
and independent searches.

There were 15 joins originally and 36 across 498 fresh responses. Giving
each opening hand equal weight, the rates were 10.68% and 7.99%.
Predicted rates fell from 12.31% to 9.61%. Each row below scores one
forecast at a time. Positive differences mean more error at scale one.

| Label | Loss | Scale 2 | Scale 1 | Change [95% paired hand interval] |
|---|---|---:|---:|---:|
| Original | Join Brier | 0.0844 | 0.0924 | +0.0080 [0.0021, 0.0146] |
| Fresh repeats | Join Brier | 0.0679 | 0.0751 | +0.0072 [0.0018, 0.0133] |
| Original | Full-menu log loss | 0.8850 | 1.1019 | +0.2169 [0.1163, 0.3398] |
| Fresh repeats | Full-menu log loss | 0.8825 | 1.0463 | +0.1638 [0.0957, 0.2464] |

Removing any one hand left Brier changes positive, from +0.0066 to
+0.0086 originally and +0.0057 to +0.0077 on repeats. Ranking across
hands with the same menu changed little. With three calls averaged,
rank scores were 0.886 at both scales originally and 0.931 versus 0.929
on repeats. Only a few hands supplied positive examples.

| Meegaan price | Calls | Hands | Forecast 2 → 1 | Original / repeats | Brier change, original / repeats |
|---|---:|---:|---:|---:|---:|
| Above every rival | 43 | 32 | 66.8% → 77.6% | 40.6% / 35.4% | +0.0689 / +0.0825 |
| Tied at the top | 3 | 3 | 47.4% → 47.7% | 0% / 22.2% | +0.0026 / +0.0017 |
| Below a rival | 452 | 64 | 6.9% → 2.7% | 8.0% / 5.6% | +0.0032 / +0.0007 |

The 43 strict favorites came from 33 views. Another action won in 24
of 43 original comparisons and 81 of 129 repeat comparisons. For ties
the counts were 3 of 3 and 7 of 9. Views can move between groups with
the pricing stream. These raw counts differ from the hand-weighted
rates above. Below a rival, full-menu log loss still rose by 0.2121
originally and 0.1490 on repeats.

Averaging three probability vectors before scoring cost three calls.
The Brier difference shrank to +0.0004 [−0.0040, +0.0059] originally
and −0.0004 [−0.0041, +0.0042] on repeats. Repeat binary log loss
improved by 0.0182 [0.0028, 0.0308]. This leaves open how much noise
arises before converting prices into probabilities. These forecasts
describe bounded Rust A choices. Human behavior, playing strength
and time per turn remain unmeasured here.

## Follow-up

The [matched volunteer study](VOLUNTEER_POOLS.md) separated the effect
of restarting private trees from the effect of normalizing a noisy price
vector. Its [original design](https://github.com/Peiffap/wiezen/blob/230d31f/docs/VOLUNTEER_SCALE.md#next-test-on-fresh-hands)
remains pinned with the historical probe.
