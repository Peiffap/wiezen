# A four-seat Rust fixture for voluntary Vraag decisions

**Plan only.** Could both focal players do better under a shared convention
while either could gain by departing from it alone? The [signalling
proposal](https://github.com/Peiffap/wiezen/pull/218) motivates the
comparison. A higher join rate alone says little about either player's
incentive. Someone else can join, a pair can be displaced and a
partnership can lose.

## One assignment, four complete games

Assign distinct positions to the potential sender (asker) and listener
(responder) before dealing. Keep the synthetic `Game::deal` immutable.
Index the asker by clockwise position 0–3 from dealer's left and the
listener by clockwise offset 1–3 from that seat. Record both absolute
seats. Keep all 12 ordered assignments, each on the same two independent
repeats. Each repeat and assignment has four fresh copies of the game.
That gives 24 paired rows and 96 terminal cells per original deal.

| Cell | Assigned sender | Assigned listener |
|---|---|---|
| 00 | Ordinary A | Ordinary A |
| 10 | Stronger voluntary signal | Ordinary A |
| 01 | Ordinary A | Interprets stronger signal |
| 11 | Stronger voluntary signal | Interprets stronger signal |

The two bits select private policies before play. Only the dispatcher
sees both bits. Give each actor its own fixed policy, hand and public state.
The dispatcher checks the focal seats. Never send the other bit, other hands,
eventual roles or future bids to a policy or its simulated replies.
A policy's model of the other seat stays frozen even when wrong.

- Sender 1 changes only the propensity to ask when Vraag is legal.
  Require the stronger signal to be more predictive of the asker's
  own potential at matched public ask rates. Preserve the conditional
  choice among non-asks. Pass and all other legal alternatives stay
  available.
- Listener 1 changes only the likelihood assigned to the focal voluntary
  ask when Meegaan is offered to that listener. Revalue the whole legal
  menu on the listener's own information. Preserve prior passes. Joining
  remains optional. A different player's ask leaves this policy unchanged.
- Both other seats, all other decisions and play stay ordinary A. Before
  implementation require the two policy definitions, their independent
  provenance, effective effort, randomization and information boundaries
  to be frozen and checked. Neither bit sets a trick quota or commands an
  action. Five and three are expectations to investigate.

Leaving the convention as sender (11 to 01) can allow a weaker request
that a trusting volunteer still accepts. Leaving as listener (11 to 10)
can avoid a risky partnership but also miss a profitable one. Check the
same changes against a baseline counterpart (10 to 00 and 01 to 00).
These are implementable one-seat alternatives, never an oracle picking
the best cell after the deal. Check the actual direction of changes in
asking and joining. Ordinary A need not be selfish or a best response.
A prisoner's dilemma requires each seat to prefer departing against
**either** counterpart, yet both to prefer 11 to 00. An incentive to
match the counterpart instead points toward coordination. Check each
seat separately. A gain in their sum can hide a loss for one of them.

## Minimal future native driver

Extend the test-only teacher loop in `table::ordered_fixtures` with a
fixed assignment and terminal recorder. Reuse `Game::actor`, `Game::legal`,
`baseline::select`, `Policy::execute` and `Game::step`. Keep private
sampling and valuation in the existing Rust auction path. Never overwrite
a selected action, inject a bid into a history or force a pair to stand.
The native runs need no new production selector.

Use four disjoint, preassigned random stream purposes per deal and repeat.
Reserve all slots in advance, including skipped actions. Use the same
schedule across assignments and cells. Never derive a key from profile,
reached branch, realized partner or order of execution.

| Purpose | Public slot and task |
|---|---|
| Auction | Absolute seat and auction turn including the alone choice |
| Exchange | Acting seat and request opportunity |
| Card play | Acting seat and number of cards played, including compulsory cards. Reserve the existing physical alias key too |
| Convention | Acting seat, bid turn and distinct task slots for model draws and any randomized choice |

Keep fixed settings and public counters aligned at matching slots even
after divergence. Allow different internal work on different paths.
Bind stream roots, derived keys, budgets, policy hashes and work limits
before any future synthetic check. Use a single inclusive visit ledger
for all cells, controls, nested work and failed calls. Charge even identical
00 games on every execution. Keep actual work by task and seat. Record
skips with the work actually spent.
A cap breach or invalid cell makes the paired record incomplete.

The smallest interface check uses one complete synthetic deal with all
24 rows. Separately cover legal skips, a pass before a later request,
an unjoined decline, a displaced pair, another volunteer and a standing
focal pair in deterministic regression fixtures. Scripted replay can
verify recording and settlement only. Never count it as policy evidence.

## Terminal record and checks

Emit one flat row per assignment and repeat. Use a string `deal` ID,
integer `repeat` (0 or 1) and assigned absolute integer seats `asker`
and `responder` (0–3). Each field `00`, `10`, `01`, `11` contains four
signed integer seat deltas in absolute order. Use `Game::scores` only at
`Done`, checking exact integer conversion and zero sum. Retain every
non-ask, unavailable offer, overcall, lone game and decline. A true
redeal has four zeros. Missing results never stand in for redeals.

Keep a trace per cell tied to that key. Record the initial deal digest,
dealer and turned card, actor, observation and prefix digests, public auction
events, ordered legal IDs, groups, policy trigger or skip, chosen action
and physical execution, seed slots, prices where available and inclusive
visits. Separate audit fields from public observations. Report these
outcomes directly from Rust, preserving unavailable branches.

- Distinguish legal chance to ask, actual asker, each reached response,
  any join, focal join, actual partner, displacement before or after
  joining, alone offer and accept or decline. Keep re-entry after a raise.
- Record final contract, declarers, partner, actual trick counts and
  [native settlement](RULES.md#scoring). For standing joined Vraag keep
  both partners' tricks and equal score shares separately. Making requires
  eight combined. Report each focal seat's share of partnerships with
  the assigned counterpart versus another player. Retain defenders'
  results and all four seat deltas even when no pair stands.
- Check 00 against ordinary A. Replay in reverse cell order. Match public
  histories, actor views and schedules up to divergence. Require identical
  00 play across assignments within a repeat and unchanged hashes for
  the three unaffected seat policies across each one-bit change. On common
  prefixes require identical actions and work on unchanged calls even
  after a changed policy made the same choice. The first different
  action must come from the changed seat at a legal opportunity. When it
  never gets one, require identical complete games and payoffs.
- Test the sender when Vraag is legal and the listener when Meegaan
  is offered on the assigned asker's Vraag. In each case vary only
  the hidden hands between two legal completions. Hold the actor's
  observation, public prefix, ordered legal menu, assigned policy and
  random streams fixed. For the listener, change the actual asker's
  hand strength on the frozen scale. Require identical triggers,
  weights, option prices, ranked choices, selected action and work at
  that decision. Later outcomes may differ. As a positive control,
  legally change the actor's own hand and require a different observation
  digest even if the chosen action stays the same.
- At fixed deal, repeat and assigned asker, require identical 10 games
  and absolute settlements for all three responder assignments. Only
  the sender has changed, and it cannot see which ordinary seat is
  designated as listener. The three assigned responders therefore earn
  the other three seats' deltas once each. By zero sum their mean is
  **−⅓ of the assigned asker's delta**. This identity survives averaging
  over askers and repeats within a deal. In 00 each absolute seat fills
  each role equally often, so both role means are zero. Check the
  individual vectors before the means, including deals without an ask.
- Keep hand-independent and imposed-action controls outside the four
  voluntary cells. Retain failure keys and partial charges. Release
  only complete paired records to the independent payoff audit.

Bench owns [panel selection, coverage and uncertainty](https://github.com/Peiffap/wiezen/pull/219).
The coordinator owns payoff contrasts on completed rows. Engine owns the
future test-only fixture and its removal at decision. No registration, implementation,
participant data, synthetic run or policy change is authorized here.
