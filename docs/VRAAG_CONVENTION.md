# Does Vraag communicate enough for a partner to join?

**Mechanism proposal only.** A player expecting roughly five tricks might
ask because a partner expecting about three could join. A weaker player
can also ask cheaply if an unanswered request can be declined. Responders
who expect weak asks may wait for exceptional hands. Their selectivity
can in turn protect weak askers from costly partnerships.

The [historical bots](VRAAG_TRICKS.md#archived-diagnostic-28-december-2026)
averaged 2.52 tricks for the asker and 6.25 for the volunteer in 166
standing partnerships. Those are selected outcomes. They cannot establish
human expectations. The [private responder test](PRIVATE_RESPONDER.md)
also found that simply adding bid evidence more than doubled false joins
against its bot teacher. More joins alone would be weak evidence.

Five and three describe a hypothesis. Never use them as a split, prior,
training label, threshold or individual quota. A pair makes with **eight or
more combined**. Use [native settlement](RULES.md#scoring) over the
whole distribution of final tricks. Adding two means misses the risk of
falling short and the value of a sweep.

[Bridge strategy ideas](BRIDGE_STRATEGY.md) trace 1,259 requests and
identify a test for how the first responder values passing.

## What changes at the table?

For each compatible deal, estimate the probability of each legal action
from that hypothetical actor's hand and public prefix. A listener updates
the relative likelihood of deals from other players' voluntary choices.
Ignore own and forced choices as evidence. Preserve the dealer, turned
card, declarations, prior passes, seat order and exact legal menu.

| Moment | What to estimate from each available private view |
|---|---|
| Before Vraag | Compare asking with passing and every legal alternative. Simulate all responders. Include displacement, the possibility of playing alone and the option to decline. |
| At each offer | Infer how likely this asker was to ask with each possible hand. Include earlier responses. Compare Meegaan with passing and every legal raise. A player expecting three may still prefer to pass. |
| After a pass | Update beliefs about the passer and the help still available. After three passes to Vraag let the asker genuinely choose between playing alone and declining for a redeal. |
| After a join | Update the asker's view of the volunteer and each defender's view of both partners. The offer closes. Remaining responders can still displace the partnership. |
| After a raise | Retain earlier evidence. Follow the [new response order](RULES.md#bidding), including re-entry by earlier passers where legal. A join does not restart responses. A displaced Vraag cannot be revived. |

Report separately the chance anyone joins given an ask, each action's
probability given that specific offer was reached, the chance a joined
pair stands, and the chance of making given it stands. Do not count
unreached offers as passes. For [role trick estimates](VRAAG_TRICKS.md#measure-the-same-outcome-at-different-moments),
condition on the partnership standing. Before a partner is known, average
possible volunteers by their simulated mass. Use unconditional seat values
for choices. No forecast sees future actions, actual hidden cards or a
future partner's identity.

## Cross the sender and listener before allowing feedback

The [voluntary policies](VRAAG_POLICIES.md) specify how to change the
ask signal at matched public rates and isolate the listener's response.

Use a fresh synthetic population. Freeze a common estimate of trick
potential from each actor's own view against a neutral partner and fixed
play policies. Estimate it on streams independent of both choices and
evaluation. Keep its continuous scale. Do not use how many tricks that
actor later took to define the strength of the hand.

1. **Vary the actual sender.** Compare ordinary A with a second frozen
   asker whose chance of choosing Vraag rises more strongly with estimated
   potential. Match marginal ask rates within public menu and position on
   separate development hands. Keep the same choice among alternatives
   conditional on declining to ask. Check the strength gradient and rate
   match on fresh hands. If they fail, report the failed manipulation.
2. **Vary the listener independently.** Cross each sender with ordinary
   A responders and responders interpreting a voluntary ask under the
   stronger sender model. Hold that interpretation fixed against both
   populations. Change only the inferred likelihood of the observed ask.
   Keep the full menu, private information and continuation policy fixed.
   Add a hand-independent legal sender with matched public action rates
   as a negative control.
3. **Test the return path separately.** With an unchanged actual responder,
   vary only how selective the asker expects volunteers to be. Then hold
   those expectations fixed and vary actual selectivity. Measure asking
   value and frequency across the original potential scale. On common
   prefixes after each response, separately change only the asker's
   interpretation of that response. Check whether a join conveys strength
   the asker underestimates. Keep the decline option throughout.

Assign distinct focal asker and responder seats before the deal and
rotate them. Change only the focal asker's choice where Vraag is legal
and the focal responder's inference when offered that ask. Keep other
seats and play policies fixed. Pair fresh deals and streams across the
four combinations. Retain every assigned deal, even weak
non-asks, unreached offers, overcalls, re-entry, declines and losses.
Assigning a seat leaves its action voluntary. A separately imposed Vraag
has no voluntary signalling content and must stay in a separate control.

## What would distinguish the explanations?

For each sender population measure the change in the assigned responder's
settlement from interpreting a stronger signal. The main contrast is that
change against stronger senders **minus** the change against ordinary
senders, averaged over all assigned deals. A positive interaction can
coexist with losses in both populations. Show both changes, the asker's
results and every other seat separately.

On common pre-action views seal choices before independent private
continuations price every legal action on matched deals and fresh streams.
Count missed profitable joins and costly joins against the best alternative,
including the size and uncertainty of the value gap. Keep these controlled
branches separate from natural frequencies. Report full-menu Brier loss,
role forecast errors, settlement and worst losses. A gain that persists
with hand-independent asks weakens the signalling explanation. The proposed
feedback loop also predicts that greater partner selectivity protects
weak asks and that expecting it raises their appeal. Test both links.

Keep rotations and repeated decisions together by deal. Compare at matched
total visits including private replies and evidence pricing. Freeze costs,
coverage, independent controls and uncertainty rules before any test.
Any later feedback cycle must update one side at a time against a frozen
partner and face untouched partners and opponents on new hands. Bot-only
cross-play can establish sensitivity to a convention. A claim about people
requires [independent validation at human tables](https://github.com/Peiffap/wiezen/pull/217).

Keep all game behavior in shared Rust. This proposal is separate from the
[four-world assessment](VRAAG_ASSESSMENT.md). No data access, fitting,
engine change or trial is authorized here.
