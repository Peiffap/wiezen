# More independent deals per comparison

**Proposal only.** See the [synthetic file interface](FIXED_DUPLICATE_WIRE.md).
Compare opt-in `ordered_outer_v2` against current
`rust_a` on complete games. First find out what one independent board
costs and whether a cheaper search preserves enough of the higher-work
seat gap to be useful. No keys, budgets, collection or timing are approved
by this design.

## One observation is one original deal

Use the [existing rotations](../rl/rotations.py) with the absolute board
index. For each of its four tuples put ordered in the first two named
seats and A in the remaining two. The candidate mask is the sum of those
two absolute seat bits. Check four distinct masks, complements 0/2 and
1/3 and two appearances per seat per side. Six consecutive boards cover
all seat orders. Never renumber a board in a subset.

Play every rotation from the beginning with the same physical deal,
dealer, turned card and declarations. Use the existing Rust Game,
private policy dispatch, native exchanges, physical card selection and
settlement. Keep the tournament seed mapping across rotations and work
levels. Seed the [native stream](../rust/src/table/tournament.rs) with
`deal_seed ^ 0x9d8f8c7c40e`. Consume a key only for a nonforced action,
including exchange. Record it with the actor view, ordered legal menu,
selected representative and executed action. A path change can shift
later draws.
Do not cache across games, skip matching actions, fix auctions or use
perfect information. Keep redeals and all losses.

For each board sum the ordered seats' points minus the A seats' points
over all four games and divide by eight. This gives points per seat
relative to A. Positive favors ordered. Use the sign of this single gap
for board wins, ties and losses. A redeal contributes four zero deltas
to its rotation. A missing game invalidates the board and the planned
analysis.

## Verifying synthetic records

Use [the offline reader](../experiments/duplicate_wire.py) with the
independently supplied ordered request tuples. Call `validate(requests)`
before any native work. It checks every absolute board ID against the
six-order schedule. A balanced but reordered subset is still invalid.
For readback, `completed(requests, stream, log, cap=cap, returncode=rc)`
takes the text stream, captured test output, visit limit and exit status.
It returns point gaps and visits keyed by board ID and both sweep limits
only after a full pass. No clocks are inferred. Python checks matching
actor fingerprints and menus on identical prefixes and agreement of
the emitted key sequence. Rust owns legality, the random draws and
physical equivalence. Auditing repeated records alone cannot detect
an identical error made by every native run.

For a fresh, isolated directory, create one
[Progress](../experiments/duplicate_progress.py) with the transcript
path, requests and cap. Poll `update()` for a provisional sibling
`index.html`. Finish with `finish(log, rc)`, which reopens the entire
file and returns the same audited result. Interrupted calls and partial
files never produce a verified comparison. Reproduce the synthetic checks
without a game or probe from the repository root.

```sh
uv run pytest -q tests/test_duplicate_wire.py tests/test_vraag_support.py
```

The benchmark owner will retire the duplicate reader, progress page and
dedicated tests with the comparison unless selected for continued use.
The shared [visit charge check](../experiments/visit_cap.py) lasts only
while a capped reader needs it. Pin both native and Python revisions
before retirement. The separate timed-match checks remain unchanged.

## Cost pilot before scale

See the [proposed registration and audit](FIXED_DUPLICATE_PILOT.md)
for the ordering, exclusions, independent stops and blinded decision.

| Proposed stage | Independent deals | Low games | Higher games |
|---|---:|---:|---:|
| Separate development pilot | 24 | 96 | 96 |
| Fresh screen, conditional on feasibility | 1,008 | 4,032 | 1,008 |

The pilot costs 192 complete games. The proposed screen adds 5,040 games
on 1,008 independent deals. It includes a nested higher-work comparison.

Use fixed outer sweep limits, **16 per bid and 4 per card** (L) and
**32 per bid and 8 per card** (H), equal within each comparison. These
allow the ordinary bidding shortlist and fresh confirmation where
applicable. Keep native initial effort and adaptation. An unjoined
decision has no shortlist. Neither card limit exercises the later
16-draw elimination check. Exchange can consume visits without an outer
sweep. Equal sweep limits need not imply equal visits or elapsed time.

Pair both levels on all pilot boards. Balance level order within each
of the six schedule classes. Freeze a disjoint allocation before any
future execution. Provisional development and screen namespaces are
dd80–dd8f and dd90–dd9f respectively. Check all previous direct, derived
and skipped reservations, the native tournament RNG mapping and alias
keys first. Preserve intentional common draws and isolate independent
selection and resampling streams. Exclude pilots from the screen and
both from future validation.

Measure total tree visits, actual sweeps including confirmations,
complete games, decisive boards and end-to-end worker cost at each
level. Include setup, logging, validation, failed work, skipped calls
and idle time separately. Record host, build, worker count and thermal
or competing load. Only a separately approved quiet measurement can
support an hours estimate. Visits alone give no speedup. Report phases,
policies and rotations separately, including exchange and zero-visit
searches. Reconcile turn charges to seat, phase, game and board totals.
Never add nested work twice. Verify four absolute seat deltas sum to zero
on every settlement.

Before a pilot set hard visit and host-time ceilings independently.
Before a screen project each resource from the pilot as 1,008 times
mean L cost plus 252 times mean H cost, including overhead once.
Show the same projection at 25% higher costs and the largest observed
board cost. The stress case is no guarantee. Require a reviewed budget
and a fixed endpoint. Stop on exhaustion, missing or duplicate games,
trace or settlement mismatch, or an overrun. Preserve partial boards,
failed call and excess. No refill, dropped boards or early result.

## Does pairing buy precision?

In each rotation-order class, compare **board gaps** L and H, never
the raw seat scores. Report scatter, correlation, sign changes, the
spread of H minus L, decisive counts and sensitivity to deleting one
pilot board. Four pilot boards per class give unstable estimates.
An all-tie sample cannot establish high correlation or precision.

Let p = 1/4 and cL, cH be measured costs per complete board. Use
within-class variances averaged equally over the six classes. Compare
the following projected variance times cost for estimating the H mean.

| Design | Variance times cost |
|---|---|
| Direct higher-work boards | Var(H) × cH |
| Broad low-work panel with paired correction | [Var(H) + (1/p − 1) Var(H − L)] × (cL + p cH) |

The extra term is the sampling variance from estimating the correction
on only a fraction of boards. Include the covariance by measuring
paired differences. Show projected 95% half-width at a common hour
budget as `1.96 × sqrt(product / hours)` when both costs use
hours per board. For example, if L costs half as much as H, direct H
can afford 756 boards at the screen budget. Pairing wins only if
`Var(H − L) < Var(H) / 9`. Correlation alone cannot establish that.

Require a smaller paired product even in the leave-one-board checks.
Before screen outcomes, lock either the paired design or direct H on
as many full six-board cycles as the same budget supports. Hold if
costs or precision are unresolved.
A low-work result can still describe L alone. Never choose a design
because one policy leads in the pilot.

## Conditional screen

Before seeing actions, sample 42 of the 168 boards in each schedule
class uniformly without replacement for H. All 252 receive both levels
on identical deals and masks. Count each original deal once.
For each class use the mean L gap over all 168 plus the mean paired
H minus L over its 42. Average the six estimates equally. Show raw L,
direct H on the subset, correction and adjusted H separately. Use
10,000 paired whole-board bootstrap draws within class and subset
membership, retaining both levels together and recomputing the full
estimate including its correction each time. Report 95% intervals,
extremes, leave-one-board sensitivity and the frequency and size of
losses of at least one point per seat. Keep ties in all denominators.

Freeze minimum useful gain and maximum tolerable downside before the
screen. Share a live index with completed and partial boards, costs,
coverage, progress and remaining budget. Review rare large losses,
auction shifts, declarations and overcalls without filtering the primary
population by eventual contract. Neither fixed-work tier establishes
performance at equal time. Keep the [reference criteria](EVALUATION.md#choosing-the-reference)
and require independent [clock-matched games](EVALUATION.md#two-search-policies)
before making a timed playing-strength claim.

## Offline arithmetic

The benchmark owner maintains [the precision checks](../experiments/duplicate_precision.py)
and [synthetic examples](../tests/test_duplicate_precision.py) for this comparison.
Use only after independently validating the complete original deal list,
its four rotations at each assigned level and the frozen subset. The functions
take unique board IDs and point gaps. They cannot establish provenance.
`pilot` needs hours per board and a common hours budget. Include overhead
once. An undefined or tied efficiency ratio cannot pass. `screen` needs
the preassigned subset and a fixed independent resampling seed. Deletions
hold the original weights of schedule and subset groups fixed. A collapsed
interval is reported as unavailable. Severe losses describe only observed
boards at their actual tier.

These helpers neither launch games nor select boards. Retire the unused
estimator and its dedicated tests at the feasibility decision. Archive
any remaining study-specific reporting at the final decision with the
input and reader revisions needed to reproduce it.
