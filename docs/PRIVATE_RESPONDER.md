# Do earlier bids help a simulated volunteer?

**Keep Rust A's ordinary private replies.** Reweighting a responder's
sampled hands by the earlier bids increased disagreement with the teacher,
especially false joins. It also worsened both estimates of the asker's
strength and cost about eleven times as many tree visits at the usual
effort. The ordered outer model remains opt-in.

## What changed in the test

A Rust A teacher played 144 fresh synthetic auctions at 192 sweeps.
There were 86 play exits, 58 finished deals and two exchange steps.
We kept all 174 opportunities to join the first 64 opening Vraag hands.
Each recorded choice matched its independent replay of the same search
stream, including the legal menu, work and observation. Three fresh
searches per offer measured teacher disagreement. The replay served
only as a check.

Each simulated responder had its own hand and the public auction so far.
On each of three streams we compared four estimates on the same legal
deals, with identical nested draws and play paths at each effort.

- **Baseline** priced every legal action on equally weighted hands.
- **Unit** passed constant weights through the same conditioning step.
  Its choices, prices and strength forecasts matched baseline exactly.
- **Conditioned** used ordered auction likelihoods from four worlds
  and nested width two to weight this responder's hands.
- **Independent** applied weights from a separate legal sample to the
  original hands. This controls for concentrating weight on fewer draws
  without matching the evidence to the hands being valued.

Only this immediate private reply changed. We estimated turned-suit
length and high-card points for the original asker. Their actual counts
were released separately after all forecasts and choices were sealed.

## Results

The primary result is the change in disagreement over Meegaan at four
worlds. Positive loss changes favor the control. We averaged losses within
offer, then within opening hand and finally across hands with equal weight.
Brackets show descriptive 95% intervals from 10,000 paired resamples of
whole opening hands. Repeats use all nine forecast and teacher pairings.

| Conditioned minus baseline | 4 worlds, width 2 | 8 worlds, width 3 |
|---|---:|---:|
| Original join disagreement, percentage points | +4.60 [1.39, 7.73] | +2.95 [1.22, 5.03] |
| Repeat join disagreement, percentage points | +4.77 [1.79, 7.73] | +2.95 [1.22, 5.03] |
| Full action disagreement, percentage points | +7.99 [4.43, 11.55] | +1.56 [−1.65, 4.69] |
| Turned-suit ranked probability loss | +0.077 [0.047, 0.109] | +0.066 [0.039, 0.096] |
| High-card ranked probability loss | +0.198 [0.071, 0.356] | +0.107 [0.015, 0.208] |

At four worlds, original join disagreement rose from 10.16% to 14.76%.
False joins rose from 4.95% to 10.07% of offers while misses fell from
5.21% to 4.69%. Of 64 opening hands, 26 got worse, five improved and
33 were unchanged. Dropping one opener at a time gave increases of 4.14
to 5.20 percentage points. Only ten of 174 original choices were joins.
The hand-weighted join rate was 8.33%.

Even against independent weights, conditioned join disagreement increased
by 3.30 [0.17, 6.42] percentage points at four worlds and 2.43 [0.35, 4.69]
at eight. The strength-loss differences against independent weights were
less conclusive, with both intervals spanning zero at each effort. Weight
concentration alone could explain part of the forecast error.

Two examples selected after scoring illustrate why a higher average
willingness to join can still miss a genuine partner. Deal and turn
indices start at zero. The teacher joined on all four searches in both.

- On deal 88, turn 3, baseline joined on two of three streams. The
  conditioned responder passed on all three.
- On deal 76, turn 1, baseline always passed. Conditioning produced one
  join, one Abondance and one pass.

The mean effective sample size fell from 4 to 3.11 and from 8 to 6.05.
Mean reply visits rose from 3,597 to 39,545 and from 10,439 to 82,368.
The second comparison increases both sample count and nested width.
The teacher itself changed join decisions across seeds. This study
measured agreement with that finite search and forecasts on synthetic
hands. It establishes neither settlement gains nor elapsed speed.
Further bidding work should first check the evidence model on disjoint
hands before propagating it through additional private decisions.

## Archived reproduction

The temporary intervention, capture hooks, cap, runners, reader and their
fixtures were retired together. Keep the sealed files immutable. Use
separate clean checkouts and fresh output directories for any reproduction.
The historical reader verifies a specific freeze and executable. A new
build or changed inputs require a new manifest and separate verification.

1. Follow the [registered protocol](https://github.com/Peiffap/wiezen/blob/85e48a3/docs/PRIVATE_RESPONDER.md)
   and the [Rust preflight at 0ba091a](https://github.com/Peiffap/wiezen/blob/0ba091a/docs/PRIVATE_RESPONDER.md#rust-probe-and-records).
   Compare the three capped and uncapped workflows and check that all
   three short caps fail without a success charge.
2. Use [93e0520](https://github.com/Peiffap/wiezen/blob/93e0520/docs/RESPONDER_COSTS.md)
   for the cost-only pilot on dce0–dcef. It spent 2,837,196,856 of four
   billion visits on 16 deals, eight retained hands and 21 offers.
   No pilot outcomes entered the assessment decision.
3. At [04aa010](https://github.com/Peiffap/wiezen/blob/04aa010/docs/RESPONDER_COSTS.md#registered-assessment-on-fresh-hands)
   freeze dcf0–dcff, collect and audit eight stages. The exclusion
   inventory covered 364 input files, 31,679 large keys and 883 sampler
   streams. All 4,176 response records reconciled. The eight stages
   used 23,516,200,012 of 36 billion visits, including 145,127,088
   for the response comparisons.
4. Verify completion before using [c6198db](https://github.com/Peiffap/wiezen/blob/c6198db/docs/RESPONDER_COSTS.md#separate-assessment-reader)
   for the zero-visit truth export. Independently verify its five files
   before scoring. Preserve the report and every offer, including streams
   with offsetting changes.

| Record | SHA-256 |
|---|---|
| Rust executable | `11ea2f5d455ec5696a975a9e08088acb043956c957cafb60ae9ca02c594a60c0` |
| Pilot freeze | `9afd01f44b0472d173bfa7229fd2ec60b3f25264fcacbd85cea4850d9903d949` |
| Pilot ledger | `aeafe59357c260adac34b5e129ff695f96afc91a7596833ce556a1070c3ef1bf` |
| Assessment freeze | `f91ad907f25a473819bcb1355f56f4de0c7da059bdea57fd96d44b8b18059035` |
| Assessment ledger | `51299039b943965607f97932688fb5702b76cce40f9de16f9234b71b2ca235cd` |
| Completion | `e207c802ce9d2a03c63ee4c942f566a0fc6977b2c714c640d4f0936eac0586b2` |
| Truth seal | `747374ea87f2eb03b16b75b7af935231eb881a505ee83c95ba00fcb790ed40dd` |
| Report manifest | `33502055e8880b578067f6636f84fd8c2d262a0240c5261d2d96414c908b429a` |
