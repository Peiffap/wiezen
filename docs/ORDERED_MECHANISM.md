# Does ordered bidding evidence help when public bids carry information?

> **Archived experiment.** Run the historical Python commands below in a separate
> worktree at [dd74364](https://github.com/Peiffap/wiezen/tree/dd74364300041bbde4e4c45fc378e99e5093fc2b93cb64401e5088032adfb521).
> Keep the original engine and data revisions specified for each run.

Freeze this design before testing. Use only synthetic development deals.
The primary comparison is Rust A versus `ordered_outer_v2` at four
likelihood worlds, width two, outer only. Keep the 5% mixture, scale two,
event-count square-root tempering and bidder-relative order fixed. Freeze
the exact Rust tree, harness, executable digests and launch parameters.
Keep the historical absolute-seat candidate, sixteen-world experiment,
private response pilot and alternative generators in separate reports.

This document governs eligibility, analysis and the reference decision.
Use the [matched Rust probe](EVIDENCE_MECHANISM.md) for the frozen draw
counts, stream conventions, synthetic examples and field definitions.
Its T and H forecasts reconstruct original bidding hands. During play,
report them separately from any remaining-trump metric. The turned suit
can differ from the final trump suit.

## Questions in order

1. **Signal.** Does a stronger independent bidder reveal more about the
   hidden hand than a weaker bidder or a legal hand-independent choice?
   Does v2 recover that information beyond A and a legal-proposal baseline?
2. **Opportunity.** Would the right decision change across hidden hands
   consistent with what the observer knows? Better forecasts can leave a
   clear choice unchanged. Report the prevalence of such insensitive
   decisions alongside sensitive decisions.
3. **Value.** On the same hands, do choices made without knowing the
   truth earn more personal settlement points under independent common
   continuations after paying for inference? Is downside bounded?

## Guard against selection and leakage

Use the native generator on API 16. Group by original observer hand, never
by individual card, trajectory, random seed or repeated measurement.
Freeze the observer seat and holding, dealer, turned card and public
constraints before generating several compatible hidden holdings.
Generate observations separately from evaluating them. A bidder gets
only its own private information and the public evidence at its turn.
An earlier choice of the observer advances the game without becoming
likelihood evidence. Save ordered prefixes, legal menus, observations,
public declarations and stream identities. For identical observations,
changing hidden labels must leave forecasts, both selected actions and
all non-time search fields unchanged on identical streams.

Use dc00–dc1f exclusively. Begin with a disjoint mechanism and cost
preflight. Size the assessment from work, available slots, completion and
legal exposure only. First target 16 new observer hands × 8 hidden draws.
Freeze exact counts and budgets before unblinding scored results. Preserve
all draws and disclose missing opportunities, forced actions, redeals
and any cancellations. Keep rare, deliberately enriched holdings and
scripted histories out of the ordinary sample. Never filter on inference
gain, actual settlement, posterior, disagreement or a model's confidence.

On each compatible hidden hand compare an independent, higher-effort
private A bidder with a shallow A bidder and a public-only legal control.
The stronger teacher is a proxy for more considered play. It can still
make mistakes. It does not represent a known human distribution. Keep
the continuation and card policy fixed between generators. Distinguish
spontaneous joins from forced joins. Preserve all earlier passes, bids
that lost the auction, exchanges and revealed voids. Where feasible,
compare two legal histories with identical standing contract, hand,
actor and physical constraints. Include reopened Vraag, displaced
Misérie and play after a void. If legal menus or constraints differ,
label the comparison as unmatched. Include first bids without evidence
and hand-independent choices as negative controls. Report adverse
examples and all support failures, including apparent benefits under
uninformative bids.

## Forecast and action measurements

For each retained observer view use common legal proposal banks and the
same forecast streams within paired comparisons. Save predictions before
looking at truth. Use mean log probability of the true remaining owner
and multiclass Brier score over uncertain cards only, with the frozen
[development scoring convention](ORDERED_DEVELOPMENT.md). Report
raw zero support and smoothing sensitivity. Report errors in remaining
trumps and strength separately by observed actor, especially asker and
volunteer. Use a proper score on native count distributions where
available, squared error on forecast means otherwise. Treat partner
availability and early revelation separately. Report effective sample
size and likelihood work. Measure whether the paired gain is larger
under the strong generator than under the weak and null generators.
Always give the paired contrast on common eligible cases separately
from marginal changes in composition.

For actions, control total tree visits including historical prices.
Use separate pilot streams to allocate sweeps, then freeze before actual
search. Report the realized ratio, sensitivity within 5% and 10% and
any systematic imbalance. Never tune effort from the resulting actions.
Common independent full-menu evaluations can screen for sensitivity.
Keep their streams separate from final payoff measurements. When
evaluating sensitivity across a set of hidden holdings, the actor's
actual action must have no access to those holdings, their reference
ranking or their outcomes. Never select positions for changing the
candidate's preferred action. Keep ordinary distribution statistics
even when all decisions agree.

After choices are locked, compare them on the same hidden deal and
independent common random streams, using only private information for
subsequent play. Charge the proposed policy's full search cost. Include
agreements as exactly zero and all legal losses. Measure paired seat
point change, frequency and size of losses, worst affected decisions,
and the change after omitting each observer cluster in turn. Separate
contract success, positive settlement and expected points. Never use
realized hands to advise an actor or to rank choices in the live app.

## Decision rule

Average repeats within a view, hidden draws within observer, then
weight observer hands equally. Give actual coverage and 10,000 paired
whole-observer percentile resamples. Report central 95% intervals plus
the one-sided 95% lower bound. Keep generator, stage and enriched strata
separate. Sparse or constant samples can yield degenerate intervals.
Do not infer safety from a handful of unchanged decisions.

Before fresh observations, set the practical downside margin to **0.10
personal settlement points**. This tolerates at most one point of expected
loss in ten opportunities. For each primary ordinary scenario estimate
use the lower fifth percentile of v2 minus A and require it to exceed
−0.10 per evaluated decision. Report a wide interval as inconclusive.
A fragile result dominated by one hand, failed negative controls or
consistent adverse effects in a critical stratum need investigation
before recommending a switch. A convincing mechanism and bounded
downside can support a change without an Elo superiority claim.
A scenario bound does not establish a bound per complete game. Reserve
that separate claim for board-clustered settlement differences per seat
per game including redeals at the same margin. No clock or speed claim
from fixed visits. No held-out assessment data or parameter tuning.

## Existing-data check

Reuse all 60 natural and 24 deeper-teacher decision views already
reviewed. Use one pinned bidder-relative binary for both choices.
Anchor v2 at its archived 96 sweeps with two d9a1 streams. Estimate A
cost on the d9a0 pilot stream and allocate A the nearest integer to
96 × pilot v2 visits / pilot A visits, with a minimum of two. Use the
original A and absolute-seat B reviewers at two independent 512-sweep
streams per action. Report point gain and losses separately. The second
reviewer measures robustness to reviewer choice. It is not v2. These
already inspected cases are diagnostic only. They cannot establish
the causal mechanism or satisfy the fresh assessment.

### Reproduce the existing-data comparison

Use an existing [depth study](ORDERED_DEVELOPMENT.md) with its original
probe and all corresponding review folders. Set `ROOT` to a new directory,
`DEPTH` and `REVIEWS` to the source directories. Keep outputs outside Git.
Use a coordinated single-worker slot. Both choices use the same Rust build.

```sh
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
nice -n 15 uv run --no-sync python -m experiments.ordered_study.assessment "$ROOT" "$DEPTH" "$REVIEWS"
uv run --no-sync python -m experiments.ordered_study.downside "$ROOT"
```

The first check used the #72 executable with the mixture pilot hook
disabled, digest `ff86f17de150`. Both 512-sweep reviewers used the
earlier `4c5d2fe` probe. This is a fixed-work comparison against a
pinned reference, separate from the API 16 mechanism study.

| Prior panel | Views / deals | Visits v2 / A | A reviewer gain [95%] | Earlier B reviewer gain [95%] |
|---|---:|---:|---:|---:|
| Natural | 60 / 20 | 1.007 | −0.378 [−1.087, +0.003] | −0.314 [−0.896, −0.001] |
| Deeper teacher | 24 / 8 | 1.006 | −0.035 [−0.060, −0.009] | −0.032 [−0.062, −0.008] |

One natural deal dominates. At `d981000000000013`, after Vraag and
Piccolo, v2 chose Misérie once and Pass once. A passed on both streams.
Both reviewers preferred Pass on both evaluation streams. Misérie cost
13.33 points under A and 11.00 under earlier B. Dropping that entire
deal gives means of −0.048 and −0.041. Keep the case in the estimate.
One-sided lower bounds on the full natural panel are −1.035 and −0.856.
The deeper panel gives −0.055 and −0.057 but has only eight deals.
V2 spent 13% and 26% more visits in late play respectively. Within
5% work imbalance, 57 natural and 22 deeper views remain with A gains
of −0.378 and −0.027. These samples do not settle the switch.

### Additional signal check

Before testing the new hands, also freeze a conditional value diagnostic.
For a repeated observer hand, match auction phase, legal menu, hard
constraints and the same available physical context. Estimate relative
action values on other hidden draws, first ignoring the exact prefix,
then retaining draws with the same ordered bids. Score the prediction
of differences against the final legal action on independent continuation
streams of the omitted draw. Average squared errors across alternatives.
Use only contexts with support in both groups and variation in prefixes.
Report eligibility. No candidate choice, hindsight winner or selection on
a large measured gain enters this check. Interpret absence of matches as
missing information about signal.

See the [completed assessment and limits](ORDERED_FINDINGS.md).
