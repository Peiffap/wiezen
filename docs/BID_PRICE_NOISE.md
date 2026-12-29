# How much later-bid error varies with the pricing seed?

**Retain Rust A. Keep ordered v2 opt-in.** In this post hoc check of the
[auction length study](AUCTION_LENGTH.md), Rust A's owner forecasts varied
less across pricing seeds than v2's. Under stronger bidding the comparison
of overall prediction error remained inconclusive. The single-use reader
and its tests are archived. No change to pricing effort, decision trial
or playing-strength claim follows.

The separate [four-world coupling design](VRAAG_COUPLING.md) proposes
a fresh exposure and cost check before any assessment.

## Results

The diagnostic covered 104 later-bid views and 3,981 uncertain card
observations from 24 preassigned hands. Each view used the same 128
proposed deals on four pricing streams. U weights those deals equally.
Positive excess Brier loss means worse owner forecasts than U. Brackets
give paired 95% intervals from 10,000 resamples of whole hands within
opening positions.

| Auction generator | Eligible hands | Views | U loss | A excess | v2 excess |
|---|---:|---:|---:|---:|---:|
| Rust A, 192 sweeps | 19 | 38 | 0.664042 | +0.000970 [−0.000881, +0.002772] | +0.001437 [−0.000780, +0.003525] |
| Rust A, 12 sweeps | 21 | 41 | 0.665779 | +0.002373 [−0.000964, +0.006798] | +0.009572 [+0.003789, +0.017270] |
| Uniform legal | 17 | 25 | 0.670998 | +0.002223 [+0.001024, +0.003603] | +0.008494 [+0.004268, +0.013026] |

| A minus v2 | Excess loss D | Pricing variation V | Residual R |
|---|---:|---:|---:|
| 192 sweeps | −0.000468 [−0.001546, +0.000590] | −0.001324 [−0.002497, −0.000462] | +0.000857 [−0.000571, +0.002343] |
| 12 sweeps | −0.007198 [−0.011092, −0.003941] | −0.005331 [−0.007349, −0.003502] | −0.001867 [−0.004949, +0.000821] |
| Uniform legal | −0.006271 [−0.010302, −0.002408] | −0.007132 [−0.014745, −0.001273] | +0.000861 [−0.004033, +0.006645] |

Under shallow and uniform bidding, A had lower loss than v2. Both
weighted methods lost to U on uniform legal bids. All nine pooled
residual intervals included zero, covering A, v2 and their difference
for each generator. The controls differ in eligible hands and observed
actions. These results leave the source of the remaining error open.
No view had an empty card set. No declarer or partner role was public
at these later bids. The output preserves empty groups.

Two adverse shallow-bidding views illustrate the distinction.

- After Misérie, `65-0-shallow-1` had the largest excess loss for both
  A (+0.072194) and v2 (+0.120145). Pricing variation was substantial
  at 0.057305 and 0.085805 respectively.
- After Vraag followed by Piccolo, `50-1-shallow-2` had smaller excess
  losses (+0.030291 and +0.094288), yet larger residuals after removing
  the estimated variation (+0.024444 and +0.066856).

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

## Archived reproduction

The [analysis command](https://github.com/Peiffap/wiezen/blob/083a118/experiments/bid_price_noise.py)
and its [synthetic tests](https://github.com/Peiffap/wiezen/blob/083a118/tests/test_bid_price_noise.py)
live at `083a118`. Use a separate, clean `8840d95` checkout for the
retired parsers. Keep the [original inputs and seals](AUCTION_LENGTH.md#archived-reproduction)
unchanged. Set `BASE` to the absolute path of the original assessment
containing `study/`, `truth/` and `report/`. Only the last command
needs those data. It verifies all three input seals before and after
reading the saved records. No Rust build, new labels or searches are needed.

```bash
WORK="$(mktemp -d)"
git worktree add --detach "$WORK/reader" 8840d9591b1fa5a0d9cb0417e13debb07ed30e33a8f1178f42e26a131c144c53
git worktree add --detach "$WORK/analysis" 083a118fdbf56f3cdc3364e5338032eb98aa3a8d523dc04446419235c70edd8f
cd "$WORK/analysis"
export UV_PROJECT_ENVIRONMENT="$WORK/env"
uv sync --locked --no-install-project
WIEZEN_NOISE_ARCHIVE="$WORK/reader" uv run --no-sync python -B -m pytest -q tests/test_bid_price_noise.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 \
  uv run --no-sync python -B -m experiments.bid_price_noise "$WORK/reader" "${BASE:?set the assessment path}" "$WORK/diagnostic"
```

| Original output | SHA-256 |
|---|---|
| Report | `a0390d9afa953afd38492c48554a715bcbacbdd6d6ae57e8b21b75f2c29abc60` |
| Views | `d5ab4474c3973c72da60834275bcdbfa641813f417de4076faecef23b09a7f22` |
| Groups | `4d88f0205ad4788ab407b9bdaaaeb79f52fd2a823d4ab068ab4700f2ab027ec8` |
| Diagnostic seal | `b9677c82523f6991b9a03f838d93abfd52338c50ec021ee27d0ad5078c7ce901` |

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
