# Assessing four-world Vraag pricing on fresh hands

**Closed.** The [assessment results](VRAAG_RESULT.md) show that the
intervention missed both targets at comparable work. Keep ordinary A.

**Original proposal.** Can balancing the orientations of private draws reduce
variance in normalized owner probabilities by more than 10% against
**both** ordinary pricing and independent orientation at comparable work?
Keep Rust A and opt-in v2 unchanged. The [coupling design](VRAAG_COUPLING.md)
fixes the intervention. This proposal authorizes no collection or scoring.

## What the pilot established

The [cost pilot](VRAAG_COUPLING_COST.md) completed 96 trajectories with
24 redeals, no exchanges and 78 first voluntary later bids. All 312 banks
reconciled. Exposure counts a view once if any ordinary target slot has
unequal asker high-card points across its two orientations. It does not
depend on an actual flip.

| Generator | Exposed / later views | Exposed hands |
|---|---:|---:|
| Strong | 13 / 28 | 10 |
| Shallow | 10 / 29 | 8 |
| Uniform legal | 0 / 21 | 0 |

Strong exposure by opening position was 4/4, 0/8, 4/8 and 5/8. Strong
independent and balanced pricing cost 1.00015612 and 1.00003607 times
ordinary A. All three pilot gates passed. No owner predictions or labels
were collected. Exposure alone gives no estimate of the variance gain.

Retain Rust `f6054ac`, harness `82f3c51` and the
[pinned pilot controls](VRAAG_COUPLING_COST.md#read-only-checks). The audit used these
SHA-256 digests.

| Pilot record | Digest |
|---|---|
| Freeze | `c546882efbe2820aea3da4f3a30c4505358155f8d0347d560277bfb703e734be` |
| Teacher requests | `83508c93a50a8c876c4279f894b007c43d3f0bf41d71a34721d078c6669c6c80` |
| Bank requests | `659581bcdbe0ee786b2d47c78acfa973538483bde213f9a1fdb81db51b55de09` |
| Ledger | `7ca057686228bd35ee403b55a3805fd99b88910d2754b731b8dda9dcf6b5a4f1` |
| Completion | `42626d39c65c6ee1bebea1f80c50f45ec848445449268cf631be18e726f8da82` |

## Fixed population and controls

Use 96 consecutive independent base deals in 24 clockwise blocks, one
observer per deal and 24 per opening position (aliases 5, 6, 4, 7).
Keep each hand through two independent compatible redraws. Run each
frame through strong Rust A (192 sweeps), shallow A (12) and uniform
legal bidding in that order. Keep the [pilot teacher and selection
rules](VRAAG_COUPLING_COST.md#sampling-and-exposure), including initial
effort four, native exchange, 12-sweep A play and all 576 exits.

Take the observer's first voluntary auction bid with a nonempty prefix
and more than one native group. Exclude the separate unjoined choice
and play. Target only the first earlier non-own bid with standing Vraag
and Meegaan legal in its public pre-action prefix, regardless of response.
Keep every applicable view including ties, no target and zero flips.
An immediate response to an opening Vraag has no preceding response.
Preserve the [actor-local restrictions](VRAAG_COUPLING.md#what-can-change-safely)
and ordinary full-menu four-world histories.

For each view use **one** ordered bank of 128 proposals. Reprice the
entire bank four times, pairing all arms within each repeat. Keep
proposal order fixed, changing pricing and schedule streams independently
between repeats. Never replenish proposals or draw again to raise support.

| Arm | Weighting on those proposals |
|---|---|
| A | Ordinary unbounded Rust A |
| I | A with independent uniform indices into each block permutation, with replacement |
| C | A with successive entries of that permutation, without replacement |
| B | Shared ordered v2, four worlds, width two, scale two, 5% uniform mixture, exponent 0.5 |
| U | Equal proposal weights, no tree work |

## Provisional exclusions and pairing

Reserve dd70–dd7f provisionally. Apply the [pilot inventory formulas](VRAAG_COUPLING_COST.md#proposed-inventory-pending-an-independent-audit)
with each domain increased by `0x10` and hand index 0–95. Leave dd7b–dd7f
unused. Preserve skipped slots. For frame f and generator g keep view
`v = 3f + g` even when absent. In dd79 and dd7a use `8(4v + r) + b`
for repeat r and block b. Expect 69,600 teacher and deal slots, 73,728
proposals, 1,179,648 pricing and event slots and 36,864 schedule keys,
**1,359,840** total before independent enumeration.

Reproduce the 752 request digests including the six #201 inputs,
one #202 replay and five #211 controls. Add both #212 requests and
all later controls or intervening requests. Preserve path multiplicity,
the library, sampler streams, all earlier reservations through dd5f
including the 3,903,456 dd50 slots, and all 226,640 dd60 slots even
when unused. Audit direct, derived, physical alias and companion keys,
allowing only declared sharing. Freeze counts and digests before launch.

Retain the [pilot checks](VRAAG_COUPLING_COST.md#checks-required-before-release).
Match the observer, prefix, ordered menus, actor fingerprints, skips
and proposal digests across repeats. Check compact A indices, absolute
v2 event keys, ordinals and actual schedules. Require fresh direct A
streams per ordinal across repeats. Within a repeat the three A arms
must share original tickets, fallback draws, child seeds and subsequent
direct RNG state. Verify every 16-word permutation and each orientation
mask against the original high and non-tie masks. At equal effective
flips require identical price, weight before normalization, work and
path records, including equal nonzero I and C masks. Different flips
may change nested work. Identical whole banks require identical
forecasts. U must be identical across all repeats.

## Cost and stopping rule

| Pilot work | Visits | Six times the observed mix |
|---|---:|---:|
| Teachers | 2,967,579,448 | 17,805,476,688 |
| A, I, C and B | 1,205,661,024 | 7,233,966,144 |
| Total | 4,173,240,472 | 25,039,442,832 |

If all 576 trajectories yield a view at the pooled pilot price per view,
the estimate is 26,708,819,634 visits including teachers. Even a 25%
increase in both components at that coverage projects about 33.39 billion.
Neither scenario bounds long auctions, nested replies or failed work.

Use **one 36,000,000,000-visit balance**. Charge every teacher step,
including exchange and play, then each A, I, C and B history once per
actual execution, including unchanged rows. Invitations and acceptances
are subsets. Include discarded work, fallbacks, duplicate controls and
failed attempts. Only separate synthetic preflight is accounted outside
the study. Debit at each completed call before continuing. Follow the
[pilot failure rules](VRAAG_COUPLING_COST.md#charging-work) for any
overrun, exhausted balance with pending work or missing charge. Preserve
partial totals, unknown work and overshoot. No refill, retry, replacement,
completion seal or label release after failure.

At maximum coverage expect 2,304 banks, 294,912 proposal evaluations per
priced arm, 18,432 block shuffles and 294,912 independent index selections.
Report actual and skipped counts, private draws, rejection attempts,
fallbacks and nested work. Record schedule generation and storage costs
separately from visits. Identify unmeasured allocation and CPU overhead.
No inference about speed follows from the ledger.

On **all strong views**, pool visits over proposals and repeats.
Require positive A visits and `95 A ≤ 100 X ≤ 105 A` separately for
X = I and C. Teachers and B count only in the overall ledger. Show
ratios by generator, position and exposure, unavailable at zero A.

## Independent release gates

1. Freeze reviewed sources, compiler, binary, inventory, request order,
   synthetic checks and budget. The pilot probe emits no forecasts.
   The [test-only Rust driver](#native-forecast-records) reuses each price in the same
   pass with `ordered_probe::summarize` and `mechanism::forecasts`.
   Preserve mass, squared mass, zero counts, effective sample size (ESS),
   aggregate owner vectors and strength distributions. Never export sampled
   holdings. Check capped, plain and one-short controls before approval.
2. After separate collection clearance, seal all forecast files, traces,
   request identities and charges. Require independent readback, complete
   coverage of scheduled work, valid finite normalized distributions and
   the strong work gate before requesting labels. Stop on any discrepancy.
3. Only after explicit release, use Rust `ordered_labels` once per view
   with the exact fixture and prefix, without search. Seal and independently
   verify replay order, actor, fingerprint, declaration, groups, menus,
   known cards, feasible masks and native strength facts against the
   forecast identities. Reject impossible mass or truth outside support.
4. Require a separate scoring release against both verified seals and
   the pinned reader. Keep labels out of forecasting and selection.

## Two required variance comparisons

Use all strong later views, including unchanged ones. On each remaining
unknown card with multiple feasible owners let pᵣ be the normalized
four-seat vector for repeat r. For each arm use
**V = (sum of ‖pᵣ − pₛ‖² over r < s) / 12**, the mean of six half-squared distances.
Retain all six terms. Check against the sum of squared distances to the
four-repeat mean divided by three. U must give zero. This measures
pricing and schedule variation conditional on the fixed proposals.
Neither the pairs nor the ordinals are independent observations.

Average cards within view, applicable redraws within hand, then hands
equally. Keep zero variation. Report empty card sets or hands without
applicable views as unavailable with counts. For each X in A and I
require a positive pooled V(X) and **both the mean and upper 95% interval
endpoint of paired V(C) − 0.90 V(X) below zero**. Both comparisons and
the work gate must pass. Empty primary support or a zero control cannot
pass. Never form per-view ratios.

Use 10,000 paired whole-hand bootstrap samples within opening position,
sampling contributing hands in sorted ID order with replacement at each
position's observed size. Use NumPy PCG64 seed 20261229 and linear
2.5th and 97.5th percentiles. Preserve linked arms and redraws. Report
position means and leave-one-hand ranges. Show an equal-position
sensitivity only when all four positions contribute.

For each control also report the share of total V on views with a public
target, using the original weights and zeroing other contributions in
the numerator. This bounds the possible proportional reduction because
all untargeted forecasts are identical across A, I and C. Distinguish
public eligibility, exposure across repeats and actual flips.

## Accuracy and failure cases

Report C minus A, I, B and U, and I minus A. Positive loss differences
mean harm. Score each repeat separately before averaging. Keep the same
view and hand weighting and paired intervals. These are descriptive
checks. A steadier forecast can be less accurate.

- Use raw four-seat Brier loss summed over seats and true-owner log
  loss `−ln((1−ε)p_true + ε/k)` for k feasible owners. Use ε = 0.001
  and show 0.0001 and 0.01. Count raw true zeros. Apply no floor to
  variance, Brier, ESS or calibration. For feasible owner probabilities
  report mean forecast and observed frequency by tenths, including
  one in the last bin. Retain empty bins.
- For each other seat score original turned-suit length (0–13) and
  high-card points (0–37) separately. Sum squared CDF errors against
  the observed step at every threshold below the maximum. Average seats
  within view. Report mean prediction minus truth, ESS/128, maximum
  weight share, support and repeat spread.
- Show strong, shallow and uniform separately, including hands with
  zero, one or two later views. Also show common hand/redraw support
  across generators even when prefixes differ. Empty uniform exposure
  provides no evidence about the effect on exposed uniform bids.
  Keep no-target identities, single events, passes, joins, overcalls,
  reopened and displaced bids, Troel and Troela visible where applicable.
  Preserve every signed view difference, both hand extremes and raw
  zero cases. Review adverse tails even if the primary margins pass.

Passing warrants review only. Any downstream decision study would need
fresh hands, matched total search work including pruning and confirmation,
and preserved shallow first-play and strong after-void losses. Engine
owns the test probe and bench owns registration and reporting. Retire
temporary paths together at decision and retain the evidence pins.

## Native forecast records

The ignored Rust test `table::ordered_probe::vraag::assessment` shares
the [pilot request, trace and debit format](VRAAG_COUPLING.md#cost-only-rust-interface).
Keep `table::ordered_probe::vraag::cost` for cost-only controls. The
assessment accepts 2–128 proposals so it never reports a singleton
draw as an aggregate. Study requests require 128. It adds these records
to the pilot output.

- After each ordinal's four arm rows, emit
  `weight case q logA logI logC logB`. These are unnormalized natural
  log weights from the four charged calls, in round-trip decimal. U
  has implicit log weight zero. Equal flips within the A family require
  identical logs, prices, traces and work.
- Before `end`, emit `support observer count unique`. Count distinct
  absolute four-hand proposals. Require the same number of distinct
  deal digests. Follow with the ordinary bank summaries in A, I, C, B,
  U order. All seats are absolute.
- `mass arm shift sum squares max_share ESS finite zeros` uses the
  largest log as shift. The sum and sum of squares use shifted weights.
  The last two counts refer to finite and zero shifted weights.
- `owner arm card p0 p1 p2 p3` covers each remaining unknown card in
  native index order. Keep all four coordinates. Only the separately
  verified replay mask can rule out an owner. A feasible owner with
  zero sampled mass stays in the calibration denominator and its truth
  still contributes to loss and raw zero counts. Report the number of
  feasible seat-card predictions in every bin, including empty strata.
- `forecast arm seat T 0:p … 13:p` and
  `forecast arm seat H 0:p … 37:p` give original turned length and
  high-card distributions in seat order, skipping the observer.
  No label input or output belongs to this driver.

For a separately cleared synthetic preflight, use the [pilot control
sequence](VRAAG_COUPLING.md#cost-only-rust-interface) and unchanged
teacher. Select the assessment test for all four bank files and use
proposal counts 2, 16, 2 in their existing row order. Preserve the
pricing and schedule offsets, plain, exact-cap and one-short records,
seven non-ignored Vraag checks and separate fallback test. Retain the
[37-file layout](VRAAG_COUPLING_COST.md#read-only-checks) under a fresh
manifest. The archived cost manifest remains pinned to the original
binary and requests.
