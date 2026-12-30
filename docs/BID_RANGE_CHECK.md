# What does an auction reveal about the unseen cards?

This development check compares three ways of estimating who holds each
unseen card. Give them the same 64 legal allocations. Use equal weights,
Rust A's four-world bid replays plus its partnership signal, or a conditional
logit fit. Also retain the bid replay without the extra partnership signal.
A better forecast here would motivate a decision test. It would establish
neither human compatibility nor better play.

Use the 408 mixed-table development deals with 32 bidding and eight card
sweeps. Keep all four rotations together. Read the verified auctions in
board and rotation order. Each input line contains the original seed, the
ordered v2 seat mask and all auction actions, excluding the separate decision
to play alone. Replay in Rust. Exclude declarations. For each deal take the
first nontrivial Rust A view after a pass-only prefix, immediate and delayed
Vraag responses separately, then the first for each other standing bid
family. Select before observing the action. Never filter on the result.
Reserve 128 turn indices per row from 0xeb91000000000000. Use the native
sweep derivation. No reuse claims beyond this development comparison.

Fit on three 102-deal sources and score on the fourth, rotating the held
source. During fitting only, add the true allocation as the positive
example among the draws. The model learns how strongly the bidders' suit
lengths and high and low cards distinguish the observed deal from legal
alternatives. Average the features over previous bids by other seats,
including passes. Use 60 full gradient steps of 0.4 with a fixed 0.03
weight penalty. No fit on held-source outcomes or scores. At prediction
time the true allocation is never inserted. Sampled worlds reflect the
observer's hand, dealer's turned card and absence of declarations.

The main outcome is the sum of squared owner probability errors per
uncertain card, averaged by view and then equally by contributing deal.
Report paired differences with 10,000 whole-deal resamples stratified by
source. Keep all views, show support by family and report effective sample
size and high-card point error. Overlap between training folds makes these
descriptive intervals conditional on the fitted models. Use a fresh cohort
before promotion. No changes to the live engine.

Run the ignored release test
`table::ordered_fixtures::ranges::ranges` under feature `rl`, one thread,
with `WIEZEN_RANGE_INPUT` and a new `WIEZEN_RANGE_OUTPUT`. Stop on any
failure or if cumulative tree visits exceed four billion. Require a final
completion record. Output carries board, situation, uncertain card count,
equal/current/fitted losses, current/fitted effective counts, loss without
the added Vraag signal, then high-card mean squared errors for equal,
current, fitted and replay-only weights. No private hands are exported.

## Can a residual policy read auction signals on fresh deals?

Use the frozen **imitation** checkpoint of the [residual pilot](../rl/README.md#residual-pilot-offline-only).
It was trained directly on the two search players whose bidding behaviour
we want to model. No learning or style labels on the new hands.
[Policy-based inference in Skat](https://arxiv.org/abs/1905.10911)
motivates scoring the likelihood of each observed action under each
legal allocation. The policy scores even Pass against the entire menu
available then. Each previous bidder sees its own hypothetical cards
and the public prefix. This test ends at the observer's first decision,
so there is no earlier action of their own to double-count.

Use 192 fresh physical deals beginning at 0xeb96000000000000. Rotate
the observer through second, third and fourth in opening order. On each
deal run two tables, one with all other seats using Rust A and one with
ordered v2. These contrast more selective and more frequent asking.
Do not tell the observer which table it is on. Keep declarations and
unavailable decisions as explicit skips. Use native fixed work of 16 bid
and 4 play sweeps. Reserve 256 offsets per deal from 0xeb97000000000000.
Share prefix turns from offset zero, the observer call at 16, and paired
continuations from 33. Preserve every zero change.

Give all estimators the same 64 legal proposals. Compare equal weights,
current evidence including the partnership signal where applicable,
the product of neural bid probabilities and its square root. Mix each
probability with 5% uniform mass across the current menu before taking
products. This hedge against unfamiliar play and the square root are
fixed heuristics. Neither estimates a human convention. There is no
hand-strength threshold. As in [Bayes' Bluff](https://arxiv.org/abs/1207.1411),
distinguish uncertainty about cards from uncertainty about a player's
strategy. This pooled policy does not yet infer individual styles.

The main paired contrast is square root minus current owner loss.
Also show legal-only comparisons, high-card point error, effective
sample counts, and each table separately. Give each physical deal equal
weight after averaging eligible tables. Use 10,000 paired whole-deal
resamples, seed 20261230. For decisions replace only the root weights
with the square-root variant, preserving Rust A's anticipation of replies.
Require each draw to match the forecast bank. On disagreements play both
choices to settlement on the same board with unchanged players thereafter.
On agreements the seat difference is exactly zero. Show points per
assigned deal including skipped turns. Costs count actual tree visits,
excluding neural arithmetic. Stop at 12 billion visits, require the
completion record and both tables per board. No speed or live strength
claim from this screen.

Run the ignored release test from the project root using the built test
executable with feature rl. Set WIEZEN_FROZEN to imitation.safetensors and
WIEZEN_TRANSFER to a fresh output file. Use the exact test name
`table::ordered_fixtures::ranges::transfer::transfer` with one thread.
The persistent Python process only performs batched network inference.

## Does the amount to infer depend on who asked?

A retrospective check on the archived Rust `asker_strength` forecasts
used 438 offers on 294 development deals. Keep the first open offer per
deal and bidder style facing a Rust A responder. Average squared errors
over recorded styles within each deal. Rotate the four sources, fitting
on three and predicting the fourth. All rotations of a deal stay together.

Use a convex combination of the predicted means from ordinary bid replay
and the reference including its extra partnership signal. Fit the fraction
of the reference by least squares on asker high-card points, clipped to
[0, 1]. Apply the same fraction to trump counts. Compare fitting one
fraction for all bidders with fitting separately by known bot style.
This mixes forecasts after normalization. Halving the log signal before
normalization is a different experiment.

| 64 layouts | Asker high-card mean squared error | Asker trump mean squared error |
|---|---:|---:|
| Full reference | 15.600 | 2.396 |
| Replay alone | 12.545 | 1.769 |
| One fitted fraction | 12.548 | 1.765 |
| Known bidder style | 12.186 | 1.716 |

Reference fractions across folds were 0.57–0.67 for Rust A askers
and zero for ordered v2 askers. Both still use bid replay. The pooled
fraction was only 0.013–0.069. Known style minus pooled high-card error
was −0.362 (95% interval −0.659 to −0.062) at 64 layouts and −0.299
(−0.595 to +0.004) at 128. Use 10,000 paired whole-deal resamples within
source, holding the fitted fractions fixed. These intervals omit fitting
uncertainty. The inputs were previously inspected, so this is a lead for
fresh validation. We had bot identities here. A real table would need
a profile learned from observable choices before the current deal.
There is no new human evidence or game result from this check.

## Can public bids identify the style?

We adapted the distinction between an uncertain strategy and an
uncertain hand from [Bayes’ Bluff](https://poker.cs.ualberta.ca/publications/UAI05.pdf).
The [Skat policy inference study](https://arxiv.org/abs/1905.10911)
motivates using observed choices to infer holdings. This test varies
the interpretation of Vraag. It uses no strength threshold.

Reuse the four development sources and predictions above. Take only the
first rotation's opening bid if Vraag was legal (331 openings). Group
earlier public actions by bot type to construct two anonymous histories
per source. This simulates a recurring player of each type. It assumes
the observations have already been linked to the right player. No
actual human histories were used. At each offer, use only that player's
last 16 eligible openings strictly before the current board. Reset at
each 102-board source boundary. Exclude all copies of the current deal.

On the other three sources, estimate pass / Vraag / higher frequencies
for each bot type with one added observation per category. Start with
the deal-weighted type frequencies among training offers plus one count
each. Multiply by the likelihood of the past openings and normalize.
Use these probabilities to mix the two fitted forecasts above. The
control uses the same forecasts and prior with no past openings.
The true bot label routes earlier records and never enters the predictor.

| Mean squared error, lower is better | High cards, 64 layouts | Trumps, 64 layouts | High cards, 128 layouts |
|---|---:|---:|---:|
| Prior only | 12.598 | 1.763 | 12.583 |
| Public opening history | 12.277 | 1.731 | 12.323 |
| Known style | 12.186 | 1.716 | 12.242 |

At 64 layouts history reduced high-card error by 0.321 (95% interval
0.103 to 0.532). The change in error by held source was −0.336, +0.156,
−0.613 and −0.481. The worst change was +8.71 squared points on board
164, a delayed offer by an ordered bidder holding just six high-card
points. Relative to simple replay alone the change was −0.268
(−0.569, +0.033). At 128 layouts the difference from prior alone was
−0.260 (−0.443, −0.074). Paired resampling as above keeps estimates and
earlier histories fixed. It misses shared history and training variation.
Treat this as a reason to test new tables with persistent identities,
including players outside these two styles. It does not show better
joining decisions or establish how humans bid.
