# Does sharing the bid-pricing seed matter on inspected positions?

This is a post hoc development extension of the [matched-world
study](ORDERED_SIGNAL.md), separate from the fresh stream experiment.
Only this diagnostic reuses dc00/dc01 tokens and the prices already
sealed for these decisions. Keep dc00–dc1f excluded from fresh work.
No parameter selection, promotion, speed or strength inference.
The list below was frozen before comparing the two stream policies.

## Scope

From each of four ordinary batches in panel order, take the first
two later bids and first two card views for each private generator.
Neither selection nor payoff enters the filter. Report each view once
including all memberships. Give each of the four observer clusters
equal weight within stage. There are repeated views and very few
independent hands. Retain all losses and agreements. Separately replay
the inspected Misérie case on synthetic d981000000000013 after 53,55
using its two existing 512-sweep v2 reviews. Keep that hand out of
all ordinary means.

- `256-0-strong-2`
- `256-0-strong-5`
- `256-0-strong-38`
- `256-0-shallow-2`
- `256-0-shallow-5`
- `256-0-shallow-38`
- `256-1-strong-2`
- `256-1-shallow-2`
- `260-0-strong-2`
- `260-0-shallow-2`
- `260-1-strong-2`
- `260-1-strong-6`
- `260-1-strong-27`
- `260-1-shallow-2`
- `260-1-shallow-7`
- `260-1-shallow-44`
- `264-0-strong-2`
- `264-0-shallow-2`
- `264-0-shallow-6`
- `264-1-strong-2`
- `264-1-strong-6`
- `264-1-strong-15`
- `264-1-shallow-2`
- `264-1-shallow-6`
- `268-0-strong-2`
- `268-0-strong-6`
- `268-0-strong-24`
- `268-0-shallow-2`
- `268-0-shallow-11`
- `268-0-shallow-20`
- `268-1-strong-2`
- `268-1-shallow-2`

## Paired stream experiment

Use one verified #133 binary for both exact ignored tests
`table::ordered_probe::ordered_bank` and
`table::ordered_probe::ordered_streams`. Record the test and digest
with each input and output. Hold all choices to 96 sweeps with the
original bidder-relative 4×2 evidence settings and effort four. Repeat
three independent pricing seeds for each of two independent proposal
and search streams. Reserve dc60 and dc61 for 128-proposal banks,
dc62 and dc63 for decisions and dc64–dc69 for prices, using cluster
and turn to reuse streams for repeated observations. Compare equal
sweeps and separately the subset within 5% actual visit imbalance.
This is a descriptive subset, with no attempt to adjust sample counts.

Verify native rejection, cyclic seat, duplicate and fresh-stage
controls before use. Ordinals count accepted proposals from zero
through confirmation, including repeated holdings. Check the first
proposal, all world and actor-view identities, A and uniform controls,
and at least one later price change. Abort on mismatches.

For each proposal stream report within-bank variation in normalized
weights and scores, effective samples, maximum mass, proper scores
and raw support on the same labels. For each search stream separate
choices, repeat disagreement and independent seat value from changes
in option estimates. Compare fixed legal representatives in native
order. Keep confirmation and initial estimates separate and pair
gaps only at equal sample counts. Record actual visits and pricing,
overlap, worst change and whole-observer uncertainty. The independent
fixed-holding prices measure transfer to one hidden redraw. They
cannot identify the true expected value at the actor's information set.

## Frozen build

- Engine 22a2bf0ee6a43a14b68db8d8f46e0f12615d357092bc3f1969516a611de657af
- Rust tree a09029e313f66c690f85fa84cffcfbd28a1ffb9d6cf278e85168a6cd478694bf
- Common executable SHA-256 bbcda2c6bf395b665cf023521f0ecd0b2897712f9d222d2b1cd5870a896ff713
- Engine controls passed including rejection, ordinal resets, odd and
  even confirmations and rotation. Smoke input SHA-256
  1139dcd4f4bda09a602a1e91b1d4410b25004e8eb2a57878ceef2e83a88c9360.

## Reproduction

Set STUDY to the four sealed batches, TAIL to the earlier Misérie
diagnostic and PROBE to the pinned release test executable. Use only a
coordinated serial slot with a fresh destination outside the checkout.
The driver checks no history, reference selection, first proposal,
changed informative prices and identical proposal and actor-view fields.

```sh
out="$(mktemp -d)/streams"
nice -n 15 uv run --no-sync python -m experiments.mechanism.streams "$STUDY" "$TAIL" "$PROBE" "$out"
```

Read the completed output against the same source folders. Use a
fresh destination. The JSON rows include individual prices, trial
counts and all three repeats within each stream. The effects arrays
give shared, per-proposal and their paired difference, in that order.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.stream_report "$out" "$STUDY" "$TAIL" "$out-report"
```

## Results on 29 December 2026

**Retain the shared stream.** Independent prices made some selections
more repeatable without improving average settlement here. The panel
covers 32 views, just 22 distinct observations and four independent
hands. Of 16 plays, nine were first voluntary plays and seven followed
a void. None qualified for both. The estimates below describe this
panel only. Intervals use 10,000 resamples of the four hands and have
very limited resolution. The aggregate mixes bidding and play by design.

| Stage | Changes / pairs | Per-proposal minus shared seat points [95%] | Worst change |
|---|---:|---:|---:|
| Later bid | 2 / 96 | −.026 [−.078, .000] | −1.250 |
| First play | 15 / 54 | −.161 [−.355, −.028] | −5.469 |
| After void | 5 / 42 | +.065 [.000, +.176] | −.188 |
| All | 22 / 192 | −.048 [−.087, −.008] | −5.469 |

At 96 sweeps the two arms used 1,145,692,604 and 1,145,914,952
selection visits, including 166,680,592 and 166,677,588 pricing visits.
The 191 pairs within 5% gave −.048. Observer means for 256, 260, 264
and 268 were .000, −.111, −.064 and −.016 points. Across the two
private generators, deeper gave +.015 and shallow −.110. On
`260-1-shallow-7` per-proposal selected ♥7 in all six trials. Shared
chose ♥K once, gaining 5.47 under the frozen fixed-hand reviews.
This example drives much of the apparent difference.

Within each of 64 view and proposal-stream combinations, compare
all pairs of three independent price seeds. Disagreement fell from
12.0% to 7.3%. Mean total variation in proposal weights was .300
and .299. Across the 128-proposal banks effective samples averaged
85.87 and 85.95. No true owners had zero support. Owner log change
was −.00090 [−.00331, +.00106], Brier +.00101 [−.00020, +.00191].
Turned-suit and high-card ranked losses changed by +.0017 and −.0147.

To separate price changes from changing winners, take the last two
distinct representatives in the native menu. Require both at identical
sample counts through all six trials. For the 54 initial comparisons
mean within-stream option standard deviation changed from .449 to
.510 points. Gap spread went from .630 to .651 and mean absolute gap
error from 1.787 to 1.875. On 22 fresh confirmation comparisons from
three hands, option spread went from .830 to .597 and gap spread from
.913 to .697. Absolute gap error rose from 2.591 to 2.857. All 32
auction streams had fresh selected-action ESS, averaging 35.26 versus
34.37. Card decisions had no confirmation. The gap benchmark uses two
independent 32-sweep continuations on a single hidden redraw per view.

**Separate selected stress case.** Shared chose Pass three times and
Piccolo three times. Per-proposal chose Pass three times, Piccolo twice
and Misérie once. That last change from Pass cost 12.15 points under
the two earlier 512-sweep ordered reviews at `775b6f9`. The two
reviewers here are independent streams of that older build. Six
repeats on one previously identified hand give no frequency estimate.
