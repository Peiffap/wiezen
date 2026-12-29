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
