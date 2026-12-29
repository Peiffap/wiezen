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
