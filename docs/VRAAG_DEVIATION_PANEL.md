# Can both seats gain by adopting a Vraag convention they would each abandon?

**Sampling design only.** A productive partnership and an incentive to
keep playing this way are separate questions. This proposal assigns
policies to seats before the cards are dealt. It changes no game rules,
requests no hands and selects no policy.

| Question | Unit and evidence |
|---|---|
| Would someone join if I asked? | One request and the first legal join, whoever joins. Independent human validation requires [blind choices and actual tables](https://github.com/Peiffap/wiezen/pull/217). |
| Does interpreting a stronger signal help more against a selective asker? | The [fixed-policy interaction](https://github.com/Peiffap/wiezen/pull/218) compares two changes in the assigned responder's seat points. |
| Would either seat gain by deviating alone? | Hold the other three policies fixed and compare that seat's own unconditional settlement. Do this against each counterpart and compare mutual adoption with ordinary play. |

A rise in joins, more successful standing pairs, or a positive interaction
cannot establish a prisoner's dilemma. Even if both assigned seats gain,
their gains come at the expense of the other seats at a zero-sum table.
Here the dilemma concerns adopting a policy, not whether an individual
bid or refusal is a defection.

## The smallest complete comparison

Start with fresh, consecutive, independently sampled deals from the agreed
[table game](RULES.md#bidding). Use one immutable physical deal including
dealer and turned card. Number the four positions clockwise from the
opening bidder. Assign each position as the potential asker and each
of its three other seats as the potential responder. This gives twelve
ordered assignments, equivalently three clockwise offsets and four
joint rotations of the roles. Do not rotate the cards again.

Run two independent stream repeats on every assignment. Within one
repeat play four separate games from the start on identical cards.
The first bit selects the potential asker's policy and the second the
potential responder's. Zero means frozen ordinary A. One means the
frozen voluntary stronger sender or the listener interpreting that
sender. Keep every other decision rule and both bystanders fixed.
Neither focal player is told the other bit. The listener intervention
applies only to an actual offer from the assigned asker.

| Profile | Sender | Listener |
|---|---|---|
| `00` | Ordinary | Ordinary |
| `10` | Alternative | Ordinary |
| `01` | Ordinary | Alternative |
| `11` | Alternative | Alternative |

One deal therefore yields **24 matched rows, 96 games and one independent
deal contribution**. Preserve all seat assignments, including declarations,
non-asks, previous passes, a different asker or partner, overcalls,
unreached offers, declines, redeals and losses. Never reassign a focal role
to someone who happened to ask or join.

The proposed Rust fixture (`VRAAG_DEVIATION_FIXTURE.md`) owns every
legal choice, hidden draw, auction, exchange, play and settlement. Give
the independent settlement audit exactly one flat row per assigned pair
and repeat. Its key consists of `deal` (an immutable string), `repeat`
(integer 0 or 1), `asker` and `responder` (distinct **assigned absolute
seats** 0–3). Each remaining field `00`, `10`, `01`, `11` contains four
signed integer seat changes in absolute seat order. Keep
the played roles in the companion trace. Use native zero deltas for a
redeal. A missing result is never a redeal.

## Provenance and controls

Before registration, freeze the policy definitions, model and executable
hashes, Rust source and compiler, harness, population, complete ordered
assignment list, budgets, exclusions and stream map. Verify that every
physical deal and all its copies stay in one split. Audit earlier direct,
derived and skipped reservations. Allocate no new keys at design time.

- Give each deal two independent schedules. Within a repeat share the
  schedule across all twelve assignments and all four cells. Separate
  auction and alone, exchange, play with physical aliases, and model
  work and choice. Use explicit slots by phase, turn, absolute seat and
  task so a differing branch cannot shift unrelated later randomness.
  Preserve skipped slots. Never key streams by assignment, profile,
  future action, hidden strength or final partner. Require identical
  ordinary trajectories and settlements across all twelve copies of
  `00` in a repeat. Charge each actual execution in full.
- In `10` only the sender changes. Hold the assigned asker, physical
  deal and repeat fixed. Require identical four-seat settlements across
  all three responder assignments. The listener bit is off, so naming
  another potential responder cannot change play. Reject any discrepancy
  before averaging, even if it cancels in the mean.
- Store a side record keyed by assignment and profile. Bind the input,
  physical deal, opening order, observation and ordered menu digests,
  policy triggers, legal actions, full public trajectory, actual roles,
  terminal outcome, four native deltas and work to that key. Keep private
  cards out of instructions and reports. Retain immutable request, output
  and executable hashes, failure logs and debit totals outside Git.
- Verify identical views and choices up to the first changed decision.
  With the sender fixed, listener profiles must agree until that listener
  faces the focal offer. If it never arrives their settlements must agree.
  Apply the analogous check when the sender policy never acts. A changed
  choice can alter every later turn. Never force subsequent paths to match.
- Use matching total search budgets including evidence and private replies.
  Record visits, fallback work, skipped actions and costs by phase and
  cell. Check a frozen budget tolerance rather than discarding expensive
  games. Separately account for controls and failed attempts. Stop on a
  missing cell, duplicate key, illegal transition, unmatched prefix,
  inconsistent settlement, overrun or broken pairing. Retain incomplete
  evidence. No replacements or analysis of only a partial panel.

Check two exact accounting identities per deal and repeat. In `00` each
absolute seat appears three times in each role on identical outcomes.
Both role means must be zero. In `10` the three possible responders to
one assigned asker cover the three other seat deltas exactly once.
Their sum is the negative of that asker's delta, which appears three
times in the asker total. Therefore the mean assigned responder payoff
equals minus one third of the mean assigned asker payoff. Verify this
in integer totals before division. These checks use assigned roles
even when the two players never form a partnership.

Run a separate negative control with a voluntary hand-independent sender
matched on public action rates and both listener policies. Check the
intended difference in ask propensity over the independently estimated
strength scale and the marginal ask-rate match within public menus and
positions. Fit only on development hands. Failed matching limits any
claim about signalling. An imposed Vraag, controlled private replays,
alternative opponent populations and changes to what the asker expects
are separate comparisons. None substitutes for a cell of the main panel.

## Account for the opportunities that never materialize

For every profile report raw counts and frequencies per **all assigned
games**, then by opening position and clockwise offset. Show the number
of distinct physical deals behind each count. Count each game at most
once per event, including when a seat acts again.

1. Did the assigned asker have a legal opportunity, then actually ask?
2. Did anyone join that ask? Did the assigned responder receive a legal
   offer, join, pass or overcall? Preserve another seat joining first.
3. Was there a raise before a join, a displaced pair, a standing pair,
   an unjoined acceptance or a decline? For standing pairs show makes
   and failures under the [eight-trick rule](RULES.md#contracts-and-opening-leads).
4. Report redeals, final contracts, seat deltas and the actual partner
   or opponent relationship. Show branch contributions to each focal
   seat's unconditional mean and reconcile them to the complete total.

Also give conditional rates with explicit denominators. Divide any join
by focal asks, a focal join by reached focal offers, standing by joins,
and makes by standing pairs. Separate the focal pair from pairs with
a different volunteer. Report zero events and unavailable denominators
distinctly. An unreached offer is zero exposure and supplies no action.
Profile changes can change who reaches an offer. Conditional differences
do not estimate the value of a unilateral switch.

## Confirm the incentive pattern on new deals

Use the independent paired settlement audit. Take each
role's own alternative minus ordinary payoff against each fixed
counterpart, and each role's mutual adoption minus baseline. With these
six signs fixed in advance, the strict dilemma pattern requires **all
four unilateral changes negative and both mutual changes positive**.
That means an ordinary player gains by staying ordinary regardless of
the counterpart, yet both would prefer joint adoption to joint ordinary
play. If a unilateral switch pays against just one counterpart, report
that dependency. Do not relabel the policies after observing results.

Average the twelve assignments and both repeats within the original
deal first, then weight deals equally. Preserve the six paired differences
as one vector per deal. For the six means use paired whole-deal bootstrap
resamples and two-sided Bonferroni percentile bounds for simultaneous
95% coverage as a nominal target. Use 100,000 resamples with analysis
seed `20261229` independent of game streams and linear quantiles at
0.05/12 and 1−0.05/12. Require every interval to be strictly on its
specified side of zero. Report all means, intervals, leave-one-deal
ranges, adverse tails and descriptive sign counts. A zero or unresolved
contrast cannot confirm the strict pattern. Never treat rotations or
repeats as additional independent deals.

Report the listener interaction separately with its own paired interval.
A result concerns two specific policies with two fixed bystanders.
It establishes neither an equilibrium among every legal strategy nor a
claim about people. Further deviations, feedback, different partner
populations and repeated-game incentives require separate hypotheses.

## Freeze the sample size before confirmation

1. Keep development, feasibility, confirmation and independent replication
   deals disjoint. Lock the target table population and all six contrasts
   before feasibility. Include unexposed deals in the estimated dispersion.
2. Before looking at any feasibility results specify a desired simultaneous
   half-width h in seat points, a minimum independent deal count, minimum
   support for interpreting the mechanism and a maximum compute budget.
   Use only feasibility coverage, work and the six deal-level standard
   deviations for sizing. Keep signs and effect estimates sealed.
3. For planning use the largest of the six standard deviations s and
   round up `(z × s / h)²`, with z the standard normal quantile at
   1−0.05/12. Apply the prespecified minimum. This approximation cannot
   guarantee bootstrap precision, especially with rare activations.
   If a change never activates or dispersion is uninformative, declare
   sizing unresolved. Do not infer zero variance or zero required deals.
4. Budget all 96 games per deal plus the separately listed controls,
   verification and reserve. If adequate support and precision cannot
   fit, stop before confirmation. Otherwise publish one fixed deal count,
   work cap, independent replication plan and stopping rule. Do not
   inspect effects to extend the sample or replace uninformative deals.

Zero is only the threshold for naming the strict sign pattern. Before
any promotion decision agree a separate practical margin, tolerable
downside and matched-work test against fresh partners and opponents.
