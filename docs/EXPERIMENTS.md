# Search experiments

Keep independent changes separate. Record the hypothesis here before tuning.
Use [the evaluation guide](EVALUATION.md) for running and auditing duplicate
matches. Keep raw deals in ignored tournament output and commit summary results.

## Current baseline

1. Draw a legal deal once, and compare every legal bid or card on that deal.
   Play a real continuing auction, including displaced bidders and the choice
   to decline an unjoined Vraag. Score the acting seat's own settlement.
2. On each future turn give the actor its hand and the public evidence.
   Draw private alternatives to evaluate legal actions. Only the chosen action
   changes the original deal. Bound recursion with full-depth private
   trees and one shared deadline. Check that the root hand never leaks.
3. Reuse private samples and equivalent resolved contracts within one deal.
   Skip forced moves. Cut off score searches when all four payouts are fixed.
   Keep every independent declarer in the test. A partnership can still earn
   overtricks after reaching its target.
4. Use Rust players for all simulations. Check conditional win and point
   forecasts, redeals and measured time against the configured clocks.

## Current hypothesis

Grouping consecutive private ranks in B should reduce the number of
branches per decision and allow more complete deals in the same time.
Measure this separately from visits, which can fall when work is skipped.
Check equal-clock points against A. Playing the lowest rank can still
signal information or change later search, even if the two cards beat
identical opposing cards. See [measurements](SEARCH_PERFORMANCE.md).

## Controlled comparison for each change

- Freeze a reference revision. Toggle one change. Seat baseline 100 ms,
  baseline 250 ms, changed 100 ms and changed 250 ms together. Use the same
  budget per bid and per play. Rotate all four through the same four hands.
  Balance opponent order in blocks of six independent shuffles. Retain redeals.
- Treat short clocks as screening tools. Repeat the same decisions with
  more time and independent seeds. Check stability separately from accuracy.
  Before changing live strategy, confirm on new deals with longer clocks
  for everyone. A longer replay against archived results still measures
  outcomes produced by the original short-clock players.
- Compare changed minus baseline **within each budget**. Report the two
  within-version time comparisons separately. Use the shuffle as the
  resampling unit for paired 95% intervals. Do not select the best seed.
- Hold compiler, release settings, machine, worker count and Rayon threads
  fixed. Record seed, revisions, flags, actual latency and budget overshoots.
  Use fixed-work runs for correctness and wall-clock runs for playing strength.
- Report outer deals, candidate evaluations, distinct search states, private
  draws, completed leaf simulations, forced moves, cache hits and early exits
  per decision and per second. Split opening bids, responses and each trick.
  A deal, a visited node and a legal action represented by a shared search
  are different quantities. Mark unavailable counters explicitly.
- Measure personal points per deal, positive settlements, paired board
  wins/ties/losses, relative Elo and forecast error. Compare identical
  opening positions separately. Use a held-out confirmation set before
  adopting a change. More nodes alone do not establish stronger play.

## Backlog

| Experiment | Hypothesis and checks |
| --- | --- |
| Wider rank grouping | Consider gaps containing only publicly played cards after validating the adjacent-rank experiment. |
| Perfect-information continuation | After retiring Python, add a second Rust player that gives simulated actors the sampled deal. Keep root observations identical. Compare at both budgets. Distinguish seeing the deal from solving it exactly. Test small endgames by exhaustive search. |
| Private search effort | Vary private trials while measuring the cost in complete outer deals. Check whether more time should improve actor decisions, root precision or both. |
| Statistical stopping | Compare paired score differences on shared draws. Require enough observations and uncertainty bounds valid under repeated inspection. Measure false eliminations against exhaustive candidate runs, including rare large swings. |
| Reuse across positions | Try a bounded cache of equivalent information states. Keys must include legal public facts, private hand, trick order, contract, totals, and remaining search budget. Verify cached and uncached results under fixed work. |

### Rank grouping safeguards

Trick strength alone permits rank substitution, but playing a known turned
card or an exchanged card can reveal different information. Forced leads,
public ownership, refusals and information conveyed by the play must survive
any mapping. Begin with ordinary non-public cards during play. Never merge
auction choices or change recorded card identities. Check small endgames by
enumerating all legal continuations. Compare values under the rank mapping
and test for sampling or tie-breaking bias before the timed tournament.

### Why use private views first?

A line requiring a different choice for each invisible holding may be
impossible for a real player to execute. The literature calls this strategy
fusion. [Cowling, Powley and Whitehouse](https://eprints.whiterose.ac.uk/id/eprint/75048/1/CowlingPowleyWhitehouse2012.pdf)
study search over information sets. [Goodman](https://arxiv.org/abs/1902.06075)
examines leakage into simulated players and re-sampling from their perspective.
The bounded nested search here is a separate implementation choice. Neither
paper establishes which player will score better in Wiezen at these budgets.
