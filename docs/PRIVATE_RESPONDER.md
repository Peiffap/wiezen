# Does hearing Vraag improve the next simulated reply?

**Design only.** The [overcall comparison](CONTINUATION_PILOT.md)
left this question open. Rust A simulates a reply on legal private
deals without using earlier bids to weight them. Test one change to
that responder. Keep Rust A, ordered_outer_v2 and all clocks unchanged.

## Fresh hands and labels

Follow the [earlier replay convention](https://github.com/Peiffap/wiezen/blob/2180a73/docs/CONTINUATION_PILOT.md).
Rust A plays ordinary synthetic auctions through exchange at 192 sweeps
with private effort four, eight in confirmation. Retain all exits and
every voluntary Meegaan offer on the first opening Vraag hands, including
nonjoins, overcalls and redeals. Report shortfalls.

Require exact replay of each original response by actor, observation,
ordered legal menu, choice, draws and visits. Add three independent
teacher choices per view. Retain agreements. Keep labels, later actions
and hidden holdings out of forecasts. Seal forecasts before scoring.

## Paired Rust comparison

Replay only the responder hand and strict public prefix. Preserve own
actions but omit their likelihood. Keep seat coordinates fixed and use
`Bidder::rank` with its ordinary full menu, personal points, Pass tie
rule and unchanged deeper reply policy.

**Coupled depth and width sensitivity.** Raising `Bidder::sample` from
four to eight worlds also widens the nested invitation search from two
to three. Across efforts require each bank's first four root deals,
draw tickets and per-seat starting seeds to match in order. The extra
nested samples can change subsequent choices and play paths.

| Arm | Weight applied to original world i |
|---|---|
| Baseline | Original unweighted reply |
| Unit | Constant through the conditioning path |
| Conditioned | Likelihood on original world i |
| Independent | Likelihood on world i of a second independent legal bank |

The ordinary outer-only model gives unit weights inside replies.
For the last two rows enable its four-world, width-two settings on
this bidder alone at both efforts. Pair conditioned and independent
weights using the same actor scoring seed and original ordered event
indices, including positions skipped for self-actions. Reuse `Bidder::condition`
and its normalization once per bank. The second bank fixes the same
responder hand and constraints. Transfer only its weights, in order.
Always price and forecast on the original worlds. Start fresh trees
and prices per arm.

Within each effort require identical menu order and exact digests across
arms for the original deals, continuation RNG and nested play paths.
Audit scorer streams separately from the reply paths.
Require bitwise equality of unit and baseline prices, choices and
strength forecasts. Check empty and self-only
histories, constant weights, and replacement of every hidden hand outside
the observation. Keep effect-zero cases. Save native prices, join margin
against the best alternative, ties, weights, ESS, costs and aggregate
asker distributions from `mechanism::facts` and `forecasts`. Do not
export private cards.

## Cost-only pilot

Reserve high 16 seed bits dce0–dcef for costing and dcf0–dcff for
assessment, pending a complete exclusion check. Low bits are deal index
i for deals and 256i + t for calls, both zero-based. Count every turn,
including forced turns, with t below 256.

| Hex offset | Stream |
|---|---|
| 0 | Deal |
| 1 | Original actor and identical replay |
| 2–4 | Independent teacher repeats |
| 5–7 | Original responder banks |
| 8–a | Independent responder banks |
| b–d | Ordered scoring seeds before native derivation |
| e–f | Unused |

Pair (5, 8, b), (6, 9, c) and (7, a, d) across arms and both efforts.
The pilot uses only (5, 8, b). Preserve native event
indices, seat seeds and the ordered seed XOR `0x2fee8749d38d86b4`.
Before each freeze check root and companion keys against all earlier
inventories, local fixtures, fits, holdouts and intervening work.
Exclude the entire pilot from assessment. Fail on unintended collisions.
Pin source, executable, harness, ordered inputs and exclusions.

Cost 16 consecutive deals, first eight initial Vraag hands, all offers,
original replay, three repeats and one paired forecast at both efforts.
One ceiling of **4 billion visits** covers all processes. Charge every
call, including parity, controls, redraws and nested work, once. Record
bank draws and likelihood calls separately even when visits are zero.
Check after each decision or forecast arm and carry the balance forward.
Emit `charged <total> <remaining>` only on complete success. Stop on
exhaustion, error, cancellation or mismatch. Disclose final-call overshoot.
No refill, partial scoring or replacement. Review only support, parity
and costs.

Freeze assessment size and cap from the ledger alone. Target 144 fresh
deals, first 64 opening hands, three paired forecast streams and three
independent labels per offer. Project generation per deal plus replay,
repeats and three times the paired forecast cost per offer. Show cost
tails and offer-count sensitivity. Review each freeze and schedule
separately.

## Decision rule

**Primary contrast** is the change in join disagreement at four worlds,
conditioned minus baseline. For each arm score 1 if its choice differs
from the original teacher on whether to join, 0 otherwise. Negative
favors conditioning.
Average losses across streams per offer, then offers per opener,
then equally across openers. Use 10,000 paired whole-hand bootstrap draws
for descriptive 95% intervals and show leave-one-hand ranges.

Report all nine pairings with independent labels separately from the
original, teacher pairwise disagreement, false joins, misses, full-action
disagreement and adverse cases. Compare join margins for joiners and
nonjoiners within matched prefixes and menus.
Compare the asker's original turned-suit length and high-card points by
[ranked probability loss](EVIDENCE_MECHANISM.md). Repeat both contrasts
against independent weights. Separate all four seats, response order, effort,
weight concentration and work. A deterministic choice is not a calibrated
probability.

Require improvement beyond independent weighting and check repeat
labels and full-menu harm. If only strength improves, examine valuation
and private depth. If strength fails, examine the evidence model first.
Before any policy change, match all-in visits on disjoint cost streams,
report achieved ratios and 5% and 10% subsets, and rotate all seats in
paired continuations with common deals and play streams. Keep unchanged
outcomes and redeals. Apply the [seat-point harm checks](ORDERED_MECHANISM.md)
by deal. This diagnostic cannot establish a playing gain.
