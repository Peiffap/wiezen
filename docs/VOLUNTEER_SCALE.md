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

## Next test on fresh hands

**Design only.** Does converting noisy four-world prices to probabilities
amplify forecast errors? Another possible source is the auction model. A bidder
in `History::prices` prices standing contracts and models invitations
and the asker's opt-out. Rust A also evaluates subsequent overcalls and
reopening on its outer deals. Repeatedly favoring a different action
from Rust A would justify testing this approximation separately.

### Freeze before generation

Benchmarking owns the seed manifest, serial slot and independent
scoring. Freeze the test revision, executable digest, input hashes,
caps and disjoint streams before running. Reuse the sampling *scheme*
above on 144 new ordinary deals. Take the first 64 actual opening
Vraag hands or report the shortfall. Retain every response opportunity,
including passes, raises, nonjoins and hands that end in redeal.
Use no hands, draws or labels from any prior panel. Require exact replay
of each Rust A choice at 192 sweeps and initial effort four. Then collect
three independent actor choices per view. Use three pricing streams independent of
the actor runs. Give the responder only its own hand and strict public
prefix. No later actions or actual partner holdings enter pricing.

### One ordered bank per view and pricing stream

Engine owns the test-only Rust comparison. Use `Bidder::sample` once for
16 worlds with width two for nested replies. Split this bank in order at
offsets 0, 4, 8 and 12. Preserve each world's sampling ticket, actual
allocation, weight and four reply seeds. Reuse the native menu loop in
`History::prices` and `Settings::normalize` with scale two and the 5%
uniform component throughout. Preserve the ordinary legal order, disable
experimental shortcuts and use no cache across blocks or views. Do all
pooling in Rust on unrounded values, keyed by action in legal order.

| Forecast | Input and operation | What it checks |
|---|---|---|
| First four | Price block zero with fresh trees | Present cost and prediction |
| Continuous | One 16-world call with ordinary tree reuse | Deeper pricing |
| Pooled prices | Fresh trees per block, average four point vectors, normalize once | Effect of resetting search compared with continuous |
| Pooled probabilities | Normalize each of those same four point vectors, then average the probabilities | Effect of converting noisy prices before averaging |

Require exact replay against the ordinary four- and 16-world calls,
including every option, ticket, price, probability and visit. Check
the split against the continuous bank **in order** inside Rust. Verify
the nested draws by absolute world index, legal action, actor and
invitation or acceptance path, including every child ticket. Compare
sampled allocations in memory and emit only counts and digests.
Exclude tree-dependent decisions from the ticket digest. Stop on any
unexplained missing path, offset mismatch or partial menu. Never restart
the sampler with the same seed at each boundary.

The two pooled forecasts share a single set of four price calls, giving
an exact fixed-work contrast. Count that work once. The first block
also supplies the baseline. Charge all validation replays separately.
Report total and per-view visits for continuous and reset trees, splits
by direct, invitation and acceptance work, sampling calls, tree starts
and any cancellations. Report ratios and tails including zero-visit
cases. Equal world counts alone cannot establish equal cost. If the
visits differ, report the reset contrast at equal worlds only. No
claim about throughput or a clock budget follows from these counts.

### Interpretation and exit

The primary difference is **join Brier loss of pooled probabilities
minus pooled prices** against the original response. Negative favors
averaging probabilities. Use the paired hand analysis above, preserving
all three streams together. Score the independent actor repeats as a
separate check. Report continuous minus first four and pooled prices
minus continuous separately. Include full-menu and binary log losses,
bias, same-menu rank, variation across streams and hands, leave-one-hand
ranges and the largest paired losses. For each price vector distinguish
strict join favorites, ties and lower prices. Count mistaken favorites
and their persistence across streams without filtering on mistakes.

A gain from averaging probabilities on identical prices isolates the
conversion effect. A change between continuous and reset prices points
to tree reuse. Stable errors even at 16 worlds motivate a test of the
bidder's auction model, but cannot identify its cause by themselves.
Keep the current policy if gains are uncertain, reverse on fresh labels
or worsen full-menu loss. Retire the losing test path at its pinned
revision. Even a useful forecast needs a separate comparison against
the four-world baseline on downstream seat points at matched total work
before it could change play.
