# How much later-bid error varies with the pricing seed?

**Post hoc design only.** Use sealed [auction length](AUCTION_LENGTH.md)
records. The question arose after inspection. Bench owns any later
readout. This note authorizes no computation or new study. Keep Rust A
and opt-in ordered v2 unchanged.

## Why ask

Under 192-sweep bidding, at the observer's first voluntary later bid,
A's owner log loss exceeded the unit control U by 0.000933 on the
rounded means. Yet A reduced high-card ranked loss by 0.056157.
The corresponding excess owner losses under shallow and uniform legal
bids were 0.002029 and 0.003261. These descriptive differences concern
the full panel. The seed diagnostic has fewer hands and uses Brier loss.

Rust A's `auction::evidence_weight` replays earlier choices by other
bidders from their own hands and public prefixes using four private
worlds. It discounts regret from the best priced alternative, dividing
by two, clipping at four and averaging over the history in log space.
Noisy best alternatives can discount plausible deals. Even stable
prices may put weight on the wrong hands if the private approximation
misrepresents decisions or the opponent behaves differently. Uniform
legal bidding supplies a control with no voluntary hand signal, though
menus and eligibility can differ. The [volunteer study](VOLUNTEER_POOLS.md)
found sensitivity to pricing effort on join forecasts. It did not
identify the source of A's owner error on later bids.

## Frozen subset

- Use the original **24 preassigned hands**, six per opening position,
  both redraws and only the `later` stage. Keep the 192-sweep, 12-sweep
  and uniform legal generators separate. Preserve every eligible view,
  including zero and single scored events, sparse support and true-owner
  zeros. Report hands with zero, one and two qualifying redraws and
  views with no scoreable cards. Show empty groups as unavailable.
- Use only bank zero with pricing repeat indices **0, 2, 3, 4**. Index 1
  changes proposals and is outside this calculation. Require four
  complete records or stop. On each seed take A and U once from the
  v2 side of the sealed exponent pair. Check duplicate A and U records
  agree. Take v2 from that same side. Do not treat the second exponent
  call as a repeat.
- Require the [recorded pins](AUCTION_LENGTH.md#archived-reproduction)
  and all associated hashes before opening the data. Align by observer,
  redraw, generator, view, actor, prefix, fingerprint, ordered proposal
  digests and legal menus. Check identical proposals and U across all
  four seeds, distinct scheduled pricing keys across repeats, and
  identical scored-card support in forecasts and replay. Preserve own
  skips. Reconcile against the archived per-bank scores. A missing or
  inconsistent record invalidates the diagnostic.
- On the same remaining cards with multiple feasible owners, use the
  **raw** four-seat probability vectors and the one-hot replay owner
  at the decision, after any exchange. Use the archived multiclass
  Brier convention, summing over seats without the log-loss floor.
  Use only recorded predictions. No reweighting or new search.

## Readback boundary

The archived report has scalar Brier losses only. Use a clean
[8840d95 reader](https://github.com/Peiffap/wiezen/blob/8840d95/experiments/mechanism/length_seal.py)
and its `opened` check with the original approved forecast and label
seals. Check the report seal and six file hashes too. Stream
`banks-{0,2,3,4}/bank.out` with `ordered_measure.blocks` in complete
request order. Repeat the archived `shared`, `pair` and `check_repeat`
checks before filtering to the subset. Read A, B (v2) and U vectors
from the exponent 0.5 record. Reconcile all scalar Brier scores for these
views and the resulting D to the sealed `banks.jsonl`. No new native
call, live reader or label export is needed.

## Signed decomposition

For one eligible card, let y be its owner vector, u the unit prediction
and pᵢ the prediction on pricing seed i for one arm. Compute separately
for A and v2. Write eᵢ = pᵢ − y and Lᵤ = ‖u − y‖².

| Quantity | Per-card calculation |
|---|---|
| Excess loss D | Mean of ‖eᵢ‖² over four seeds minus Lᵤ |
| Pricing variation V | Mean of ½‖pᵢ − pⱼ‖² over the six unordered seed pairs |
| Signed residual R | D − V |
| Independent algebra check | Mean of eᵢ · eⱼ over the six pairs minus Lᵤ |

Expanding the square counts each seed in three pairs. This gives
the last two expressions the same value without any independence
assumption. Require agreement within 1e−12 absolute error per card
and after aggregation. Verify finite inputs and zero variation for U
and for neutral empty histories. With one event the two exponent
arms agree, but pricing noise can remain.

As a synthetic check take a card with two feasible seats and a uniform
U forecast. Let two seeds put all mass on its owner and two on the
other seat. Then Lᵤ = ½, D = ½, V = ⅔ and R = −⅙. Identical predictions
across seeds must instead give V = 0 and R = D.

Interpret V as the conditional variance contribution only if the
four repricings are independent, identically distributed draws given
the same view, proposal bank and labels. Distinct seeds alone do not
prove independence. Proposal reuse and shared event streams within
each repeat are intentional. The six pairs are dependent. Treat them
as one per-card statistic. Retain all six pair contributions for audit.

Use the whole four-seat vector for the main diagnostic. For a descriptive
breakdown split the sums by clockwise seat offset from the observer.
Report offsets 1–3. Include zero terms for infeasible seats, using the
same card denominator so the components add to the full result.
At a later bid the auction
is unresolved. Do not assign roles from later bids or actual settlement.
If Rust supplies a public role, average its applicable seats within
view for a separate role mean and record its denominator.

Average cards within view, eligible redraws within hand and hands
equally. For each generator show D, V and R for both arms, paired
A minus v2 and the U baseline loss. Show pooled and position-specific
support, means, signs and leave-one-hand ranges. Use 10,000 paired
whole-hand resamples within opening position using the archived
analysis seed 20261229. Preserve linked arms and redraws. Report
the 2.5th and 97.5th percentiles. Show the equal-position
sensitivity only if all four positions have support.
Report common coverage by hand and redraw across generators. Prefixes
can differ even where all three reach a later bid. Keep m = 0, m = 1
and m ≥ 2 as descriptive checks. Take m from the audited included-event
count. Report raw counts and empty cells.
Do not truncate negative estimates, select positive losses or divide
by a near-zero excess.

## Interpretation and exit

A positive D with a small or negative R is consistent with repricing
variation obscuring useful average information. A persistently positive
R would leave error unexplained by repricing alone. R still includes
finite proposal support, selection and possible auction mismatch.
It cannot isolate bidder bias or quantify the benefit of changing
effort. A difference on uniform bids alone cannot explain behavior
on a different mix of informed auctions. Report uncertainty, preserve
adverse cases and stop at this diagnostic. No tuning, playing-strength
claim or decision trial follows from this panel.

## Reproduction after approval

Run from the clean analysis checkout. The command starts an isolated
interpreter, checks both source revisions and imports the retired parsers
only from the explicit archived checkout. The synthetic test uses the
archived two-world fixture. It needs no study directory or Rust build.

```bash
ARCHIVE="$(mktemp -d)/reader"
git worktree add --detach "$ARCHIVE" 8840d9591b1fa5a0d9cb0417e13debb07ed30e33a8f1178f42e26a131c144c53
WIEZEN_NOISE_ARCHIVE="$ARCHIVE" uv run --no-sync python -B -m pytest -q tests/test_bid_price_noise.py
```

Only after separate readout clearance, point `BASE` at the preserved
assessment directory containing `study/`, `truth/` and `report/`.
Use a fresh output directory outside both checkouts and the assessment.

```bash
OUT="$(mktemp -d)/diagnostic"
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  uv run --no-sync python -B -m experiments.bid_price_noise "$ARCHIVE" "${BASE:?set the assessment path}" "$OUT"
```

- `seal.json` binds source, inputs, outputs, the 24 assigned hand IDs,
  pricing repetitions, arm order and column order.
- `views.jsonl` retains empty views. For each scored view the six
  `pairs` store variation and cross-product excess by arm and then
  `card_ids` order. Offsets and public role means use the seal columns.
- `groups.jsonl` includes every position and the pooled group
  (`position` null), with separate all, common and event-count scopes.
  `eligible` and `scored` count assigned hands with zero, one and two
  redraws respectively. Intervals and leave-one ranges are lower and
  upper vectors. Missing estimates are null. Role seat counts precede
  averaging within views.
- `report.md` summarizes paired differences and lists adverse views.
  The original assessment and its decision are unchanged.
