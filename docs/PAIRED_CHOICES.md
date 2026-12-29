# Review fewer positions without dropping agreements

**Design only.** Compare two locked players on the same actor decisions.
The target is the mean change in **reviewed seat points for the chosen
move**, candidate minus reference, under one common continuation. A
shared mistake still gives a zero difference. Future choices can differ
even after identical moves. Confirm playing strength with a fresh
[duplicate match](EVALUATION.md#new-candidate-comparisons).

## Resolve each planned position exactly once

Freeze the library, split, ordered case IDs, players, build requirements,
decision budgets, review settings, target weights and audit sample before
examining choices. Separate bidding, the unjoined decision and card play.
Keep forced moves and exchanges diagnostic. Use pre-choice auction
information for bid strata. For play, distinguish contracts already known
to the actor. Report constructed stress cases separately from ordinary
cases unless an independent target mix was frozen in advance.

Use one [position_data.load](../experiments/position_data.py) snapshot.
Require the library manifest, complete lines and validated job settings.
Check seed, prefix, observation, actor, legal order, rules and split,
plus both players' paired streams, clocks or fixed work and workers.
Keep the [report's comparison restrictions](../experiments/position_report.py).
Count missing player rows against the planned list before intersecting IDs.

| Two locked player choices | Contribution |
|---|---|
| Either absent | Missing decision. No gap yet. |
| Same legal action ID on this view | Exactly zero, even without a review. |
| Different IDs, both valued on one compatible review | Subtract the two action estimates on its common hidden draws. |
| Different IDs, review absent or either value unavailable | Unresolved. Queue missing work or report the gap in coverage. |

Apply the equality shortcut only to player versus player. Today
`compare` skips cases without a review. A future paired path should
record the zero before the review lookup and leave comparisons against
the reviewer's own choice unchanged. Report counts for all four rows.
A provisional resolved-only mean must show its denominator. With
missing or unresolved cases withhold the planned estimate.

Compare recorded action IDs. A review's coverage mask says which
actions were valued. It cannot prove equivalence. Distinct card IDs
remain disagreements even if the reviewer's validated representative
map assigns equal values. Report that subgroup separately. Never infer
equivalence from ties or fill a missing action from a player estimate.
Reject malformed rows or incompatible provenance.

## Buy only missing evidence

1. Reuse an existing full review when its case identity, reviewer binary,
   rules, budget, stream and complete validated action table match the
   frozen comparison. Keep it independent of the two choice streams.
   A panel used to tune either player stays development evidence.
2. On remaining disagreements use the existing Rust all-action review.
   Price both choices on identical private draws with a common policy
   and no root pruning. Keep original IDs and seed mapping. A future
   sparse job needs an explicit ID manifest and fresh output alongside
   the cache. The existing split and limit select a prefix and cannot
   express an arbitrary subset. Never append synthetic zeros to a log.
3. Before choices, sample original deals uniformly within each frozen
   stratum without replacement. Provisionally take 10%, rounding up
   with at least one per nonempty stratum. Include agreements. Obtain
   full reviews on this sample and a separate independent all-action
   repeat. Fix the two choices and first review's favorite before
   evaluating them on the repeat. Report shared misses, reversals and
   changes in paired gaps, weighted by inverse inclusion probability.
   Keep the repeat out of the primary estimate. This checks sensitivity
   to reviewer noise. Shared model bias can persist. The existing
   every-tenth and close-call confirmations are a different selection.

For complete player coverage let D denote disagreements, H the audit
sample, C compatible cached reviews and R the cost of each full
primary review. After both player runs, pay R only on
**(D ∪ H) outside C**, plus independent repeats on H.
Charge overlap once. Include generation, validation, failed work and
scheduling when budgeting. A full cache leaves zero primary review
searches to save. With a partial cache, reuse alone saves more than
skipping reviews alone when the review cost covered by C exceeds that
on agreements outside H. Use both. Across candidates sharing one fixed
reviewer, budget the union of missing IDs. Do not apply a fresh-panel
speedup to a reviewed library.

## Precision and checks

Keep every zero and every extreme loss. Report the mean gap, frequency
and size of losses of at least one point, largest gains and losses with
case IDs, and leave-one-deal sensitivity. Use paired 95% intervals
resampling original deals within strata, preserving linked positions,
rotations and repeats. The current library uses one decision per seed.
Never count repeat reviews as new deals. Retain the frozen target mix
and flag empty or single-deal strata where precision is unavailable.
Keep the same resampled deals across both players. Review uncertainty
for two arbitrary choices cannot be recovered by subtracting their
standard errors relative to a third favorite.

On synthetic complete tables require the same gaps, denominators and
tails as full review after hiding only unaudited agreements. Test missing
players, partial writes, missing action values, aliases, corrupt cache
metadata and audit overlap. On development data compare paired variance
times total cost per independent deal before fixing a sample size and
one final look. More positions do not eliminate continuation bias.
