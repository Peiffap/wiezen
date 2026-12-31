# Does the full auction help a card player?

Test the reference from dd74364. Freeze the auction, final contract and
exchange once per deal. Change **only how the acting player weights legal
hidden hands**. Use the same legal card groups, rollout search, physical
card selection and settlement throughout.

- **Private rollouts** draws from the remaining cards subject to the actor's
  hand, public cards, declarations, forced leads, exchange and known voids.
- **Auction-weighted rollouts** also replays the ordered auction on each
  sampled layout, restoring exchanged and played cards first. Estimate
  how likely each other seat was to make the observed choice given its
  hypothetical hand and the menu it faced. Passes, displaced bids,
  repeated actions and accepting Vraag alone count. The actor's own bids
  advance the state but add no evidence. The existing Review candidate
  uses four worlds per event, a 5% uniform mixture and divides summed log
  likelihoods by the square root of the number of included events.

Recompute this at each real decision. Both use the same private simulation
for subsequent turns. No voluntary card signalling model, learned human
likelihood or perfect-information play. The chosen likelihood approximates
bidder behavior. It need not match even the reference player's selective
asking rule. [Earlier results](ORDERED_FINDINGS.md) found better forecasts
but appreciable uncertainty about the effect on points.

## Cases and comparisons

Generate 4,096 independent reference deals with 16 sweeps for bidding
and four for play. Include redeals and early settlements in coverage.
For one position per deal start looking at card 0, 16 or 32 (index modulo
three). Keep the first decision with at least two distinct card groups.
Record the actual trick. Separate role, multiple declarers, displaced
bids and all game families, splitting Abondance by target.

Keep 408 legal controls separate. Use 24 examples per prescribed auction,
covering every contract, including all four Abondance levels, simultaneous
declarers and overcalls. Any missing rare natural group remains missing.
Scripted decisions do not measure bidding quality or natural frequencies.

1. With the same 32 draws score every card group without elimination.
   Check identical unweighted outcomes and count every other-seat event.
   Reconstruct those same draws and compare mean multiclass Brier loss
   for remaining nonpublic cards outside the actor's hand. Lower is better.
   Hard constraints can already identify some owners.
2. **Primary** is the paired difference in acting seat points per eligible
   natural decision at 200 ms, including the cost of inference. Repeat at
   one second on indices divisible by five. Alternate order within starting
   stage and reverse on the longer clock. A missed decision uses the first
   retained card. Record misses, late calls and draws. Keep both choices
   fixed before independent play. On disagreements average four paired
   continuations with eight-sweep private players on the original deal.
   Agreements contribute zero. This reduces rollout noise while holding the hidden cards fixed.
3. On every eighth index reaching play, reset to the first lead even if
   the isolated position was never reached. Rotate the focal seat every
   game pair and reverse order every four pairs. Let it play the entire
   hand both ways with 200 ms per card and new common keys by trick and
   absolute actor. The other three seats use eight-sweep private play.
   Compare the focal seat's final IWWA points, preserving all ties.

Report win, tie and loss counts and leave-one-deal-out ranges. Use
10,000 paired whole-deal resamples per row, seed 202612316. Flag constant
or sparse groups below 20 deals without an interval. Treat subgroup
differences as exploratory and keep natural and assigned results separate.
A global gain cannot establish that an individual rare contract improved.

## Reproduction

Build the release test executable with the locked rl feature. Run the
ignored tests under `table::auction_cards` individually with `--exact
--ignored --test-threads=1 --nocapture`. The stage order is fixed.

- `panel` uses independent Rust workers. For index i, reserve 65,536
  consecutive seeds from 0xec18000000000000 + 65536 i. Only assigned
  examples search the range for a compatible declaration.
- Require exactly one case, settled or redeal record per index in order
  and exactly one fixed score per case. Set `WIEZEN_CARD_CASES` to the
  ordered case lines. Run `clocks` with one Rayon thread.
- Set `WIEZEN_CARD_GAMES` to case and settled lines at indices divisible
  by eight, preserving order. Run `games` with one Rayon thread.
  Strip the test runner's heading from the first record in each file.

Validate all rows and receipts before reporting. Never substitute deals
after errors. Discard timing evidence if more than 5% of load samples
exceed 25% CPU for a competing process or 60% aggregate external load.
Keep the study on the research branch. The live player is unchanged.
