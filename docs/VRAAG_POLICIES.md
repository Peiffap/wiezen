# Two voluntary Vraag policies for the four-seat fixture

**Design only.** Can a more informative request at the same public rate
help both seats? The [four-cell fixture](VRAAG_DEVIATION_FIXTURE.md)
compares an individual change in asking with a change in how a listener
interprets it. This cannot establish a table agreement or adaptation
over repeated games. Five and three are expectations to investigate.
Neither enters the policies. A standing pair still needs eight combined
tricks. Keep native settlement for all four seats on every exit. Apply
the [paired incentive checks](VRAAG_DEVIATION_PANEL.md) separately to
each seat. A higher join rate alone cannot show a prisoner's dilemma.

## A common measure of potential

Give each policy only x, the actor's hand and public pre-action state,
including dealer, turned card, public ownership, declarations, passes,
other bids and the ordered legal menu. Only the dispatcher sees both
bits and focal assignments. Keep the actual deal out of private draws.

Define t(x) on a continuous 0–13 scale as expected **own tricks** in
a hypothetical standing partnership in the turned suit. For an ask,
weight the three possible other seats equally, including prior passers.
For a reached offer use the public asker. This reference measures hand
potential separately from willingness to join and the value of asking.

For each possible partner take one independent legal completion from
the shared Rust sampler given x, with unit weights. Value the conditional
contract using the native opening leader and physical card rules, with
ordinary private Rust A play at 12 fixed sweeps through all 13 tricks.
Each player sees only their own view. Average the acting seat's simulated
tricks over partners to get T, so t(x) = E[T | x]. Never use realized
tricks. Leave the measured auction untouched, including overcalls,
re-entry and the unjoined choice to play alone or decline.

If the conditional contract or completion is structurally unavailable,
record missing potential and use the ordinary choice and neutral weight
for the whole view. Never substitute zero tricks. A failed search,
invalid draw or exhausted budget stops the stage.

## Sender bit

Sender 0 uses ordinary Rust A. Let q(x) denote its probability of Vraag
at the effort frozen before development. Sender 1 uses the same ordinary
decision D and a challenger E. Conditional on x these are independent,
identically distributed full-menu choices at identical budgets. They are
exchangeable. Exchangeability alone would not ensure the products below.
Draw T, the uniform switch draw u in [0,1) and adjudication streams
independently of one another and of both decisions.

Set `e = 0.75 × (T − c) / 13` for the frozen stratum center c.

| D | E | Sender 1 |
|---|---|---|
| Other | Vraag | Choose E if u < max(e, 0), otherwise D |
| Vraag | Other | Choose E if u < max(−e, 0), otherwise D |
| Vraag | Vraag | Keep D |
| Other | Other | Keep D, even if E names another alternative |

Keep the exact chosen alternative, including a pass or raise. The proposed
0.75 bounds the switch probability so weak asks can survive. For e = 0
keep D exactly. If both agree on asking status, skip the reserved T work
outside independent validation.

Each discordance direction has probability w = q(1−q). With ē = E[e | x],
**q₁ = q + w ē** and each non-ask probability gets the same multiplier
**1−q ē**. Thus conditional alternatives keep their mix. There is no
support extension and q = 0 or 1 stays unchanged.

## Match public rates before comparing payoffs

First check [ordinary disagreement](VRAAG_SUPPORT_WIRE.md) on the same
private views. Without discordance the sender cannot change the signal.

Use consecutive ordinary development auctions. Record every legal chance
before choosing, including hands that never ask. Stratify by opening
position, public bid prefix and ordered legal menu. Keep original deals,
redraws, rotations, histories and streams disjoint across centering,
independent calibration and assessment.

Within each stratum average independent T on discordant pairs in **both**
directions. Among supported views this estimates c = E[w t] / E[w].
At the population center,

- ΔP(ask) = (0.75 / 13) E[w(t−c)] = 0.
- ΔE[t × ask indicator] = (0.75 / 13) E[w(t−c)²].

For example, take equally common views with q = 1/2 on both and t equal
to four and six. Then c = 5. Ask rates move by −3/208 and +3/208.
Half still ask but mean potential among askers rises by 3/104 tricks.
With no variation in t where choices disagree there is no gain.

Freeze support minima, rate equivalence margins and a minimum useful
gradient before development. Use e = 0 for absent, zero-discordance
or sparse strata in both roles. Count them and never pool post hoc.
Freeze centers before independent validation. On fresh opportunities
check rates by public stratum, menu and position and measure the gradient
with a **new independent T**, never the switch estimate. Resample whole
development deals for center uncertainty and paired validation deals
for the effects. Show sensitivity to center uncertainty without retuning.
Report both switch directions, deterministic choices, empty strata and
all non-asks. Stop on inadequate discordance or precision in required
strata, failed rate equivalence or no useful shift.

For a separate hand-independent control, draw from the full empirical
distribution of D over all development opportunities in that public
stratum. Check the same rates with both listeners. Missing strata are
unsupported. Keep imposed requests separate from voluntary signals.

## Listener bit

Listener 0 uses ordinary A. Only at a reached voluntary Meegaan offer
from the assigned asker does listener 1 interpret that ask as coming
from sender 1, irrespective of the actual bit. Keep every other event,
full menu, continuation and tie rule unchanged.

For each ordinary proposal reconstruct the hypothetical asker's x from
that proposal's asker hand and the public prefix **before** the ask.
Discard every other hand, including the listener's, and all later events
in this calculation. For q > 0 the relative likelihood is
**q₁/q = 1 + (1−q)ē**. Draw one independent ordinary decision Z on x.
If Z asks, use F = 1. Otherwise draw an independent T on x and use
F = 1 + e. Multiply the ordinary A history weight by F once after
tempering and before normalization. Revalue the full legal menu.
Skip this correction on forced or own actions and all other decisions.

F lies in [0.25, 1.75] and is strictly positive. Preserve hard exclusions
and zero base weights. At q = 1 use unity. At q = 0 both ask probabilities
are zero and the ratio is unsupported. An A proxy may give mass there.
One draw cannot detect that case. Use independent repeated decisions
for any q estimate, reporting zero observed asks with counts and uncertainty.
The non-ask indicator times e estimates the increment on common positive
support. Applying it to A is approximate. No unbiasedness follows for
normalized forecasts or decisions.

## Test the return path separately

Do weak asks become attractive because partners are expected to be
selective? At a reached offer draw two independent ordinary decisions.
If the first joins and the second does not, switch to the second with
probability `s = 0.75 × (13−T) / 13`, using independent volunteer potential.
Otherwise keep the first. Compare with a constant switch probability
equal to the development mean of s on such disagreements in that public
offer stratum. Retain the first in both controls on unsupported views.
Validate matched join rates by stratum. Keep ordinary A as a reference.

Vary the expected policy of each possible volunteer in the asker's
private continuations with actual responders fixed. Then vary actual
responders with expectations frozen. Use ordinary A for deeper calls.
Track ask value versus the best alternative, ask frequency across the
independent potential scale, losses, displacement, declines and every
assigned seat's settlement. Compare against the rate-matched control
to distinguish selection on strength from simply joining less often.

After a response on common prefixes vary only the asker's interpretation
of that event. With ordinary join chance j on the hypothetical volunteer's
view and mean switch probability s̄, the relative factor is **1−(1−j)s̄**
for a join and **1+j s̄** for each non-join, including a raise. Substitute
one independent ordinary join indicator for j and fresh s for s̄, with
the same support caveat as F. Preserve all earlier evidence even after
displacement. Check partner forecasts and unjoined decisions separately.
Keep this diagnostic outside the four voluntary cells.

## Conditions for a future fixture

- Vary legal hidden completions holding first the sender view fixed,
  then the listener view, then each hypothetical asker view. Require
  identical menus, potential, weights, prices, actions and visits with
  common seeds. Never reveal a later actor's cards to a prior one.
- Preserve 00 across assignments and 10 across listener assignments.
  Check all triggers and the three unchanged policy hashes per unilateral
  comparison. A listener change cannot affect a path before that offer.
- Use the [fixture schedules](VRAAG_DEVIATION_FIXTURE.md#minimal-future-native-driver).
  Keep D on the ordinary stream. Separate E, T by partner and u within
  role work. Key listener tasks by proposal ordinal, historical event
  and task. Never key on counterpart bit. Reserve skipped slots. Give
  validation and adjudication disjoint streams.
- Check e = 0 and F = 1 against ordinary choices, prices and paths with
  identical direct seeds. Predeclare inclusive visit caps by stage and a
  total-work tolerance for each unilateral contrast. Charge every actual
  call including challengers, model draws, private play, controls, rejected
  work and validation. Report sender and listener overhead separately.
  Extra decisions per proposal may be prohibitive. Stop on any cap or
  tolerance failure. Never weaken one arm or pad another to fit.

No new runtime path, data collection, fitting or trial is authorized.
