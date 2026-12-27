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

### Short lookahead and paired pruning pilot

A replay at `fd5ccc6` tested 96 actual Vraag leads on 32 different
deals, 20 joined and 12 alone. Each deal contributed trick 1, 4 and 7,
with 13, 10 and 7 legal cards. The first 5 deals came from the clock
comparison (150427), 12 from 615029 and 15 from 412803. These results
apply to leading in Vraag. Following suit, auctions and rare contracts
need separate evidence.

For each position, the Rust harness redrew compatible opponents from
the actor's information. All cards shared the same deal and random stream.
The normal private search used eight inner draws throughout. Each card
received 96 full results. On the first 16 deals we also stopped after one
or two completed tricks, returning to the root player's next decision.
The frozen practice network at 4,096 new deals evaluated that player's
observation in seat points. No future opponent hand entered the network.
The reference for screening was the mean of the other 80 full results.
It has sampling error and shares the search engine's biases.

The screen keeps at least the top half by estimated points. For every
other card it compares the leading card's signed point advantage on each
shared deal. It drops a card only with at least four nonzero differences
and a mean gap greater than two estimated standard errors. This is a
one-time diagnostic inspired by [sequential halving](https://proceedings.mlr.press/v28/karnin13.pdf).
Selecting the leader from these same draws means the threshold has no
formal confidence guarantee. A miss means the entire reference-best set
was removed. Loss measures the gap to the best surviving reference value.

| Evidence per card | Removed / 960 | Misses / 96 | Misses costing ≥1 point | Mean loss |
|---|---:|---:|---:|---:|
| Eight full results, always drop lower half | 448 | 25 | 0 | 0.072 |
| Eight full results, guarded | 151 | 10 | 0 | 0.024 |
| Sixteen full results, guarded | 174 | 6 | 0 | 0.025 |
| Sixteen one-trick values, guarded | 411 | 34 | 3 | 0.121 |
| Sixteen two-trick values, guarded | 348 | 19 | 2 | 0.082 |
| Both eight full and eight two-trick guards agree | 68 | 1 | 0 | 0.001 |

Median elapsed cost per draw was 27% of a full comparison for one trick
and 43% for two. The two-trick fraction rose from 35% on trick one to 54%
on trick seven. In a separate allocation estimate we charged measured
screen time and allocated remaining work uniformly to finalists, assuming
equal average cost per card within each position. The last 48 full draws
were reserved to assess the final selection. At a budget equivalent to
32 full comparisons, the two-trick screen allowed 39 full comparisons
per finalist on average. Mean gap to the reference choice was 0.522
points versus 0.564 for uniform allocation. The paired 95% board
bootstrap interval for the difference was −0.122 to +0.038. At 16
comparisons the gap changed by −0.110 [−0.241, +0.006]. Both intervals
include zero. This model cannot establish a playing-strength gain.

**Next test.** Collect a two-trick prediction during each of the first
eight complete trajectories. Retain the trajectory to settlement to
avoid repeating its expensive opening. Use agreement for a one-time
shortlist. Keep a small share of subsequent draws for rechecking
discarded cards, and rank finalists by full settlements. Measure any
feature construction, inference and rescheduling cost in a timed
duplicate match on fresh boards. The baseline and app remain unchanged.

### What the short estimate predicts

The [two pilots](../rl/RESULTS.md#paired-search-pilot-100--2500-ms)
use a frozen early practice model. We also checked how much a short
estimate tracks the eventual difference in points for the *same pair*
of moves when hidden cards vary. On the first 16 common draws of the
96-position study, subtract one card's result from the other's for each
unordered pair. Center each vector of 16 differences on its own mean.
Pool all centered pairs at a given trick and compute Pearson correlation
between the short and full differences.

| Lead on trick | One-trick reading | Two-trick reading |
|---|---:|---:|
| 1 | 0.038 | 0.078 |
| 4 | 0.045 | 0.067 |
| 7 | 0.092 | 0.153 |

This tests whether the particular hidden draw that favors one move in
short search also favors it at settlement. Centering removes any stable
ranking across draws. A network might still rank average moves well.
The weak correlation argues for caution when using an individual short
reading to stop a continuation. A next test should compare a current
value model and full paired scores alone under identical work, using
unseen deals and including Piccolo. Separate decision quality from
wall-clock timing and track the cost of mistakes that change the payout.

### Piccolo follow-up at 528,384 ordinary deals

The fixed-work Rust probe at `899f4ea` used the first Piccolo game per
deal from clocks-150427. On tricks 1, 4 and 7 take the lead and first
subsequent play with at least four legal cards where available. This
gave 116 decisions on 22 deals and 962 legal cards. The local artifact
`tournament_results/short-search-528384` includes the fixtures, test
harness, weights, raw results and analysis. Each decision used 96 draws
to settlement, plus one- and two-trick estimates on the first 16.
Each sampled hand and random stream was shared across legal cards.

| Initial evidence under the two-standard-error guard | Cards removed | Best set lost | Loss ≥1 point |
|---|---:|---:|---:|
| Eight full results | 64 | 4 | 0 |
| Sixteen full results | 155 | 7 | 0 |
| Sixteen one-trick estimates | 324 | 39 | 8 |
| Sixteen two-trick estimates | 221 | 24 | 7 |
| Agreement of eight full and eight two-trick estimates | 14 | 0 | 0 |

The reference is the mean of draws 17–96. Two-trick values cost about
47% of a full draw at the median. On leads the centered within-pair
correlations with settlement were 0.076, 0.124 and 0.217 for tricks
1, 4 and 7. Both the early values and the full results depend on the
simulated players. The guard is a heuristic.

To check how sensitive the full-only screen is to draw order, randomly
split each 96-draw record 256 times. Reserve 48 draws for assessment.
At a budget of 32 complete sweeps, keep the top half after eight full
draws and allocate the rest to survivors, capped at 48 draws per card.
Average the change in loss first within each position and then within
each deal. Bootstrap the deals 10,000 times. Negative means improvement.

| Study | Always halve | Keep uncertain cards under the guard |
|---|---:|---:|
| 32 Vraag deals | −0.027 [−0.044, −0.013] | −0.010 [−0.020, −0.002] |
| 22 Piccolo deals | −0.008 [−0.024, +0.009] | −0.001 [−0.009, +0.007] |

The repeated splits reuse the same data. The cost model charges equal
work per continuation. These small gains in Vraag warrant testing a
full-settlement shortlist with occasional recovery on fresh positions.
Avoid promoting a short-value filter for Piccolo. The
[network audit](../rl/RESULTS.md#piccolo-defense-and-network-width)
found a frequent constant value in defensive play.
