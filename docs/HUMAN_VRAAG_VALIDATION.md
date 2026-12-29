# Would someone join my Vraag?

**Design for review only.** An asker needs two pieces of advice before
bidding. How likely is anyone to join, and how many points is asking
worth compared with the alternatives? A likely join can still lead to
a losing partnership or to a different contract.

This proposal starts no collection. It uses no personal histories,
convention labels or existing hands. The [four-world assessment](VRAAG_ASSESSMENT.md)
measures variation in bot forecasts on fixed proposals. It provides no
human decisions or evidence that a human partnership would succeed.

## Three forecasts with different denominators

| Forecast | What is visible when it is sealed | Which observations count |
|---|---|---|
| Any join if I ask | Asker's hand and public prefix **before** choosing Vraag, with Vraag as the proposed action | One outcome per initiated Vraag. Any legal Meegaan counts, even if a later bid displaces the pair. Three passes or a raise before a join count as no join. |
| This responder joins | Responding seat's own hand and prefix immediately before a legal Meegaan | One choice per reached offer. Record the full legal action, including pass and each raise. Seats never offered a turn have no response label. |
| Pair makes if joined and standing | The stated observer's own hand and public history at a fixed moment | Only the same pair reaching joined play with settlement known. Making means at least eight combined tricks. Keep every failure. |

Use the asker's pre-bid forecast as the primary any-join forecast.
Average over possible partners without identifying the eventual joiner.
A responder's rate is conditional on reaching that seat. Do not combine
three marginal response rates as if the offers were independent.

For the third forecast, report separately the chance that the pair
**stands given a join** and the chance that it **makes given it stands**.
Also report the joint chance of standing and making per join and per
request. Separate estimates made before asking, just before joining
and immediately after the join. Keep observer roles separate.
A displaced partnership has no played-pair trick result.

For example, if the next player joins and a later seat bids Piccolo,
the request got a join, the first responder joined, the pair did not
stand and there is no pair-make observation. The asker's points come
from the actual final contract. Follow the [table rules](RULES.md#bidding).

## Obtain choices without giving away the answer

A later study would require explicit agreement on participants, use,
storage, stopping and deletion before presenting any hands. Use fresh,
independently dealt fixtures. Keep existing games, saved reviews and
development deals out. Freeze a feasibility set, then separate development
and untouched validation sets by original deal, including every rotation,
duplicate, prompt and hidden redraw. Keep validation sessions later in
time. A claim about new tables requires independently held-out tables.

1. Preassign consecutive deals and balance the four opening positions.
   Include weak hands, passes, raises, compulsory declarations and
   no-offer exits. Record eligibility before looking at an action or
   forecast. Public prefixes must be reachable through the native game.
   A pass before a new Vraag does not remove a legal response.
2. Show only that seat's hand, turned card, public declarations and
   chronological actions. Offer the exact Rust menu with no suggested
   choice, default, odds, strength threshold, future result or hints from
   another seat. Seal all competing forecasts independently before the
   action. Never show another perspective on a recognizable deal to
   the same participant.
3. Ask for the actual legal action first. Allow an explicit skip, separate
   from Pass. If requested, ask for a personal probability or confidence
   **after** locking the choice, before any subsequent response. Allow
   “unsure” and omission. Delay review until the validation block closes.
   Neither confidence nor a preference for a style supplies a game outcome.
4. Retain the entire opportunity funnel by position and table type.
   Count assigned, shown, eligible, answered, skipped, asked, offered,
   joined, displaced, standing and settled cases. Record unavailable
   forecasts separately. Keep native action IDs and a blind observation
   key for reconciliation. No names, free text or personal game exports
   are needed in the analysis.

## What strength does a player think Vraag signals?

Use a small, separate set of fresh blind prompts. Keep them out of the
primary validation and never show those hands again in a choice task.
Lock the full-menu action first. Before revealing any reply, advice or
outcome, offer the following two optional questions in neutral language.
Give no example values, suggested split, prefilled answers or strategic
description. Ask for expected individual trick counts, not a division of
the contract target.

| Eligible view, even after choosing Pass or a raise | Hypothetical question |
|---|---|
| A player facing Vraag with Meegaan legal | Suppose you join this asker and the pair plays. How many tricks would you expect to take yourself? How many would you expect the asker to take? |
| A player with Vraag legal | Suppose you ask, someone joins and the pair plays. How many tricks would you expect to take yourself? Across the possible people who might join you, how many would you expect your eventual partner to take? |

Askers average over the volunteers they consider possible. Never name
the person who would join on a particular deal. Allow a range, “unsure”
or no answer separately for each role. If someone cannot imagine the
partnership, leave its expectations missing. Keep ranges as ranges.
Report each role's response count over eligible prompts, paired answers,
and uncertainty by locked action, including passers. Do not select only
offers that were accepted or hands on which a pair actually played.

A responder's estimate of the asker's tricks measures perceived strength
given that prefix and the responder's own cards. It does not isolate a
causal effect of hearing the bid. Keep these stated expectations apart
from confidence, realized tricks, forecast calibration and seat points.
Never grade the answers against a conventional split. This descriptive
check does not change the primary any-join comparison. The separate
[signalling proposal](https://github.com/Peiffap/wiezen/pull/218)
examines mechanisms in simulation.

## Keep the evidence sources separate

**Individual blind choices.** One person's reactions can test predictions
of that person's actions, including when they pass on weak hands. They
cannot identify how other people would respond to that person's Vraag.
If only the asker provides feedback, leave human join and make rates
unavailable. A small optional response can distinguish a preferred bid,
a personal estimate and an observed reply. Keep each field optional
and never infer an omitted value from the others. Compare individual choices with simulations descriptively.

**Independent natural tables.** On fresh deals, consenting human seats
choose freely and play to settlement. This is the primary validation of
pre-bid any-join probabilities on requests people actually make. Keep
the earlier unselected opportunities to show who chose to ask. On a
natural Pass the result of asking is unobserved. Never code it as a
failed request. A single observed table supports claims about that table
only. A game with bot responders belongs in a separate mixed-table group.

**Independent assigned openings.** To assess an invitation even on
normally passed hands, use a separate duplicate experiment. Preselect
prefixes where both Vraag and Pass are legal, before seeing choices.
Randomly allocate one copy to each action at independent tables with
the same physical cards, dealer, seat and public prefix. For later
prefixes disclose that the history was supplied. Explain the assignment
procedure to participants, keep the counterpart and predictions hidden,
and let everyone choose freely thereafter. Randomize which table gets
which arm across deals. A participant sees one copy only. Use separate
blind choices to identify naturally passed hands before assignment.
Keep assigned estimates separate because an assigned bid can convey
different information from a voluntary one.

## Compare points on every branch

For the assigned comparison, take the original acting seat's
[settlement](RULES.md#scoring) on the Vraag copy minus its settlement
on the Pass copy. Never replace Pass with zero. A prior passer may later
join or overcall. Report the mean paired difference and adverse tails.
If comparing two recommendations, precommit both actions from the same
blind view. Keep agreements with zero difference and preassign a matched
copy for each distinct recommendation, including a higher bid. Report
this policy contrast separately from always asking versus passing.

Keep these disjoint outcomes of asking in the unconditional point total.

- A join survives to play, including failed contracts and overtricks.
- A join occurs and a later raise displaces the pair.
- A raise displaces Vraag before anyone joins.
- Three responses are passes and the asker accepts alone or declines.
  Record these separately. A decline redeals for zero immediate points.

Continue every branch through the legal auction, exchanges and settlement.
Count all-pass redeals and changes in who declares. Show branch frequency,
conditional points and contribution to mean seat points. Their sum must
match the unconditional mean. A branch with no observations has zero
observed contribution and an unavailable conditional mean.

The paired human estimate concerns the participating tables, averaged
over random assignment of tables to actions. It does not reveal what
one specific person would have earned on both branches. Keep an
individual's blind choices distinct from these independent outcomes.

For a separate **model-based** estimate, use paired Rust continuations on
the same compatible hidden deals and matched randomness across actions.
Each future actor sees its own legal view. Preserve independent evaluation
streams, matched total search work and all continuations, including
opt-outs. Never feed an actual hidden deal into advice or grade a player
by hindsight. Simulation precision concerns this model only. It cannot
replace an unobserved human counterfactual or an independent table.

## Sparse feedback and validation decisions

Before any validation, fix the target population, number of independent
hands and tables, session limits, model versions, feasible precision and
minimum useful changes. Lock the candidate and the primary comparator
before the held-out sessions. Size from separate feasibility counts and costs.
Do not top up sparse cells after seeing results. Compare frozen forecasts
on the same opportunities against both the existing model and a simple
rate fixed on independent development hands. Never fit a rate, cutoff
or adjustment on the validation outcomes.

Use the paired change in binary Brier loss for **any join on natural
requests** as the primary forecast comparison. Compute squared error
against the observed zero or one and subtract the frozen model's loss
from the candidate's on that same invitation. Lower is better. Report
responder and standing-pair losses separately, plus forecast means,
observed frequencies and calibration counts in predeclared bins. Give
numerators and denominators, including zero events and empty bins.
Average repeated opportunities within a deal before averaging deals for
the paired comparison. Show raw opportunity rates alongside. Keep trick
counts descriptive under the [joined-trick definitions](VRAAG_TRICKS.md).
No individual trick quota defines a correct choice.

For missing outcomes show observed-only estimates and sensitivity. Among
N known requests, with J confirmed joins and M unresolved results, the
possible any-join rate spans J/N through (J+M)/N. For a known forecast
on an unresolved binary outcome, evaluate both labels and sum the smaller
and larger paired loss differences as bounds with the original weights.
Report missing predictions as lost coverage. Do not count unshown or
skipped decisions as nonjoins. For missing paired settlements report
incomplete pairs and sensitivity to the legal payoff range. Never fill
them from simulation. A zero denominator is unavailable.

Keep both copies, all seats, offers and dependent redraws together.
Report paired intervals over independent deals within the prespecified
position blocks and leave-one-deal sensitivity. For repeated participants
also show table or session sensitivity and leave-one-table results. If
there are too few independent tables, restrict the conclusion to those
observed. If sparse support, missing outcomes or uncertainty can reverse
the conclusion, report it as unresolved. A forecast gain alone warrants
no change to bidding advice without independently supported seat value.
