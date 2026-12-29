# Do long auctions put too much weight on too few hands?

**Design only.** Rust A remains the reference and `ordered_outer_v2`
remains opt-in. This proposal authorizes no runs, tuning or new policy.

The [matched study](ORDERED_FINDINGS.md) found better strength forecasts
but roughly half the effective sample size on first play after deeper
bidding. Some losses persisted at [equal sweeps](ORDERED_DRAW_COST.md).
[More worlds](VOLUNTEER_POOLS.md) improved join forecasts at about four
times the pricing work. First test whether changing how existing evidence
accumulates retains useful signal at the same pricing cost.

## One change in Rust

Use `History::log_weight` through the [existing bank](ORDERED_PROBE.md).
Let m count the events Rust marks `include`. Preserve the exact order,
including passes, joins, displaced bids and any unjoined decision. Own
actions remain in the public prefix and supply no likelihood factor.

| Arm | Weight calculation |
|---|---|
| A | Rust A bank control, with reference bidding evidence and unit weights during play |
| U | Unit weights throughout |
| v2 | Sum event log probabilities and divide by the square root of max(1, m) |
| Exponent 1 | Divide the same sum by max(1, m) |

Vary only field 11 from 0.5 to 1. Keep four worlds, width two, scale
two, 0.05 uniform mixture, bidder-relative pricing and no inner weighting.
Use matched fixture tokens for the native strength distributions.
Individual bid probabilities cannot improve under this intervention.
For m greater than one it reduces concentration without changing the order
of weighted hands. More effective samples alone cannot show better inference.

## Preserve the populations

Follow the [matched observer protocol](EVIDENCE_MECHANISM.md) on fresh
hands. In each block of four distinct base deals assign one observer
per deal in opening order, first through fourth. Freeze at least four
blocks before any eligibility checks. Report each position and the
combined panel. The third position supplies the original population
once. On identical legal redraws of the other hands, use Rust A at 192
and 12 bidding sweeps and the uniform legal auction control. Keep the
reference exchange and 12-sweep card policies.

Keep the first voluntary later bid, first voluntary play and first
voluntary play after a public void. Count equivalent cards by native
group. Tag overlapping stages and repeated observations by observer.
Keep every exit, nonjoin, low-support bank and adverse case. Count
compulsory actions, redeals, missing stages and empty score sets.
Report generators separately and on common eligible redraws. Scripted
fixtures and all previously inspected panels are development only.

Pair both exponents on each of two independent 128-proposal banks per
view. Within each relative position, take every fourth assigned
observer starting at index zero. For these observers use four pricing
seeds on the first bank to separate scorer noise from proposal
variation. Exclude the three extra repetitions from the main
average. Keep true hands out of every forecast. Seal all predictions
and charges before separately releasing labels.

## Stop on failed controls

- Require identical fingerprints, ordered proposal digests and bytewise
  identical event rows across exponents. Compare actor and absolute
  event indices, inclusion reasons, bidder views, menus, raw prices,
  probabilities, individual log factors, private world counts and visits.
  Count `include` rows per proposal for m. Each uses at least four
  worlds including nested draws. Require zero work for `own` and `fixed`.
  Reconcile event totals to B and account for A separately on every
  proposal. A and U records must match across calls.
- With m = 0 require exact unit weights, including fixed and own-only
  controls. With m = 1 require exact equality between exponents even
  when weights vary. Constant likelihood must preserve U predictions.
  Check repeated responders, reopening, overcall, exchanges and refusals.
- Stop on missing rows, nonfinite weights, impossible owners, altered
  controls or cost discrepancies. Require effective sample size (ESS)
  to stay level or rise and largest weight to stay level or fall within
  rounding tolerance. Preserve true-owner sampling zeros.

## Forecast decision

The **sole primary contrast** is exponent 1 minus v2 mean owner log
loss on the first voluntary play under the 192-sweep teacher, including
all history lengths. Lower favors exponent 1. All other comparisons
are descriptive. Show differences from A and v2 for every stage.

Use Rust feasible masks to omit played, known and mechanically forced
cards. Mix 0.001 uniform mass over feasible seats only for reporting.
Repeat at 0.0001 and 0.01. Report raw zeros, multiclass Brier loss and
owner reliability in ten equal probability bins with observed frequency,
mean prediction and count for feasible seat-card outcomes.

Report all cases, m ≥ 2 and rows for m = 0, 1, 2–3, 4–6 and 7 or more.
For each generator, stage and row show independent hands, views, and
ranked probability loss for original turned-suit length and high-card
points over the other three seats. Give signed mean errors by role.
Show median, fifth percentile and minimum ESS/128, fractions below 0.5
and 0.1, largest weight, distinct proposals, visits and visits per
effective sample. Leave sparse rows visible.

Average cards or seats within bank, then repeats, views within redraw
and redraws within observer hand. Give each eligible hand one equal vote.
Report assigned and eligible counts by relative position and show a
sensitivity averaging the four position means equally. Mark that estimate
unavailable if any position is empty. In 10,000 paired resamples, draw
whole hands within each position, preserving stratum sizes and linked
observations. Give central 95% intervals, leave-one-hand ranges and
worst losses.

Distinguish a useful forecast from a retreat to A. Show mean total
variation of owner probabilities from A and U on the same cards.
Before proposing a decision trial, require lower owner loss than both
v2 and A on strong first play and lower ranked loss than A on both
strength measures. Treat intervals spanning zero on those gains as
inconclusive. Quantify how much of v2's strength gain survives. Examine
apparent gains on uniform auctions and adverse shifts after voids or
in later bidding before attributing benefit to informed bids.

## Work and release gates

Registration requires three test-only additions before any pilot.

1. Tokens 5 and 4 select the opener and third bidder respectively.
   Resolve second and fourth in Rust via relative tokens or a public
   dealer lookup without search. Verify all four on synthetic fixtures.
2. The bank reports private world counts directly. Stream identity can
   currently only be inferred from fixed inputs. Check actual event keys
   against the pinned Rust derivation, preserving absolute indices across
   skipped slots. Compare native ticket and call traces on synthetic
   controls. Use the one-proposal `fixed` bypass only for synthetic
   identities. Expect no strength forecast rows there. Never supply
   study holdings as fixed controls.
3. Enforce one inclusive visit cap across processes. Debit every teacher
   step including exchange and card play, and each complete A/B proposal
   in both exponent calls. Include repeated A pricing, all extra scorer
   repeats, controls and failed or discarded work. Reconcile per-call
   charges, disclose any boundary overshoot and stop incomplete on
   failure or overrun. No success marker, retries or refills on failure.

Provisionally reserve dd40–dd4f for a cost-only pilot and dd50–dd5f
for assessment. Check direct and companion keys, redraws, proposal
offsets, physical aliases and event keys against earlier inventories
through dd3f, including skipped and failed requests. Record intentional
pairings. Bench and engine must review the source, executable, inputs,
sizes, charges and visit ceiling. No pilot scores or labels. Use cost
and coverage alone to freeze the separate assessment size, cap and seeds.

Any later decision comparison requires separate review. Use native
Rust A selections. The diagnostic A bank need not reproduce rotated
bidding search streams. Separate fixed sweeps from matched total visits.
Equal pricing work per proposal permits different pruning and confirmation
costs. Set horizons from disjoint cost-only inputs. Show realized visit
ratios and subsets within 5% and 10% alongside the full sample.

After sealing choices, use independent common continuations. Compare
personal settlement to A and v2. Count reversions to A separately from
gains and losses on decisions still differing from A. Keep ties, all
shallow first-play and strong after-void losses, and the independently
defined sensitivity cases. Apply the [scenario downside rule](ORDERED_MECHANISM.md#decision-rule)
per stage. Keep the [timing and reference gates](EVALUATION.md#choosing-the-reference)
separate. No forecast result establishes strength or permits promotion.
