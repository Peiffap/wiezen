# Search experiments

The completed endgame, prefix, allocation, reviewer depth, seat and
inference audits and the auction signal studies live in [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).
To run their historical commands, use a separate checkout with
`git worktree add --detach ../wiezen-history c8109b655a5d`.
Use the study's original revision where specified.

Keep independent changes separate. Record the hypothesis here before tuning.
Use [the evaluation guide](EVALUATION.md) for running and auditing duplicate
matches. Keep raw deals in ignored tournament output and commit summary results.

Before using ordered bids to weight unseen hands, follow the
[independent validation protocol](ORDERED_AUCTION_VALIDATION.md) for
teacher depth, calibration, downstream decisions and compute budgets.

## Current baseline

1. Draw a legal deal once, and compare every legal bid or card group on that deal.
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

## Rust MCTS status

Rust A remains the table player. The letter B has denoted different
experiments over time. Compare versions by revision and method.

| Method | Status | What the evidence supports |
|---|---|---|
| [Compact trees, allocation reuse, cheaper scoring and selection](SEARCH_PERFORMANCE.md) | Live | Identical outcomes and visit counts, 18.5% and 22.0% higher median throughput at 8 and 32 private draws. |
| [Forced moves and early settlement](SETTLEMENT_AUDIT.md) | Live | Stopping when every payout is fixed saved 357 of 1,885 tricks in one match. This counts omitted tricks, including forced plays. |
| [Bid evidence and fresh rechecks including Pass](SETTLEMENT_AUDIT.md) | Live | First-bid point errors fell at both clocks. Probability errors got worse. The combined experiment gained 0.54 points per seat per game [−0.47, +1.57]. |
| [Settlement timing as a tie-break](RARE_CONTRACTS.md) | Retired | No clear points advantage on 60 boards. Live and simulated seats now rank by the same seat points. |
| [Equivalent private ranks](#relative-ranks-inside-the-rust-search) | Rust A | Search evaluates the lowest representative, bridging ranks spent in completed tricks. A bot draws a physical card within the winning group. The [earlier adjacency comparison](#rank-contraction-in-the-reopening-league) left strength unresolved. |
| [Paired screening](PAIRED_ALLOCATION_AUDIT.md) | Rust A | Cards and bids use differences on shared draws. Bidding rechecks Pass and up to three surviving alternatives. Focused reviews use the same allocation. On 24 development hands the capped bid search matched the old shortlist's choice in all 96 comparisons. |
| [Ordered auction evidence](ORDERED_FINDINGS.md) | Opt-in | Better forecasts of partner strength did not rule out material losses after a void or on first play against shallow bidders. [Sharpening the probabilities](VOLUNTEER_SCALE.md#decision-on-scale) worsened individual response forecasts. |
| [Paired v1 and adaptive v2](../rl/RESULTS.md#paired-search-pilot-100--2500-ms) | Retired | Both used frozen neural estimates to schedule work and full scores to choose. The six-board pilots against A were inconclusive. |
| Full-settlement shortlist | Fixed-work study | Rechecking discarded cards changed the shortlist in about 61% of the fresh Vraag replay decisions. |
| Incumbent v1 | Retired | Compare each card with the current leader and stop when paired evidence rules it out. Superseded by the combined pruning trial. |
| [Incumbent v2](#incumbent-v2-against-rust-a) | Retired | Paired pruning in bidding and play drew the match 13/76/13. Only 26 of 102 boards were decisive. |

The [four-clock study](EVALUATION.md#four-clock-rust-a-comparison-seed-150427)
found the highest total score at the longest clock on its sample.
The [forecast audit](FORECAST_AUDIT.md) shows that the same action's
estimated success probability becomes more repeatable with extra time.
Systematic forecast gaps on rare bids remain a separate problem.

## Next experiments in priority order

The [matched price study](VOLUNTEER_POOLS.md) found no clear gain from
averaging probabilities. Single-call Brier improved with 16 worlds at
about four times the pricing visits. Retain the current four worlds.

In the [continuing auction study](CONTINUATION_PILOT.md), later bids
raised a volunteer's simulated return without reliably improving action
forecasts. Keep the standing approximation for historical pricing.

The [private responder test](PRIVATE_RESPONDER.md) found that weighting
the responder's draws by earlier bids increased join disagreement by
4.60 percentage points at four worlds, despite about eleven times the
visits. Keep Rust A. Recheck strength calibration on fresh hands before
extending [frozen generations](AWARE_NATURAL.md).

The [first opening lead pilot](OPENING_LEAD_EVIDENCE.md) exhausted its
budget. The [one-sweep study](LEAD_ONE_SWEEP.md) completed, but made owner
forecasts worse on both teacher and uniform leads. Retire that estimator
without a seat-value trial.

The [auction length comparison](AUCTION_LENGTH.md) found less
concentration but weaker forecasts of turned-suit length and high-card
points. Keep the existing divisor and close the exponent-one trial.

The [post hoc later-bid diagnostic](BID_PRICE_NOISE.md) found less
variation from repricing with Rust A than with v2. On the 19 eligible
hands under stronger bidding, the difference in owner prediction error
remained inconclusive. Keep Rust A and the existing four private worlds.

The [balanced Vraag study](VRAAG_RESULT.md) repriced fixed proposals on
86 eligible strong-bidding hands. It missed both 10% variance targets at
comparable work. Retain ordinary A without a downstream decision trial.

**Check opponent rank groups.** Audit simulated replies before extending
contraction to equally exposed hands. This needs exact
[symmetry checks](#deferred-symmetry-checks-after-bidding-awareness)
and a count of the opportunities left after public restrictions.

## Controlled comparison for each change

- Freeze a reference revision. Toggle one change, either an algorithmic
  change or an implementation speedup. Use two seats per version at equal
  clocks of at least 1,000 ms per card and 15,000 ms per bid for both.
  Use at least 100 fresh boards, normally 102 for 17 complete seating cycles.
  Rotate all four players through every hand once per board. Retain redeals.
- Run the [timed evaluator](../rl/README.md#long-running-comparisons)
  with one worker. Keep historical short-clock results separate. Compare
  challenger minus baseline with the board as the unit for paired 95%
  intervals. Do not select the best seed.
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
| Wider rank grouping | Rust A uses [relative ranks](#relative-ranks-inside-the-rust-search) throughout search. Keep prior control builds pinned. |
| Perfect-information continuation | Test a research player that gives simulated actors the sampled deal. Keep root observations identical. Compare at both budgets. Distinguish seeing the deal from solving it exactly. Test small endgames by exhaustive search. |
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

### Retired search variants

The two-trick neural screens had inconclusive six-board pilots. The first
incumbent search tested paired early elimination for cards. Its successor
extended elimination to bids and private simulations. The [full match](#incumbent-v2-against-rust-a)
did not establish an advantage. They are no longer selectable. The
allocation experiments, historical pilots and scripts remain in Git at
`14bc29d`. Retain the reference's regular shortlist and late elimination.

## Clockwise reopening league

Keep pre-reopening matches outside this pool. The comparison unit is a
new deal seed played with all four seat rotations. Each strategy occupies
eight seats per board. Subtract the two totals and divide by eight to get
the paired points gap. Use its sign once for board Elo. Six board layouts
cycle across the 102 boards. Give both sides 1 second per card and 15 per
bid, with a single Rayon thread per worker. Run four independent boards
concurrently. Log CPU contention and preserve the clock and seed ranges
when interpreting throughput. A match freezes both players, including the
native binary, until game 408. No new code enters a running match.

The thresholds below belong to this historical league. For new reference
decisions use [reference selection](EVALUATION.md#choosing-the-reference).

The Elo dashboard fits anchored ratings. The morning log gives the direct
match difference with a paired board bootstrap. A wide interval is a valid
outcome. For scale, even 102 decisive fair boards give roughly ±68 Elo
of sampling uncertainty near a tie. Avoid repeated tests on an expanding
sample. At a predeclared endpoint require at least 30 decisive boards and
positive lower bounds on both points and Elo to nominate a new reference.
Confirm on a second independent preset block before promotion. Preserve
the old reference for overlap. If the results disagree, keep the old
reference. Do not select candidates using the confirmation deals.

Run these from the root with an RL wheel built from the intended revision.
Use fresh paths for new comparisons and a fresh seed range for each match.

```sh
pool=tournament_results/reopen-league
RAYON_NUM_THREADS=1 rl/.venv/bin/python rl/overnight.py "$pool" --watch
```

This watcher reads `*/games.jsonl` from timed `rl/evaluate.py --trace`
matches and the sibling `az-factory` directory. It writes `morning.md`
atomically, incorporates local `notes.md`, and appends `reviews.jsonl` and
`diagnostics.jsonl`. Run one watcher per pool. Each set of 12 boards supplies
at most one private-view recheck per phase. It picks a disagreement at
identical histories, otherwise a shared decision. The independent recheck
uses the reference at 60 seconds per bid or 10 seconds per card.
It cannot label a decision optimal or measure regret. In particular, two
consecutive private ranks may have identical trick outcomes. A move
difference alone provides weak evidence. Separate discovery from testing.

Every 100,000 cumulative deals, use the first completed batch crossing
that count. Evaluate only the latest missed milestone on restart. The
256-deal self-play diagnostic measures seat value error and behavior.
Changing deal difficulty and redeal frequency affect error, so compare
policies on paired held-out observations before drawing conclusions.
Keep recovery snapshots independent of rated checkpoints.

### Incumbent v2 against Rust A

The first reopening match used `d6027fca25fa` for both sides on seeds
31010000–31010101. Four workers played 408 games at 15 seconds per bid
and 1 second per card alongside local training. The candidate combined
v1's card search and v2's bidding changes. The match measures the package.

**Keep Rust A at 1500.** The candidate won 13 boards, drew 76 and lost
13. Its paired advantage was +0.14 points per seat [−0.41, +0.75] and
0.0 board Elo [−33.84, +33.84]. Both intervals use 2,000 resamples of
whole boards. The league dashboard's separate Bradley–Terry fit gives
1500 [1433, 1567] for v2. Only 26 boards were decisive, below the required 30.
All four rotations redealt on 45 boards. On 56 boards including those
45, the four seat payouts remained identical across rotations.

| Searched decisions | v2 | A |
|---|---:|---:|
| Bids | 993 | 998 |
| Passes | 681 | 655 |
| Visits per bid | 205,022,213 | 200,090,292 |
| Milliseconds per bid | 14,980 | 14,980 |
| Cards outside closed Miserie | 3,469 | 3,466 |
| Visits per such card | 12,190,722 | 13,691,161 |
| Milliseconds per such card | 872 | 984 |
| Joined / offers | 20 / 411 | 22 / 408 |
| Accepted alone / unjoined | 9 / 103 | 9 / 112 |

Closed Miserie card IDs also encode exchanges, so the table excludes
those games from card counts. Across the complete traces five searches
exceeded their clocks. One A bid ran 1.06 ms over, one A card 0.38 ms
over and three v2 cards 4.07–32.94 ms over. The candidate pruned
16,786 bids and skipped 3.37 million subsequent bid evaluations. Its card
search can end as soon as one card survives. It used less clock time
and visited fewer positions per card on average.

Compare decisions only while all rotations share the entire public
history. Among 415 such auction decisions and 120 card decisions,
cross-engine action disagreement averaged 4.0% and 18.8%. Even within
one engine, repeated searches on the same random stream disagreed on
2.7% and 15.0% for v2, and 2.2% and 16.7% for A. Time limits can change
the number of completed draws.

On 31010097, v2 passed and A joined. A separate 60-second private
review also joined for an estimated +0.46. The joining rotation scored
−8 and the passing rotation redealt. On 31010096, both players and the
10-second review picked different cards, yet both rated seats scored
−3. These examples cannot identify the best move from one realization.
Keep the seeds out of tuning and confirmation.

### Research directions

- [Policy Based Inference in Trick-Taking Card Games](https://arxiv.org/abs/1905.10911)
  motivates weighting worlds by observed actions. Test a frozen likelihood
  model on unseen bids and cards. Compare held-out log loss, posterior
  calibration and effective sample count before using it for search.
  Never feed a hidden hand to a policy predicting another seat's choice.
- [Inner-Learning in Skat](https://arxiv.org/abs/2610.38304) explores
  cardinality constraints in deal generation. For Wiezen first measure
  rejection costs with voids, known cards and ace counts. Use hard constraints
  only for logical impossibilities. Soft beliefs about voluntary bids can
  be wrong. Check frequencies against enumerable small deals.
- [Policy Improvement by Planning with Gumbel](https://openreview.net/pdf?id=bERaNdoegnO)
  motivates comparing sequential halving to the current allocation in
  auction and card roots. Compare paired common draws, calls saved, and
  independent seat scores. A biased learned value or sampling hidden deals
  can defeat the theoretical assumptions.
- [AIVAT](https://arxiv.org/abs/1612.06915) suggests variance reduction using
  known strategy probabilities and baseline values. Clocked search does
  not currently log those probabilities. Keep duplicate-board intervals as
  the primary analysis until a suitable estimator can be validated.
  See [poker lessons](POKER_LESSONS.md) for a separate randomized
  control and a test of changing partner expectations.

### Private deal sampling cost

The [constrained sampling panel](SAMPLER_PANEL.md) separates historical
outer draws, private draws and Assist feasibility checks. It adds
declarations, exchanges and paired whole-decision checks to the coverage
of the earlier subset-selection experiment below.

Private draws during both bidding and card play unrank a uniformly
chosen subset from a bitset. Test whether selecting the card bit and
updating the ticket from the same comparison avoids expensive unpredictable
branches. Keep the same random draws, combination counts, card order,
ace restrictions and void handling. This also applies to the neural search
when sampling a hidden world.

An alternating fixed-work probe compared the old and new samplers on
512 ordinary auction positions and 512 partial hands with known voids.
Each pair used the same 512 draws per position per version. Across 16
pairs, all hand checksums matched. The initial isolated build without
link-time optimization showed median throughput gains of 62.5% and 14.8%.
A release build with the project's link-time optimization, independent
seeds and randomized remaining hands showed 43.9% and 12.6% respectively.
The new sampler finished faster on 16/16 and 14/16 pairs in that check.
The control was the sampler at `136d48a`. These local measurements pertain
only to sampling. Search speed and playing strength require separate checks.
The probe excludes declarations and exchanges, which retain native tests.

A separate Python-to-Rust comparison of complete self-play batches used
the same frozen 1.6M weights, 48 trials per card and 192 per bid. Across
ten alternating pairs of 32 deals the training examples and settlements
were identical. Relative to the pinned `d6027fc` wheel, median throughput
was 0.994× and only four pairs ran faster. No measurable end-to-end RL
benefit was established. Keep the training wheel stable while measuring
the impact on Rust search.

### Rank contraction in the reopening league

Test whether reusing a continuation for consecutive private ranks gives
Rust A more effective samples within the same clock. Freeze the search
sources at `d6027fca25fa` with the tournament routing and counter patch
on both sides. Compare the research variant `contract_ranks`
with unmodified Rust A search. Freeze the PyO3 module for all 408 games.
After the 2,100,032-deal neural match, use seeds 31030000–31030101,
four parallel workers with one Rayon thread each, 1 second per card and
15 per bid. The primary evidence remains paired points and board Elo.
Inspect visits, samples, time, redeals and decisions on common prefixes.
Do not credit estimates copied to equivalent cards as fresh rollouts.

**Result.** Across 102 boards and 408 rotations, contraction won 20 boards,
drew 67 and lost 15. The paired difference per seat was +0.38 points
[−0.39, +1.30] with a board Elo difference of +16.88 [−20.26, +57.87].
Both intervals include zero. Keep the ungrouped reference.

An independent depth study used 24 opening bids and 24 early plays,
reducing the budget controller's target from twice the square root of
milliseconds to the square root. Median observed draw counts fell to
41% for bids and 54% for cards with almost unchanged tree visits.
Actions changed in 3 bids and 19 plays. On separate 60-second bid and
10-second card rechecks, the change in estimated value was −0.25
[−0.62, +0.01] for bids and +0.15 [−0.15, +0.49] for cards. Evaluate
the initial all-bid sweep so both choices always have estimates. These
are noisy comparisons with the original search. Keep the existing split.

### Possible later extension to relative ranks

[Haglund's bridge search notes](https://privat.bahnhof.se/wb758135/bridge/Alg-dds_x.pdf#page=14)
suggest using rank order among remaining cards. A separate Rust probe
tested bridging gaps occupied only by cards from completed tricks. Preserve
public cards, suit boundaries and the whole live trick. A card already on
the table can still distinguish two plays. On 1,024 separate ordinary
self-play deals with the 2,300,032 network, 30,280 nonforced card decisions
gave the following counts.

| Tricks | Legal cards | Consecutive representatives | Relative representatives | Additional forced choices |
|---|---:|---:|---:|---:|
| 1–4 | 69,568 | 55,405 | 54,254 | 78 |
| 5–8 | 51,817 | 43,542 | 39,724 | 330 |
| 9–13 | 25,851 | 23,454 | 20,009 | 1,004 |

The bit mask agreed with an independent scan on every recorded position.
Discarding live trick cards would have changed the groups in 2,283 cases.
The mask took 2.8 times as long as strict adjacency in 17 alternating
microbenchmark pairs. It removed 6.9% of the remaining representatives.
Measure end-to-end search before adopting this idea. The rated match uses
strict adjacency only.

### Relative ranks inside the Rust search

**Current reference.** API 14 builds marked `completed_tricks_v1` use the
completed-trick rule throughout Rust A. The aim is consistent estimates
for interchangeable choices and no systematic lowest-card tell on public
bot plays. The change also affects the sampled trajectories and allocation
of work. The historical match below and earlier strict-adjacency comparisons
do not establish a strength gain for this policy.

Two isolated builds based on `2f7e573` tested the idea above against strict
adjacency. Shifting the private legal cards up one rank and adding the mask
of completed cards propagates carries through spent ranks. Clear aces in
both operands first to prevent carries across suits. Keep exposed cards
distinct and exclude the current trick from the spent mask. The carry
version matched the scan on all 30,280 positions.

One build updated the mask after every simulated trick. The other reused
the same mask during each inner search and updated it at outer trick
boundaries. Each used a separate set of 96 ordinary opening bids and 144
card positions from the 2,500,032 network at 192 bid and 48 card trials.
Sample the first decision with at least three legal cards from the start
and after 16 and 32 cards. The card samples span 70 and 65 deals
respectively. Seed ranges start at 2^54 plus 3,110,000 and 3,510,000.

Each single-threaded comparison ran twice in opposite orders, with
identical results within each build. Use eight draws plus eight confirmation
draws per auction and 24 draws per play, stopping when contraction leaves
one choice. Percentages compare total elapsed time to each build's own
control. Intervals resample whole deals 4,000 times at 97.5% coverage.

| Update mask | Bidding | All cards | Early | Middle | Late |
|---|---:|---:|---:|---:|---:|
| Every trick | +4.48% [+2.05, +6.94] | −2.50% [−4.83, −0.20] | +1.98% | −9.56% | −17.01% |
| Outer tricks | +4.24% [+2.43, +6.09] | −4.86% [−7.49, −2.34] | +0.87% | −12.84% | −22.35% |

Both variants cut card tree visits by about 10% and slowed down bidding.
They changed 99 and 97 of 144 card choices, including changes within
equivalent groups. Neither enters the rated build. A follow-up could
specialize the early search to avoid the mask cost and switch only when
enough ranks have disappeared, including inside bid rollouts. Use new
deals and measure total bid time before considering a strength test.

### Relative ranks on later decisions only

One final isolated probe kept strict adjacency in the inner tree. From
the fifth trick, refresh the spent-card mask on outer trick boundaries
and use it to group each simulated actor's candidates, including during
bidding. At the table exclude the whole live trick. On 144 opening bids
and 216 plays from 97 deals at 2^54 + 4,210,000, total time changed
+4.92% [+3.10, +6.81] for bids and −3.67% [−6.19, −1.09] on cards. The
budget and paired resampling method follow the two earlier probes. Mid
and late plays saved 11.39% and 21.74%, respectively. The bid penalty
persisted. Drop this variant.

### Selecting an unexplored card with BMI2

In a new branch, the tree selects a cyclic offset within the legal
unexplored cards. The portable loop clears each lower set bit in turn.
On x86-64 with BMI2, [Rust's bit deposit instruction](https://doc.rust-lang.org/stable/core/arch/x86_64/fn._pdep_u64.html)
places a single bit directly at the required offset in the mask.
Test every nonempty 13-bit pattern in the highest suit and spread
across the deck, checking each offset against ordinary card iteration.

Isolated release builds based on `876f251` on an Intel Core i9-9880H
used a single thread on 128 opening bids and 192 plays from 89 deals.
The set starts at 2^54 + 5,010,000. With strict contraction enabled,
compiling for the host CPU reduced bid and card times by 6.36% and
5.90%. Bit deposit saved another 16.66% on each within rounding.
Keep the distributed build portable and check the CPU at runtime.

Confirm on fresh positions starting at 2^54 + 5,410,000 with the
2,700,032 checkpoint supplying the histories. Use ordinary release
builds, alternating the order and reversing it for the second run.
Compare eight bidding draws and eight confirmations or up to 24 draws
per play. Assign odd seeds to A and even seeds to strict contraction.
All 480 choices, point estimates, sample counts, full trial counts and
tree visit totals matched in each pair. The 97.5% intervals resample
complete deals 4,000 times.

| Build | Opening bid time | Card time |
|---|---:|---:|
| A, 100 bids and 144 plays | −12.27% [−14.18, −10.29] | −12.14% [−13.87, −10.25] |
| Strict contraction, 92 bids and 144 plays | −11.12% [−12.88, −9.29] | −9.19% [−10.71, −7.48] |
| Combined | −11.76% [−13.13, −10.37] | −11.00% [−12.31, −9.63] |

The combined card set covered 132 deals. Speed depends on the processor.
These measurements establish a local fixed-work saving. Future clocked
matches should keep the reference binary fixed and tag the optimized
binary separately. There is no rating adjustment for throughput.

### Stratifying legal deals by completion count

The ordinary sampler already draws a pattern with nine legal completions
nine times as often as one with a single completion. Weighting it again
by that count would give it 81 times the influence. Order within a seat's
hand carries no extra evidence. Instead, test whether spreading a limited
number of draws over the legal deals stabilizes the choice.

For each outer draw, Rust converts an integer index into a partition of
cards. Branches occupy space proportional to their exact completion
counts, including void constraints. In each block of 256 draws, sample
one point per equal-probability interval. Visit intervals in bit-reversed
order with a fresh random XOR shift. Each slot has a uniform marginal
distribution even if a clock stops the block early. The bid shortlist
starts a fresh block. Correlation between draws means that effective
sample counts based on auction weights alone do not measure the change
in precision. Compare decisions over independent positions.

**Fixed work, 28 December 2026.** First 150 development positions of
library `bec929d7473b`, native build `0ecd19e50d4f`. Use search seed
`(49 << 56) + case_id`, one thread, randomized player order, up to 16
draws per auction decision and 24 per card. The same 60 s bid or 10 s
card review values both choices. Positive gaps favor stratification.
Intervals are approximate 95% intervals over deals. The mix includes
constructed cases and is unsuitable for estimating table frequencies.

| Decision | Rank grouping | Changed | Mean points gained [95%] | Elapsed change |
|---|---|---:|---:|---:|
| Bid | Off | 8/45 | −0.15 [−0.47, +0.17] | −2.25% |
| Bid | On | 5/45 | −0.02 [−0.16, +0.12] | +0.14% |
| Unjoined Vraag | Off | 0/9 | 0.00 | +0.67% |
| Unjoined Vraag | On | 0/9 | 0.00 | +2.38% |
| Card | Off | 40/96 | +0.21 [−0.33, +0.76] | +4.34% |
| Card | On | 36/96 | +0.13 [−0.35, +0.61] | −0.60% |

Elapsed times include competing machine load. The card result depends
on one open Miserie deal in each comparison. Removing case 109 without
grouping gives −0.05 per card. Removing case 25 with grouping gives
−0.10. Two fresh 10 s reviews still valued those changes at +22.74 and
+23.58 for case 109, +22.11 and +20.67 for case 25. But on three fresh
1 s searches per player, all four players avoided the expensive mistakes
on both deals and case 10, where stratification originally hurt. These
selected repeats diagnose sensitivity to work limits. They do not
establish a gain. Keep the live player unchanged and compare all four
players under equal 15 s bid and 1 s card clocks.

### Opponent inference from the public record

**Hypothesis.** A bid can predict card ownership even after another
contract wins. An earlier card play can also make some remaining holdings
less likely. The primary test is realized seat points and board wins in a
duplicate tournament. A reviewer that samples uniformly in play can share
the control's bias, so reviewer agreement alone cannot settle this question.

The candidate `inference` adds soft weights to the existing legal sampler.
The `uniform` control uses the same clocks, auction, legal constraints, tree,
action order, pruning and scoring, with all compatible deals weighted equally.
The existing `rust_a` has a third policy. It discounts implausible bids with
four-draw private searches while bidding and uses equal weights in play.
This remains the live default. Keep the two comparisons distinct.

**Fit.** The offline Rust generator plays 8,192 fresh deals using the native
private policy, starting at seed `57 << 56`. It recorded 209,212 choices.
There is no network training. Each rank's frequency in a bidder's hand
is compared with its frequency when that bid was available. Distinguish
the proposed trump suit, opening passes, passes on a Vraag and later
passes. For play, compare selected ranks with uniform legal choices in
the same position, splitting by side, lead vs response and whether
declarers score individually. The historical fitter is retired.
Use the archived choices from that run and the exact code below for a
byte comparison. Current teacher runs need not reproduce that input.
Define any new action groups or features once in Rust.

Set `CHOICES` to the absolute path of the original synthetic choices file.
Run from the repository root with the archived revision available locally.
The output stays in a new temporary directory.

```sh
(
  set -eu
  : "${CHOICES:?set CHOICES to the archived choices file}"
  pin=d871221ee2ff131652a3a03b2f8fc02acccf6fe3379dd83ef7eb34d76c4992ad
  work=$(mktemp -d)
  git archive "$pin" experiments/__init__.py experiments/fit_beliefs.py | tar -x -C "$work"
  test "$(shasum -a 256 < "$CHOICES" | cut -d' ' -f1)" = 1cd1ba094789f9a686edbaecc18d84207d89f6fb8f3c8fc9604df803151838fc
  python=$(uv run --no-sync python -c 'import sys; print(sys.executable)')
  (cd "$work" && "$python" -B -m experiments.fit_beliefs "$CHOICES") > "$work/ratios.rs"
  test "$(shasum -a 256 < "$work/ratios.rs" | cut -d' ' -f1)" = 2f3823ece741e18eccc070444f8e6c4e2ffd3e08b8ba59ee284df5720eeeb5bc
  cmp "$work/ratios.rs" rust/src/likelihoods.rs
)
```

**Limitations.** The teacher uses bounded private search. It produced no
closed Miserie, Abondance 11 or 12, Solo or Solo slim choices. Those rows
borrow half the log ratios of open Miserie or Abondance 9 respectively.
This is a provisional approximation. The fit has no human labels.
Frequent ranks and repeated observations are correlated. The model
shrinks sparse counts toward zero and halves the combined log evidence.
It can never make a legal deal impossible. This compact statistical model
approximates action likelihoods. It does not encode every hand interaction.

**Original test plan.** Use 102 new boards with four balanced rotations per board,
15 s per bid and 1 s per card, two seats per player. Compare inference
against uniform, then against the unchanged live player on fresh boards.
Report points per seat, W/D/L, paired board Elo and intervals over whole
boards. The first comparison is unlinked until a participant faces an
anchored engine. Require at least 30 decisive boards, positive lower
95% bounds for both point gap and board Elo, and independent confirmation
against the live reference before promotion. Inspect unjoined Vraag,
overcalls and high-stakes errors separately. Do not tune on rating games.

## Time spent on trailing options

The [timing experiment](EVALUATION.md#time-per-bid-or-card) used Rust
`65b41db`, library `bec929d7473b` and the reference search. The hypothesis
was that search continues long after poor options have fallen behind.
Rows 0–24 of the development library give one case per scenario, including
constructed cases. Each run used one worker. The machine was also running
benchmarks. Streams were the case ID plus the listed seed times 2⁵⁶.

| Phase and clock | Cases | Seed | Elapsed | After flag, 30 effective deals | After flag, 120 effective deals |
| --- | --- | --- | ---: | ---: | ---: |
| Auction, 15 s | 8 | 45 | 119.85 s | 54.6% | 27.0% |
| Unjoined Vraag, 15 s | 1 | 45 | 14.98 s | 88.8% | 69.8% |
| Card, 1 s | 16 | 45 | 15.74 s | 0.7% | 0.0% |
| Auction, 60 s | 11 twice and 6 once | 44 for 11, 46 for both | 179.88 s | 53.7% | 40.6% |
| Card, 10 s | 0, 3, 7, 8, 19 | 44 for 0, 46 for the others | 49.93 s | 0.0% | 0.0% |

These shares divide summed time after the first flag by total elapsed
time. The 120-deal column repeats the calculation on the same recorded
checkpoints with a stricter minimum. Neither diagnostic changes play.
At 30 effective deals, none of the flagged actions became the final
choice or the winner of the independent 60 s / 10 s library review
(`b4e0113a1605`). Review shares the same general search biases.
The sample is too small to estimate a reliable false elimination rate.

- **Opening, case 11.** Both minute-long runs chose Vraag. Pass took
  about 23.5 seconds and Vraag about 10.8. The first run rechecked
  Piccolo and Abondance 9 in hearts for another 3.65 and 1.93 seconds
  despite initial estimates of −8.42 and −14.91 points. All Solo
  suits combined cost less than one second.
- **Joining, case 6.** Pass won both clocks. After about six seconds,
  all 26 competing bids were flagged at the longer clock. Meegaan,
  Piccolo and Abondance 9 in hearts still received 26.65 seconds of
  fresh work combined. Their final estimates were −7.48, −8.12 and
  −14.96 against −0.34 for Pass.
- **Piccolo, case 0.** The 11 legal cards took 0.82 to 1.00 seconds
  each at the longer clock. None clearly separated. The choice moved
  from ♠5 to ♦3. Independent review preferred ♦2 by 0.05 over ♦3.
  Equal spending can be reasonable when the options remain close.

Prioritize a variable-size auction shortlist with an independent check
for borderline bids and Pass. Compare lost seat points on fresh decisions
and duplicate boards before promotion. Measure actual savings because
shared simulations and different search depths change cost after pruning.
Leave live card elimination unchanged until broader evidence supports it.

## Following suit as evidence

**Plan from 00143d0, 28 December 2026.** Compare an opt-in `follow_count`
policy with `inference` on development deals. Keep the same auction model.
Replace pairwise card preferences with a tempered likelihood based on the
number of ways to follow suit. Apply it to the real prefix and update it
after each simulated public play, including in bid continuations. Hypothesis:
later private searches should price replies better when the preceding
players' choice sets are informative. An earlier isolated trial on recorded
prefixes improved reconstruction but gave inconclusive reviewer scores.

Check incremental weights against independent reconstruction and check
that changing hidden opponents cannot affect fixed-work results. Compare
paired decisions on development IDs 1000–1099, with 16 draws, seed
`(59 << 56) + id` and one worker. Use existing 60 s / 10 s review labels
and separate ordinary from constructed positions. Report the risk of
concentrated weights. Reserve timed matches for the benchmark queue.

### What the engine actually uses

At the handoff `00143d0` (API 14), Rust A is still the reference.
The following distinctions matter when diagnosing an optimistic bid.

| Layer | Information and limits |
|---|---|
| Outer deal | `DealSampler` counts compatible completions, including original ace ownership, forced openings and known voids. All actions share the draw. Only real plays and exchanges change it. |
| Rust A bidding | At the root, discount each other seat's past actions by clipped regret from four private draws per action, then take the geometric mean. This does **not** condition the responding bidders or play on voluntary bids. An action can still affect legality and resolution. |
| Auction replies | A bidder prices most contracts as standing. The extra Vraag layer allows joins and a private opt-out. Its nested invitations use uniform private redraws even in the inference policy. Provisional closed Miserie in `Trials::points` omits the exchange. The actual simulated contract includes it. |
| Rust A play | Uniform compatible worlds. The manual bridge validates bid fields but assigns no likelihood. Open declarers become public before the first lead. Hindsight fixes the outer deal separately. |
| Inference | Replaces the root bid-regret weight with frozen rank factors, retains overcalls and updates them on simulated bids and acceptance. Reweights private replies and later card draws. Pairwise card evidence is frozen at the real prefix. Subsequent public ownership and voids still update. |
| Private tree | At each nonforced outer play, redraw from the acting hand and public observations. Force each legal card on common draws. Deeper UCT edges share statistics by public path and use current legal masks. The leaf backup is unweighted within the tree. The actor weights the resulting action returns across draws. A new edge's expansion order cannot learn a defensive reply on its first visit. |

The full-depth tree operates inside one actor's hypothetical worlds. Its
statistics can reflect that observer's hand. This approximation differs from
giving every node its own independent information set. The outer player
never receives a private draw in place of its original cards. The distinction
matters for interpreting [information-set search](https://eprints.whiterose.ac.uk/id/eprint/75048/1/CowlingPowleyWhitehouse2012.pdf).
The timed controller uses 4–32 private draws. A fixed 16-draw auction uses
eight initial sweeps at effort four and eight fresh confirmations at eight.
A 16-draw card search uses effort four throughout. Neither reproduces a
minute-long bid or a ten-second card decision.

### Which evidence warrants another experiment?

1. **Follow-suit counts** have the best direct evidence on a measurable
   modelling error and modest implementation cost. Compare against
   inference to isolate card evidence and against A for practical relevance.
   The change affects bid simulations even with no previous cards.
2. **Private reply quality** has potentially high value and higher cost.
   Test whether sparse trees miss replies that can immediately guarantee
   the maximum seat payout. Prove the bound from public facts and that
   actor's legal actions. Check low-effort choices against exhaustive
   small endings, then vary actor effort with fixed outer draws. Separately
   compare the same closed Miserie bids with and without a private exchange
   in the provisional valuation. Include declined and displaced bids.
3. **Variable bid confirmation** has moderate expected value and cost.
   Test a single prescheduled cut on paired draws, retaining Pass and
   borderline alternatives for independent confirmation. Count actual
   continuations saved after cache reuse. Use an all-action shadow run to
   count false exclusions and lost points. [Sequential halving](https://proceedings.mlr.press/v28/karnin13.pdf)
   motivates staged allocation. Unequal action costs, dependent draws and
   changing effort preclude importing its guarantees. The retired v2
   dropped many bids, yet on 415 common auction prefixes its 4% disagreement
   was close to within-version variation. It also spent less time on cards.
   The combined trial cannot identify which change helped or hurt.

### Frozen evidence before the new screen

Read-only artifacts below are relative to the original checkout's
`tournament_results/`. No rating hand was used to fit or test the candidate.

- Both `reopen-league/inference-*` builds pin `13684a89`, binary
  `75873d2f3d9d`, four workers, four rotations, 15 s bids and 1 s cards.
  These precede shared transition and search changes. The first 102 boards
  (31040000–31040101) against uniform finished 15/73/14, −0.18 points per
  seat [−0.79, +0.40], direct ΔElo +3.37 [−33.84, +40.66]. Only 29 boards
  were decisive. Inference totaled −72 points, including −68 on 31040073.
  Twice it overcalled Troel with open Miserie for −42 each. The independent
  60 s private recheck preferred Pass by 4.37. The direct Rust A match is
  separate and still running. At 14 complete boards through 31050013 it
  was 3/8/3, +0.68 [−1.71, +3.46], ΔElo 0 [−120.41, +120.41]. These snapshots
  use the league's whole-board bootstrap and cannot nominate a player.
- On the same completed uniform match, inference recorded 440,158 bid
  draws including confirmations vs 458,251, and 12,710,239 card draws vs
  12,915,515. Late decisions dominate card counts. Replay of the six-field
  traces through `position_view` verified actor and legal menu at each step.
  At matched prefixes the two players had disjoint choices on 7/449 bids,
  0/56 solo decisions and 93/175 plays. At 36 of those card positions
  at least one player also varied within its own rotations.
- For each common action at the same seed, seat and prefix, average each
  player's forecasts, then compare each to the pooled realized seat mean
  for that action. Average absolute errors within each board first. For
  82 matched cards on 37 boards, inference minus uniform was −0.30 points
  [−0.53, −0.08]. Across 443 matched bids on 102 boards it was −0.02
  [−0.07, +0.04]. This exploratory subset favors agreements and the later
  continuations differ. The old traces lack positive-payoff probabilities.
- For **selected bids**, including possible overcalls, inference's 11 closed
  Miseries on six boards forecast +10.12 personal points and settled −1.91.
  Uniform's 16 on nine boards forecast +6.78 and settled −2.63. Piccolo
  was +1.98 vs +0.31 for inference (16 bids, eight boards) and +1.84 vs
  −6.84 for uniform (19 bids, 13 boards). Abondance 9 covered only two
  boards. Neither Solo was played. These are unconditional forecasts for
  selected actions. The older [fixed-action repeats](FORECAST_AUDIT.md)
  implicate noisy maxima, while the [fixed-deal examples](RARE_CONTRACTS.md)
  also show continuation errors. Actual outcomes alone cannot separate
  these from unseen holdings or prove the discrepancy persists at 60/10 s.
- In the previous league block (`d6027fca` search), v2 and consecutive
  ranks remain inconclusive. The frozen 2,100,032-deal network lost
  13/42/47, −1.62 [−2.40, −0.90] against A. Training remains paused.
  Both 2,000-case development runs in `positions-001` finished. On the first
  1,280 available development reviews, grouped (`afdd9cc52b09`) minus
  full (`b4e0113a1605`, also the reviewer) was +0.007 [−0.032, +0.052]
  across 374 bids, zero across 48 solo decisions and −0.021 [−0.049, +0.005]
  across 858 plays. Review and confirmation are separate. The 150-position
  timed stratification screen (`0ecd19e50d4f`, `positions-stratified`)
  also failed to separate the players. Ungrouped gains were −0.01
  [−0.05, +0.03] per bid and +0.06 [−0.08, +0.20] per play. No speed or
  promotion claim follows from these different builds.

### Choice likelihood and effective draws

[Policy-based inference in Skat](https://arxiv.org/abs/1905.10911)
scores worlds by the likelihood of the observed actions. For a minimal
model, give each legal card equal probability **only when explaining a
past observation**. The actor still chooses by searched personal points.
On a lead or a discard the number of legal cards is the known hand size,
so that factor cancels. On a follow it is the suit length at that instant.
If a player has two hearts left and later played one more heart after
the follow in question, they had four choices then. Multiply the deal's
bid weight by 1/√4. This tempering limits concentration. A singleton
follow has factor one. Exclude the current observer's own actions.

The original `position-build/choice-set.XwAInM` probe at `e85a392`
used 128 separate development deals from `61 << 56` played at 15/1 s.
For each active position it compared the actual world with 127 compatible
draws. The table gives mean gain in log probability of the actual world
against pairwise inference in nats, with approximate 95% half widths across
deals. The rank model normalizes fitted preferences over the whole legal
menu. Both alternatives use half-strength log evidence.

| Tricks | Deals | Count vs pairwise | Rank vs pairwise | Rank vs count | Effective draws, pairwise / count / rank |
|---|---:|---:|---:|---:|---:|
| 2 | 65 | +0.096 ±0.073 | +0.099 ±0.075 | +0.002 ±0.024 | 110 / 101 / 100 |
| 6 | 63 | +0.179 ±0.107 | +0.213 ±0.103 | +0.034 ±0.036 | 118 / 101 / 98 |
| 9 | 57 | +0.140 ±0.089 | +0.150 ±0.085 | +0.010 ±0.039 | 123 / 109 / 106 |

The extra benefit from rank preferences is uncertain. Full-strength ranks
left only 61 effective draws at trick six. Use the cheaper tempered count
first. These diagnostics measure reconstruction on surviving deals, with
no access to future actions at search time.

The saved `position-build/suit-clock.EMoQhM/data.tsv` has 512 searches,
128 positions × two streams × two policies at 1 s. The report still
asserted 288 distinct IDs from the earlier fixed-work probe, leaving an
empty log. Recalculation verified complete pairs, unique development
positions and no overlap with the 288. Compare the 10 s review values,
averaging both streams within each position before 3,000 bootstrap
resamples (seed 216541). Counts changed 76/256 choices for −0.009 points
[−0.061, +0.030]. On repeat, pairwise itself changed 55/128 and counts
49/128. This earlier probe used the real prefix only.

### Online follow counts on development positions

The new policy also updates observations on each simulated trajectory.
A mask per seat and suit stores which plays followed suit. Shifting that
mask on every play of the suit preserves the number of later cards to
restore. Only the sampled remaining hand supplies the missing length.
Each trajectory starts from its own copy, leaving the root weights fixed.
Bid factors, legal sampler, settlement, UCT and clocks remain as in
`inference`. Inner UCT paths do not resample or reweight at each edge.

The local extension SHA-256 starts with `88f0b2c2f5e8`. At the fixed
settings above, Rust A and inference each reproduced their pre-change
choice, value, positive probability and work counts on all 100 positions.
The three players each completed 1,600 sweeps and 12,120 action evaluations.
For 29 bids the new policy visited 66.33M tree positions vs 65.67M for
inference and 56.99M for A. For 66 card decisions the counts were 40.12M,
40.14M and 40.48M. Concurrent jobs preclude a throughput comparison.

| Phase | Changes vs inference / A | Review gain vs inference [95%] | Review gain vs A [95%] |
|---|---:|---:|---:|
| Bid | 3 / 7 | +0.085 [−0.451, +0.750] | +0.137 [−0.393, +0.869] |
| Unjoined Vraag | 0 / 0 | All five declined | All five declined |
| Play | 24 / 27 | +0.264 [−0.073, +0.848] | +0.022 [−0.091, +0.140] |

Use the same bootstrap as above on paired differences from the frozen
`b4e0113a1605` reviews of library `bec929d7473b`. Relative to inference,
ordinary bids (10) averaged −0.50, constructed bids (19) +0.39, ordinary
plays (38) +0.47 and constructed plays (28) −0.01. The reviewer shares
A's model. Neither forecast stability nor reviewer agreement establishes
strength.

Four diagnostic repeats on each of three selected cases used 48 draws
and seeds `(60 << 56) + 10000 * repeat + id`, repeat 1–4.

- **1069, open Miserie.** The declarer leads before any card evidence.
  Inference chose ♦4, the new policy ♠6. The review priced these at
  −20.37 and −1.98. Only simulated follow evidence can separate these
  policies at this prefix. Excluding the case changes the play gain vs
  inference to −0.015. Neither policy chose ♦4 again.
- **1026, after Vraag.** The candidate chose Piccolo at +0.18 against
  Pass at −0.18 on eight confirmation draws. The 617-draw review put
  Piccolo 4.36 below Pass. Both policies passed on three repeats and
  chose Piccolo on the fourth.
- **1033, opener.** The initial change from Piccolo to Vraag gained
  7.48 reviewer points. Both versions chose Vraag three times and
  passed once on fresh draws. The initial advantage did not persist.

A second fixed-work check on all 66 plays used 32 outer draws and a new
stream, `(62 << 56) + id`. The two policies disagreed 23 times. The
review difference vs inference reversed to −0.040 [−0.216, +0.085].
Each policy changed 31 of its earlier choices. The mean effective number
of outer draws fell from 29.22 to 26.51. The smallest candidate value was
10.10 on case 1049, where both still chose ♠J. The comparison changes
both seed and work, so it cannot isolate the effect of more draws.

**Decision.** Keep Rust A. Keep `follow_count` opt-in for fixed-work
diagnosis. No timed nomination, Elo or holdout use.

The one-board integration smoke test used only Rust A, seed 20261227.
The first attempt expired during rotation two under concurrent load. A
fresh run at the same 75/100/125/150 ms clocks and 6× bid budgets completed
all rotations. Three played Piccolo, one joined Vraag. In game one the
100 ms player forecast +15 when discarding ♥9 on the opening club and
settled −15. Even extreme estimates can occur at tiny sample counts.
These four copies of one hand provide no strength evidence.

### Separating earlier observations from simulated plays

A temporary instrumented build of `2976a50` repeated the 66 development
plays with the same 16 outer deals for all three policies at each private
effort. Use two streams, `(s << 56) + id` for s = 59 and 63. Force
`Evidence::choose` to take either four or 32 private draws. In the
prefix-only control, pass `None` as the lead when recording a simulated
card in the follow mask. This still restores later plays of that suit
when evaluating earlier evidence. Legality, voids and public hands update
normally. The other policies reproduced every original non-time result
at four draws on stream 59. No extra production mode is required.

Average the two review differences within each position before using
the same paired bootstrap. Changes count both streams, 132 decisions.
For private effective draws use (Σw)²/Σw² across samples at each nonforced
choice, then average within the root position before averaging positions.
Three positions never needed a private choice. Different trajectories
can expose different actors and hands, so this measures concentration
encountered by the policy.

| Private draws | Comparison | Changes | Review gain [95%] |
|---:|---|---:|---:|
| 4 | Prefix vs inference | 26 | −0.017 [−0.064, +0.018] |
| 4 | Online vs inference | 48 | −0.049 [−0.147, +0.029] |
| 4 | Online vs prefix | 37 | −0.032 [−0.135, +0.060] |
| 32 | Prefix vs inference | 29 | −0.002 [−0.036, +0.034] |
| 32 | Online vs inference | 44 | −0.008 [−0.059, +0.036] |
| 32 | Online vs prefix | 40 | −0.006 [−0.062, +0.039] |

At the cap, mean effective private draws were 30.26 for inference,
28.82 for prefix counts and 27.42 online. The online version fell below
16 effective draws on about 1% of private choices. Increasing effort
eightfold on identical deals gained +0.101 [−0.051, +0.348] for inference
and +0.143 [−0.023, +0.430] online against review. This holds outer work
constant, so it cannot establish the best use of a clock.

Case 1069 reversed on the second stream. With four draws the online
policy led ♣9 against ♥7 for −22.71 reviewer points. The two streams
gave +5.41 and −7.57 with 32 private draws. A single high-stakes lead can
dominate either direction. The two streams reuse the same 66 positions
and include the original screen. Treat these intervals as exploratory.

**Decision after the repeat.** Neither earlier observations alone nor
simulated updates earned a timed match. Retain the opt-in policy as a
control for hidden-hand reconstruction. Move the next fixed-work check
to private reply quality, starting with provable payouts in small endings.

### Measurement handoff

For the proposed opt-in counters, accumulate locally inside each
`Budget::batch` worker and return work separately from the optional
completed row. Count an attempt at entry, a completion only after a
whole sweep, and charge work on a discarded row to interrupted work.
Count trajectory starts after the auction cache lookup, hits on its
reuse branch, actual private draws at successful return and forced turns
before private search. Separate invariant proofs from early settlement
inside a rollout. Keep counters outside the UCT edge loop and compare
fixed-work parity before measuring overhead. Existing visits include
interrupted work and cannot recover these counts. No telemetry or trace
schema changes are required for this policy.

## Explaining the frozen inference result

The [102-board audit](INFERENCE_AUDIT.md) replays the historical source
and separates observed settlement, reconstructed bids and new development
cases. Bid evidence improved hidden-hand reconstruction. Card evidence
added little, and non-unit constant weights changed 20 of 64 fresh choices
through numerical tie breaking. Neither the negative match result nor
the positive fixed-work estimate establishes a strength difference.
Keep Rust A. Test exact neutrality before evaluating another weighting
change. No new rating games or training.

## Exact neutrality under constant inference weights

**28 December 2026.** The [frozen audit](INFERENCE_AUDIT.md) found
private choices changing on integer payout ties when all likelihoods
were identical. Inference now divides likelihoods by the first completed
draw's likelihood within each comparison. One scale spans all actions
and batches, including the paired errors and effective sample counts.
Confirmation starts a separate comparison. Each simulated card chooser
starts with a fresh scale, including inside bid rollouts. Private bidders
already hold all draws. They use exact unit weights when all likelihoods
match, otherwise they keep their existing normalization.

This removes the common factor without a tolerance or a contract rule.
It keeps relative likelihoods up to floating-point rounding. With genuinely
different weights, summation order and scale can still affect close ties.
The first draw does not decide whether future observations are informative.
Simulated bids can create new evidence and `follow_count` updates after
voluntary follows. Neither case requires agreement with uniform. Rust A
continues to use its original auction regret weights.

### Fixed-work checks

Control was the `f1255ed` API 14 wheel, SHA-256
`3b4460a895eb11bb857b768516be076e697d2f87e57fb762b5f3efdef2e54d36`.
Rust source was unchanged up to base `345aec5`. The patched API 14 wheel
on CPython 3.11.14 macOS x86-64, rustc 1.101.0, had SHA-256
`989fe1020ff4a38b668a401c86037fb7f665b519addc3c3d7e6c488328d56d40`.
These identify local binaries. The historical API 11 binary and its audit
remain separate.

Use `position_case` from consecutive seeds starting at the deal tag
times 2⁵⁶. For `forced_open`, append the sole lead via `position_view`,
then keep the first replies with multiple legal cards. Search stream
equals the stream tag times 2⁵⁶ plus the zero-based eligible index.
Compare identical observations, fixed draws and one worker.

| Forced lead replies, 12 draws | Deal / stream tags | Choices differing from uniform, before → after | Visits differing, before → after |
|---|---|---:|---:|
| Original 64 | 87 / 88 | 20 → 0 | 64 → 0 |
| Fresh 96 | 103 / 104 | 34 → 0 | 96 → 0 |

All non-time fields matched uniform exactly after the change. The fourth
original position switched from ♦J to ♦10. Both methods now return +2
points, positive probability 8/12 and 781,656 visits. A native regression
also checks the full action vector and the contract continuation.

Take 96 `ordinary_play` cases (105 / 107) and 32 `ordinary_bid` cases
(106 / 108, auction phase only) with 16 fixed draws. Rust A and uniform
each reproduced every non-time field across all 128 decisions. Inference
and follow counts completed the same number of sweeps as before.

| Policy | Changed plays / bids | Play visits before → after | Bid visits before → after |
|---|---:|---:|---:|
| Rust A | 0 / 0 | 81,745,896 → 81,745,896 | 63,555,660 → 63,555,660 |
| Uniform | 0 / 0 | 81,745,896 → 81,745,896 | 59,598,976 → 59,598,976 |
| Inference | 5 / 0 | 81,720,900 → 81,746,124 | 76,012,668 → 75,870,300 |
| Follow count | 0 / 0 | 81,705,856 → 81,698,668 | 76,388,784 → 76,308,004 |

For the 96 card positions, the inference change averaged +0.03 points
[−0.04,+0.13] against a 48-draw all-action Rust A review (tag 109).
On the actual development deals it averaged −0.09 [−0.33,+0.07].
For this second diagnostic, after selection replay each distinct action
in a temporary `345aec5` Rust test. Complete the game through the native
table with `positions::choose`, grouping off, eight common streams per
case starting at 111 × 2⁵⁶ + 8 × index, skipping forced choices. Average
within case, then resample positions 2,000 times with seed 20261228.
Case 67, open Miserie, drove most of the difference. Review preferred
the new ♦5 over ♦7 by 3.5 points. Hindsight gave −42 vs −31.5.
Neither estimate measures equal-clock strength.

**Status.** Correctness fix for opt-in research policies only. No
promotion or timed nomination. No match or holdout case entered the test.

## Private replies with two cards left

**Hypothesis.** Four private draws may miss a guaranteed payout on a
reply as well as a lead. More generally, if each action's personal
settlement is fixed within each possible deal, we can compute its
uniform expected value exactly even when different deals pay different
amounts. This always applies to fourth hand on trick twelve. The three
other players each have one remaining card, so there are at most six
assignments and only forced moves after the current choice.

Test every unforced action on trick twelve of fresh development games.
Measure mistakes and points separately for guaranteed payouts and
deal-dependent expectations. Compare the number of compatible deals
with the private draw budget. Keep actual-deal checks separate and
resample by game. Require independent replication before recommending
implementation. An improvement to a simulated actor need not improve
the root player's decisions.

### What the acting player can prove

For each legal card and compatible deal, enumerate the minimum and
maximum personal payouts over **all** legal continuations. Keep three
questions separate.

1. Does one card guarantee the highest attainable payout across all
   compatible deals? This is a strong sufficient condition.
2. Does one card weakly dominate the other? In **each** deal, compare
   its minimum with the other card's maximum on that same deal. Require
   the minimum to be at least as high in every deal and exclude symmetric
   ties. Payoffs can vary between deals. This proof survives any
   reweighting of compatible deals.
3. Is every action's minimum equal to its maximum within each deal?
   If so, average across deals to obtain exact values under **uniform**
   sampling. Keep the sampled choice on an exact tie. Bid and card
   evidence may favour a different distribution.

The three sets overlap. Never add their gains. The second test is
particularly useful with common draws. When the second legal card
dominates, it can lose the sampled comparison only by tying and losing
the deterministic tie break. When the first dominates, the second
must never be selected. The Rust probe checks this on every trial.

### Two independent development blocks

Start at consecutive deal seeds from tag × 2⁵⁶. Keep the first 1,024
games reaching trick twelve per block. Use the ungrouped private
bidder and card player at their default eight draws, skipping forced
moves. Use the deal seed XOR ((tag + 1) × 2⁵⁶) for this trajectory.
Check all positions with two legal cards, including replies, using
eight matched streams at each effort. The original game continues
unchanged. No rated or holdout game enters this experiment.

| Observation | Tag 119 | Tag 123 |
|---|---:|---:|
| Unforced positions | 3,408 | 3,429 |
| Unique guaranteed maximum | 233 | 234 |
| One card weakly dominates | 509 | 463 |
| Both uniform values exact | 2,087 | 2,214 |
| Exact uniform preference excluding ties | 249 | 244 |
| Fourth-hand positions | 770 | 794 |
| Total compatible deals at fourth hand | 2,192 | 2,342 |

The table below gives missed choices across eight trials per position.
The first two columns of results count different proof criteria. The
last two give the hindsight gain from enforcing dominance alone.

| Private draws | Missed guarantee 119 / 123 | Missed dominance 119 / 123 | Gain 119 | Gain 123 |
|---|---:|---:|---:|---:|
| 4 | 94 / 71 | 361 / 259 | +0.0190 | +0.0295 |
| 8 | 34 / 21 | 149 / 101 | +0.0039 | +0.0093 |
| 16 | 9 / 3 | 47 / 38 | +0.0002 | 0 |
| 32 | 1 / 1 | 15 / 9 | 0 | 0 |

For hindsight, compare both cards on the original development deal
using 16 common bounded continuations after selection. Average the eight
search trials within position, then sum the local acting players' gains
within each game. These are **isolated decisions**, potentially from
opposing seats on the same trick. They do not form one playable
trajectory or measure points per seat. Resample whole games 2,000 times
with seed 20261228. At four draws the 95% intervals are approximately
[+0.008,+0.034] and [+0.008,+0.064]. In tag 123, Piccolo game 80
contributed 14.06 of 30.25 total points. The estimate is sensitive to
rare, high-value choices.

Enforcing exact uniform preferences instead gave estimated uniform
gains of +0.0182 and +0.0253 per game at four draws. Hindsight gave
−0.0004 and +0.0122. On tag 119 game 853 the second card in third hand
was worth +1.67 more points across six compatible deals in Piccolo.
It paid ten fewer points on the actual deal. A single observed outcome
cannot establish that the choice based on the actor's information was
wrong.

### Is a bounded proof worthwhile?

Each private draw evaluates **both** legal cards on the same deal.
With `D` draws that is `2 × D` paths per decision. With `N` compatible
deals and `r` players still to act on this trick, exhaustive evaluation
takes at most `N × 2ʳ` paths **per card**. The last trick is forced.
The cutoff `2 × N × 2ʳ ≤ 2 × D` cancels the same factor of two on both
sides. In third hand with two deals, four draws cover up to eight
terminal paths across both cards. Three deals would require a budget
of twelve paths to meet the bound. Count an admitted decision once.

At four draws this conservative rule admitted 876 and 881 positions.
Across both cards the upper bounds summed to 4,428 and 4,540 paths
respectively, compared with 7,008 and 7,048 ordinary sampled paths
for one trial per position. It corrected only 18 and 11 of the
dominance misses, recovering 2.25 and 2.875 points across the two
respective 1,024-game blocks. A path count omits the cost of building
the sampler, checking the bound and falling back on unresolved positions.
Fourth hand alone averaged fewer than three assignments, so direct
evaluation there could save repeated work at higher effort. This is
a work estimate without a throughput measurement.

**Decision.** Keep Rust A and its effort schedule. Doubling effort
everywhere is difficult to justify from these small local gains. The
next useful check is the share of total work spent on forced final
tricks inside private trees, including bid rollouts. A policy-preserving
shortcut there would avoid changing how later actors choose. No timing
request or promotion.

### Reproduce the private reply checks

Run from the repository root with Git history through `785ea8c`.
The archive uses PyO3 0.23.5. Select an isolated CPython 3.11 interpreter
independently of the app environment. No third-party Python packages
are required for this audit.

```sh
uv run --isolated --no-project --python 3.11 python -m experiments.endgame_audit
```

The [runner](https://github.com/Peiffap/wiezen/blob/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments/endgame_audit.py)
adds the [Rust test](https://github.com/Peiffap/wiezen/blob/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments/endgame_probe.rs) to a temporary
archive of that revision, with one build job and one test thread.
It prints the source revision, probe hash and local test executable
hash separately. It does not import the installed extension. On macOS
x86-64 the first verification run used test executable SHA-256
`74b639c307a138034583588984dcfd3f3e3f9c14fd858ddfd0d724beacdb9936`.
Build paths and toolchains can affect binary identity.

For zero-based eligible game index `n` and order `s` within the trick,
the decision seeds start at `((tag + 2) << 56) + 32*n + 8*s`.
Hindsight seeds start at `((tag + 3) << 56) + 64*n + 16*s`.
The engine enumerates feasible allocations from observed plays,
public cards, voids, declarations, exchanges and the acting hand.
Only the separate hindsight replay uses the actual other hands.

## Observed follows after the neutrality fix

**Plan from 0386e02.** The earlier three-way comparison on 66 library
positions predates exact neutral weighting. Repeat on two disjoint
blocks of 64 fresh ordinary development deals, one uniformly selected
nonforced play per game. Keep pairwise inference, observed follow counts
only, and counts updated during play on identical observations. Use
16 outer draws, four draws per private choice and two independent
matched streams. Compare all actions against one separate 48-draw
Rust A review. Also check hidden-hand reconstruction and, separately,
the selected moves' hindsight payouts. Average streams within game
before resampling. Report repeat changes and concentration at both
levels. Keep all contracts and the original tempering. No clock runs.

### Isolating the public evidence

The [runner](https://github.com/Peiffap/wiezen/blob/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments/prefix_audit.py) builds a [test](https://github.com/Peiffap/wiezen/blob/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments/prefix_probe.rs)
in a temporary archive of `0386e02`. Run from the repository root with
that Git history, uv 0.14.0, Rust 1.101.0 and CPython 3.15.3 available.
No third-party Python packages or app installation are needed.

```sh
uv run --isolated --no-project --python 3.15.3 python -m experiments.prefix_audit
```

Use `--rows` with a fresh path for individual decisions. The probe changes
no installed player. A private choice sees only the acting hand and public
facts. Each continuation keeps its sampled outer deal. All three policies
keep the same bid model, legal sampler and settlement.

- **Inference** uses the existing pairwise rank evidence from cards
  already seen at the table.
- **Prefix** replaces the pairwise factors with the existing tempered
  follow counts at the table. Passing no lead to the follow mask during
  simulation still shifts that seat's suit history on every play. This
  restores cards available on earlier follows without learning from a
  hypothetical follow. The actual lead still determines legality, voids
  and trick winners.
- **Online** uses the registered `follow_count` policy. A trajectory
  learns from simulated follows too. Its root weights are identical
  to Prefix. Neither method treats the current observer's own follows
  as evidence about opponents.

Take the first 64 successful `ordinary_play` cases starting at each
of tags 131 and 137 times 2⁵⁶. The generator samples one unforced play
from a completed trajectory without choosing by result. For tag `t`
and zero-based eligible index `i`, use `((t + j) << 56) + i` with
`j = 1, 2` for the two decision streams, 3 for all-action review and
5 for reconstruction. The latter compares the normalized log mass
assigned to the real deal among itself and 127 common legal completions.
For hindsight only, after selection, complete each distinct chosen play
on the generated deal with eight common streams starting at
`((t + 4) << 56) + 8*i`. Use the ungrouped private player, skipping
forced moves. Neither diagnostic supplies information to search.

All policies finish every action on every outer draw. Differences in
trajectories can change the number of unforced choices and tree visits.
The 48-draw reviewer increases outer diversity only. It still uses four
draws per private choice and shares Rust A's modelling assumptions.
Average the two paired changes within each deal before 2,000 whole-deal
bootstrap resamples with seed 20261228. The two streams share one review
and the same hindsight continuations.

### What changed after the fix?

**Counts improved reconstruction but did not establish a points gain.**
Against Inference, the count model gained +0.1043 nats per position
[+0.0410, +0.1702] in log mass assigned to the true completion. The
two blocks averaged +0.0980 and +0.1106. This is a relative score on
the 128-way diagnostic, shared by Prefix and Online at the root.

Each policy completed 4,096 outer sweeps and 20,352 root action evaluations.
Effective sample size (ESS) is (Σw)²/Σw². Root ESS averages all 256
searches. Private ESS averages nonforced choices within each deal across
the two streams, then the 125 deals with any private choices. The fraction
below two uses individual choices. Different actions can expose different
later information sets.

| Policy | Different on repeat / 128 | Root ESS / 16 (min) | Private ESS / 4 | Private ESS below 2 | Private choices | Tree visits |
|---|---:|---:|---:|---:|---:|---:|
| Inference | 54 | 15.083 (8.787) | 3.890 | 0.042% | 431,492 | 168,766,356 |
| Prefix | 68 | 13.746 (7.402) | 3.776 | 0.148% | 431,334 | 168,730,728 |
| Online | 73 | 13.746 (7.402) | 3.669 | 0.514% | 431,495 | 168,679,868 |

Relative to Inference, the repeat change rate rose by 10.9 percentage
points [+3.1, +18.8] for Prefix and 14.8 [+5.5, +23.4] for Online.
A lower ESS and more frequent changes are consistent with more variable
estimates. Neither establishes that the choices are worse. The difference
in repeat change rates between the count policies was +3.9 points
[−3.9, +11.7].

| Comparison | Changes / 256 | Deals differing in both streams | Review points per decision [95%] | Hindsight points per decision [95%] |
|---|---:|---:|---:|---:|
| Prefix − Inference | 74 | 15 | −0.017 [−0.110, +0.063] | +0.010 [−0.158, +0.177] |
| Online − Inference | 95 | 27 | +0.020 [−0.049, +0.094] | +0.132 [−0.022, +0.300] |
| Online − Prefix | 64 | 14 | +0.037 [−0.037, +0.136] | +0.122 [−0.029, +0.290] |

**Sensitivity.** The Prefix review difference against Inference was
+0.056 and −0.090 on the two streams. Splitting by block instead gave
−0.067 and +0.033. The following examples use zero-based block indices.
They remain in every primary estimate.

- **131/48, Vraag alone.** All three policies chose ♥K on one stream.
  On the other, only Prefix switched to ♥9. Review gave ♥9 −4.75 and
  ♥K +2.375. This one deal contributed −3.5625 points after averaging
  streams. Omitting it would move the overall mean from −0.017 to +0.011.
- **137/36, Piccolo.** On both streams Prefix picked ♠5 over Inference's
  ♥J, gaining 1.46 review points and 5 in hindsight. The latter exceeds
  the total Prefix hindsight advantage of 1.31 points across all deals.
- **Opening leads.** Prefix reproduced Inference's action vectors and
  visits on all five openings, both streams. These positions have no
  earlier plays. Only simulated updates can separate Online here.
  They contributed +4.00 of the +4.76 total Online review points over
  Prefix. On the other 123 deals the mean was +0.006 [−0.068, +0.099].
  At 131/5, open Miserie, Online changed the lead from ♥4 to ♣5 on one
  stream and ♥7 on the other. The review differences were +5.25 and
  −1.75. Hindsight differences were zero and +10.5.

Piccolo and open Miserie accounted for 36 of 128 positions and 15.875
of Online's 16.875 total hindsight points over Inference. The hindsight
gain changed from −0.014 to +0.277 between streams. An exploratory split
after 32 cards found only five of 34 positions with nonzero average
review differences for Prefix vs Inference. All five favoured Prefix.
This is too sparse to select a stage-dependent policy.

**Verification.** On macOS x86-64, CPython 3.15.3 and Rust 1.101.0,
the instrumented test executable SHA-256 was
`7c79dfa25e6c6d4395cd113b0072a7f62caad36ad5a8b9477792fc21345a8fb5`.
An unmodified API 14 build from the same source had extension SHA-256
`47a5bbb06f9cddcb3d088585d4a84a2f1237e5805f97ccc25cc72f0b4b707b4e`.
At indices 0 and 31 of each block, its Inference and Online choices,
visits, draws, action counts and selected-action review scores matched
the probe for both streams. These are local build identities.

**Decision.** Keep Rust A and leave the count policy opt-in. The
reconstruction improvement survived the new test. Neither restricting
evidence to earlier plays nor adding simulated updates gave reliable
point gains. No retuning, live change, timed nomination or holdout use.

## Distinguishing outer coverage from private reply noise

**Plan from 5982868.** Compare Rust A's 32 fixed sweeps at four private
draws with 16 sweeps at eight. Keep the actual bid shortlist and fresh
confirmation on half the sweeps, doubling private effort as usual. On
the first 32 ordinary auction decisions and 48 ordinary card decisions
from separate new deal ranges, use two independent outer streams with
two continuation streams each. Compare repeats holding deals and observed
bid weights fixed with repeats changing everything. Require identical
public views, actual work counts, and two independent all-action reviews
at 48 sweeps with twelve private draws. Cluster by deal. Check sensitivity
to the largest absolute effect and to retaining only cases within 20%
of wide search visits. Use no clocks, rated deals or live policy changes.

**Reproduce** from a checkout containing the pinned source commit with
Rust 1.101.0, uv 0.14.0 and CPython 3.15.3. Add `--rows NEW_FILE` for
the 640 paired search rows. The single-worker Rust test and counters
exist only in a temporary archive. No app build is needed.

```sh
uv run --isolated --no-project --python 3.15.3 python -m experiments.allocation_audit
```

The existing native position generator supplies one ordinary decision
per eligible development deal, skipping the separate choice to play
alone. Start deal seeds at `tag << 56` with tags 145 for bids and 151
for cards. For zero-based case n, search seeds are
`((tag + j) << 56) + n` with j = 1, 2. Reviews use j = 3, 4.
Only the harness sees the original deal seed. Both schedules and both
reviews use the same replayed observation. The search keeps the sampled
deal fixed while each future actor samples privately from their own
hand and the public evidence.

- **Wide** uses 32 sweeps at four private draws. **Deep** uses the
  first 16 of those sweeps at eight draws. For bids both spend half the
  sweeps screening all legal bids and half on a fresh set for Pass and
  up to three other finalists. Private effort doubles for confirmation.
  Deep's confirmation worlds overlap Wide's screen but never its own.
  Cards evaluate every option on every sweep.
- **Fixed** disagreement averages two comparisons per deal. Within each
  outer stream, change the continuation seed by flipping bit 55 after
  pricing any observed bids. The probe asserts that the root worlds and
  weights match exactly. **Fresh** disagreement averages all four pairs
  across the independent outer streams. For each action, let p be its
  probability conditional on the sampled worlds and weights. Fixed
  estimates the sum of mean p(1−p) across actions. Fresh minus fixed
  estimates the sum of variances of p, including observed-bid pricing
  noise. The difference can be negative in a finite sample. This measures
  randomness in replies, leaving systematic errors in their model open.
- **Review points** use each chosen action's expected personal payout
  under two independent Rust A reviews. Each uses 48 sweeps across every
  legal action with 12 private draws, more overall work but fewer draws
  per reply than Deep's bid confirmation. Average paired differences over
  four searches and both reviews within each deal. All intervals are
  percentile 95% intervals from 2,000 resamples of whole deals within
  phase, seed 20261228. Neither reviewer sees the actual hidden cards.

**Work and coverage.** Means per search. A root evaluation is one
action on one sweep, including reused outcomes. Private draws count
calls to `private_draw`, including observed-bid pricing. Visits count
repeated tree positions. ESS is (sum of weights)² / sum of squared
weights within the stage. Repeated compatible worlds can count multiple
times toward ESS, so distinct hands are reported separately.

| Phase | Schedule | Distinct deals | Screen / confirmation ESS | Root evaluations | Private draws | Visits |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Bids | Wide | 32 | 14.42 / 14.34 | 398.50 | 39,306 | 3,665,823 |
| Bids | Deep | 16 | 7.27 / 7.36 | 199.25 | 43,776 | 3,850,941 |
| Cards | Wide | 29.35 | 32 / — | 191.33 | 18,743 | 2,000,248 |
| Cards | Deep | 15.02 | 16 / — | 95.67 | 18,581 | 1,990,113 |

All 80 deals met the 20% visit tolerance when summing four searches per
schedule. Two late card positions had zero visits under both schedules.
Deep spent 5.0% more visits on bids and 0.5% fewer on cards. Actual
clock cost remains unknown. Wide retained 256/256 reviewer favorites
on bid shortlists and Deep retained 253/256, counting both reviews on
each search and including Pass.

**Where choices changed.** Percentages are raw action disagreements,
including ties and interchangeable cards. The final column compares the
reply component with the outer component in percentage points.

| Phase | Schedule | Fixed | Fresh | Fresh − fixed | Reply − outer, 95% interval |
| --- | --- | ---: | ---: | ---: | ---: |
| Bids | Wide | 29.7% | 27.3% | −2.3 | +32.0 [+10.2, +56.3] |
| Bids | Deep | 26.6% | 30.5% | +3.9 | +22.7 [+5.5, +40.6] |
| Cards | Wide | 58.3% | 64.6% | +6.3 | +52.1 [+31.8, +72.4] |
| Cards | Deep | 58.3% | 61.5% | +3.1 | +55.2 [+39.6, +69.8] |

Changing reply randomness alone reproduced most of the instability.
Doubling reply effort at the expense of deal coverage gave no clear
stability improvement. Wide minus Deep fresh disagreement was −3.1
[−12.5, +7.8] percentage points for bids and +3.1 [−5.7, +12.5] for
cards. On the 38 card cases where both Wide streams sampled 32 distinct
deals each, fixed and fresh disagreement were still 69.7% and 71.1%
for Wide, 65.8% and 70.4% for Deep.

**Expected points per decision, Wide minus Deep.** The largest absolute
effect is dropped only in the final column. Indices below start at zero.

| Phase | Both reviewers | Reviewer 1 | Reviewer 2 | Without largest |
| --- | ---: | ---: | ---: | ---: |
| 32 bids | +0.178 [−0.131, +0.567] | +0.159 [−0.251, +0.614] | +0.197 [−0.043, +0.538] | +0.052 [−0.199, +0.298] |
| 48 cards | −0.115 [−0.238, −0.020] | −0.161 [−0.339, −0.010] | −0.070 [−0.229, +0.091] | −0.068 [−0.134, −0.008] |

- Bids changed on 43/128 comparisons. Both reviewers preferred Wide on
  19, Deep on 21 and split on three. They disagreed about the overall
  favorite on 2/32 deals. At index 11 after Pass, Vraag, Pass, both
  preferred Abondance 9 ♥. Wide chose it three times and Deep once.
  Deep missed it on one shortlist and chose Abondance 10 ♥ there. This
  deal contributed +4.096 of the +5.70 total. At index 12, Wide chose
  Piccolo twice, losing 2.582 on average against Deep's choices. Both
  reviewers disliked Piccolo but valued closed Misérie at +3.37 and
  −4.91 respectively.
- Cards changed on 109/192 comparisons. Both preferred Wide on 24 and
  Deep on 38. They split on 35, with at least one tie on the other 12.
  Reviewers picked different favorites on 26/48 deals. The four search
  stream pairs gave −0.109, −0.213, −0.156 and +0.017 points. These
  repeats share deals, so they do not supply four independent samples.
- At card index 8 after 28 cards in open Misérie, both reviewers preferred
  ♥A (+8.75 and +10.50). Deep always played it. Wide instead led ♣7
  and ♣K on the first outer stream. Both were worth about +5 on average.
  This deal supplied 2.333 of Deep's 5.536 total advantage. The five
  open Misérie deals together supplied 2.771. In the exploratory subset
  with all draws distinct, Wide minus Deep was −0.077 [−0.158, −0.004].

**Verification.** On macOS x86-64, source `5982868` produced instrumented
test executable SHA-256
`bdf5d99be526d15d3b4b8402cbf073819424051276da9676a09879a0732159ef`.
The unmodified extension from that source had SHA-256
`7be6eebec7fd9d15ca0bca7a45d265924cc396836537ebf43030e1f9dd50bffb`.
At indices 0, 15 and 31 of both phases, both unsalted Wide streams
matched that extension on choice, visits, draws, confirmation count,
root evaluations and eliminations. These binaries identify local builds.
The 640 decision rows had SHA-256
`5ac8304febd4b4056f418dbbf231cc869ceb0a52e45997f18e7cba757b5a4c57`.

**Decision.** Keep Rust A unchanged. The stronger reviewers share a
model and use deeper replies themselves. Their preference for deeper
card replies merits a fresh fixed-work check varying reviewer depth
independently. The sample is small, the intervals are exploratory and
the bid result is inconclusive. No claim about live strength, nomination,
training or holdout use.

## Does the choice of reviewer depth change the allocation result?

**Plan after #22.** Use fresh tags 161 (32 bids) and 167 (48 cards)
with the same selection, Rust source, Wide and Deep schedules and four
paired candidate streams as above. Make each candidate decision once.
Reprice it with two independent reviewer streams, each with 48 shared
outer draws at 4, 12 and 20 private draws. Require identical worlds
and root weights within a reviewer stream. Review all legal actions at
each depth. This varies reply effort at fixed coverage. It deliberately
spends more work at higher review depths. Neither review prices nor
other hands enter the candidate's information set.

Compare Wide minus Deep points by deal and the paired change in that gap
from 4 to 20 draws. Keep both reviewers and all repeats together in the
same 2,000-resample deal bootstrap as above. For each estimate separately
omit the single largest absolute deal contribution as a sensitivity check.
Count raw favorite changes, then check whether the two sets of exact
maximizers overlap. For disjoint sets, check for shared representatives
using the native postgame rule for consecutive legal private ranks.
Public cards and suit boundaries break runs. Grouping is diagnostic only.

```sh
uv run --isolated --no-project --python 3.15.3 python -m experiments.reviewer_depth
```

Append `--rows NEW_FILE` for the candidate decisions, all-action review
prices and representative masks. As above, the build uses a disposable
archive of `5982868` and runs one Rust worker.

**Fresh results.** Entries are means per decision. Intervals are
deal-clustered 95% intervals. The work columns are per all-action review.
Wide and Deep themselves averaged 3,889,460 and 4,026,289 visits per bid
(41,469 and 44,732 private draws) and 1,154,826 and 1,150,552 visits per
card (12,526 and 12,504 private draws).

| Phase | Review depth | Visits | Private draws | Wide − Deep points | Without largest |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bids | 4 | 6,100,076 | 70,972 | +0.211 [−0.020, +0.468] | +0.141 [−0.053, +0.363] |
| Bids | 12 | 19,104,685 | 233,512 | +0.122 [−0.028, +0.299] | +0.061 [−0.048, +0.200] |
| Bids | 20 | 33,272,533 | 418,770 | +0.169 [−0.064, +0.466] | +0.077 [−0.097, +0.311] |
| Cards | 4 | 1,733,976 | 18,815 | +0.091 [−0.027, +0.265] | +0.018 [−0.041, +0.086] |
| Cards | 12 | 5,157,176 | 55,856 | −0.005 [−0.088, +0.087] | −0.031 [−0.106, +0.043] |
| Cards | 20 | 8,539,130 | 92,355 | +0.114 [−0.039, +0.328] | +0.028 [−0.060, +0.125] |

**Depth sensitivity.** Raising private effort from 4 to 20 changed
the paired bid gap by −0.043 [−0.334, +0.199] and the card gap by
+0.023 [−0.054, +0.107]. Removing each largest shift gave +0.060
[−0.132, +0.256] and −0.004 [−0.072, +0.062]. The aggregate uncertainty
coexists with substantial changes to individual reviews.

- Bid index 9 switched from +2.395 to −0.810. Wide always chose
  Piccolo, Deep passed twice. Both reviewers preferred Piccolo to Pass
  at 4 and Pass to Piccolo at 20. Across all bids, candidates differed
  on 27/128 comparisons. Reviewers disagreed on 7, 4 and 4 of 32
  favorites at depths 4, 12 and 20.
- Open Misérie at card index 27 contributed +3.500, −0.875 and +4.156
  points at the three depths. It accounted for 5.031 of the 5.69 total
  change from 12 to 20. Omitting it reduced that mean shift from +0.119
  [−0.052, +0.367] to +0.014 [−0.078, +0.107]. At depth 12 the two
  reviewers individually estimated +0.012 and −0.021 across all cards.

**Card disagreements.** On 100/192 candidate comparisons the card
changed, including 18 within a single equivalent group. Reviewers
disagreed on 26, 24 and 23 of 48 cards at depths 4, 12 and 20. Shared
exact maxima explained 3, 3 and 2, then equivalent ranks explained
another 3, 2 and 6. That leaves 20, 19 and 15 distinct disagreements.
Holding the reviewer stream fixed while changing depth from 4 to 20
switched 52/96 favorites. Seven had overlapping best sets and 12 more
shared representatives, leaving 33 distinct changes.

**Decision.** The previous card advantage for Deep did not replicate
at the same review depth. No depth gave a clear allocation advantage
or a reliable shift in the mean gap. The tests share a bounded model
and say little about equal-clock strength. Keep Rust A unchanged.
No rating hands, timed comparison or promotion.

On macOS x86-64 the instrumented executable SHA-256 was
`1872b463fed7d2376c57770f19eede3be4e1c1b248d8cf7b9398ad5b9f624fa1`.
The exported 640 choices, 480 reviews and 48 masks had SHA-256
`24ca339b283b95a8a319d607ed1abe12a4a96e62d4f6690f2ed53f96fabee9cb`.

## Aligning private replies by seat and trick

**Hypothesis.** Rust A already assigns private *bid* streams per seat.
In `Evidence::play`, however, it starts a fresh stream per turn. Two
moves that change the trick winner can shift subsequent random draws to
different players. A possible dealer exchange also consumes one seed
before play. Would matching card reply seeds by seat and trick instead
reduce noise in comparing actions, including play after bidding?

**Plan from 0164d88.** Use the allocation probe in a temporary archive.
For each Seat sweep prepare a 13 × 4 array of seeds from the common play
stream before evaluating any root. Index by trick number and acting
seat, even if a different player leads. In auctions reserve the original
first seed for the dealer exchange on every sweep, whether used or not.
Order is unmodified Rust A. Keep private draws local to each actor, with
no reuse of cards or choices across roots. Only record counts and root
estimates. Measure agreement with the first nonforced use of a slot
within a sweep, excluding repeated terminal contracts served from cache.
Equal seeds need not yield equal draws when evidence differs.

Run a separate feasibility check (tags 173 and 179, two bids and four
cards). If the new mapping aligns the actual replies, use fresh tags
185 and 191 for 32 ordinary bids and 48 card choices. For each policy
use two independent streams, paired across policies. Each uses 32 sweeps
at four private draws, including the standard bid shortlist with 16 fresh
confirmation sweeps at eight draws. Require identical root worlds and
weights. Compare repeat disagreement, actual work and paired expected
personal points under two independent Order reviews (48 sweeps across
every legal action at 12 private draws). Use the same stream numbering
and whole-deal intervals as in the allocation audit.

For a separate precision check, fix the first review's top two actions.
Compare their estimated point margin on each repeat, using all 32 card
sweeps or the first 16 bid sweeps before any pruning. Half the squared
difference of independent repeats estimates margin variance. Also report
absolute changes and omit the largest absolute paired contribution per
metric as a sensitivity check. The feasibility cases never enter estimates.

**Reproduce** with the same toolchain as #23 and optional `--rows NEW_FILE`.
The command below runs the main block only. The six-case check uses
the Rust test `seat_pilot` in the same disposable binary.

```sh
uv run --isolated --no-project --python 3.15.3 python -m experiments.seat_audit
```

**Alignment and work.** In the pilot, Order matched 17,317/24,081
nonforced repeated slots after bids and 3,347/6,855 on cards. Seat
matched all 24,081 and 7,100 respectively. The main block also reached
100% alignment. Counts below pool matches over searches. Work is the
mean per decision, including repeated tree positions. Both modes
evaluated 427.0 roots per bid and 142.7 per card. All 460 exchange calls
received the original reserved seed. Shortlists and early exits can
change the number of calls. On Seat each sweep prepares 52 seeds in
place of per-turn seed draws across trajectories. No timing inference
is possible from visit counts alone.

| Phase | Mode | Matched slots | Exchanges | Tree visits | Private draws |
| --- | --- | ---: | ---: | ---: | ---: |
| Bid | Order | 219,631 / 314,451 | 222 | 3,823,870 | 40,716 |
| Bid | Seat | 316,328 / 316,328 | 238 | 3,831,040 | 40,879 |
| Card | Order | 103,212 / 204,490 | 0 | 1,031,023 | 11,369 |
| Card | Seat | 204,160 / 204,160 | 0 | 1,030,609 | 11,352 |

**Results.** Seat changed 13/64 bids and 50/96 cards on matched streams.
Differences below are Seat minus Order with 95% whole-deal intervals.
Margin changes are in points and variance in points squared.

| Phase | Metric | Order | Seat | Difference |
| --- | --- | ---: | ---: | ---: |
| Bid | Repeat disagreement | 8/32 | 6/32 | −6.3 pp [−25.0, +12.5] |
| Bid | Absolute margin change | 3.041 | 3.046 | +0.005 [−0.673, +0.737] |
| Bid | Margin variance | 8.040 | 9.152 | +1.113 [−2.650, +5.550] |
| Bid | Reviewed points | −0.012 | +0.059 | +0.071 [−0.436, +0.621] |
| Card | Repeat disagreement | 24/48 | 25/48 | +2.1 pp [−12.5, +16.7] |
| Card | Absolute margin change | 1.021 | 0.912 | −0.109 [−0.623, +0.337] |
| Card | Margin variance | 2.508 | 1.058 | −1.450 [−3.914, +0.302] |
| Card | Reviewed points | +2.534 | +2.584 | +0.050 [−0.067, +0.198] |

- Bid index 22 supplied +5.217 points. On one repeat Order chose
  Piccolo where Seat passed. Both reviewers strongly preferred Pass.
  Omitting this deal reduced the point gap to −0.095 [−0.551, +0.334].
  Omitting the largest variance shift (index 30) gave −0.241
  [−3.493, +2.865] points squared.
- Open Misérie at card index 32 supplied +2.042 points and −49.0
  points squared. Order switched from ♠10 to ♠K, with estimated
  margins +4.375 and −6.125. Seat chose ♠10 twice (+0.875 and +4.375).
  Without that deal the point gap was +0.007 [−0.090, +0.128],
  variance difference −0.438 [−1.633, +0.503] and absolute change
  difference +0.037 [−0.356, +0.418]. The two reviewers separately
  put the full card gap at −0.038 and +0.137.
- Search streams separately gave +0.327 and −0.184 on bids, −0.030
  and +0.129 on cards. Excluding all seven open Misérie card positions
  post hoc gave −0.034 [−0.118, +0.050] on the other 41.

**Decision.** Stop this candidate. Seed alignment worked, but the
small block gives no reliable reduction in instability or improvement
in expected personal points. Keep Rust A unchanged. No timed nomination,
training, deployment or holdout use.

The local instrumented test binary SHA-256 was
`bc8977e1d2d4798218a946e7feb07ee14601d24df8cfadb4f7f87a789ba9a338`.
The 320 exported decisions had SHA-256
`a0c3a6f324dddf817f632b443082095e827ca93e8bd2e5b810b6e18d34f489a7`.
The unmodified extension used for #22 (identical Rust source) matched
both Order streams at indices 0, 15 and 31 of each phase on actions,
visits, draws, confirmation counts, root evaluations and eliminations.

## Defer private generator setup on forced replies

**Exact work reduction from c966779.** Reserve the usual parent seed
for every simulated reply, then construct the child `StdRng` only if
more than one legal representative remains. This keeps seed assignment
in play order in both auction continuations and card searches. The
ordinary position generator still lends its existing stream directly.

Temporary Rust counters in each build tracked parent seeds in order,
child generator constructions and single-choice exits. Use the first
24 ordinary bids (excluding the separate alone choice) and 40 ordinary
card decisions starting at tags 201 and 207 shifted left 56 bits. For
zero-based case n use `((tag + j) << 56) + n` for j = 1, 2 with 32
fixed Rust A sweeps and one worker. All 128 choices, value and positive
probability bits, work counts and parent seed sequence checksums matched.

| Searches | Initializations before | After | Saved | Unchanged tree visits |
| --- | ---: | ---: | ---: | ---: |
| 48 bids | 342,536 | 291,504 | 51,032 (14.9%) | 172,202,328 |
| 80 cards | 298,780 | 217,124 | 81,656 (27.3%) | 78,069,904 |

The two uninstrumented extensions also produced identical observations
and every non-time result field on those searches and 48 additional
16-sweep checks. The latter used the first stream at indices 0, 3, 11
and 17 of each phase with review, contract ranks, inference, follow
count, uniform and stratified modes. Local extension SHA-256 prefixes
were `7be6eebec7fd` (same Rust source as c966779) and `9d5249751605`.
These counts establish fewer generator constructions. Throughput and
the number of sweeps under a deadline remain unmeasured.

## Skip weighting a single private partition

**Exact work reduction from 9dd9162.** With no declaration of
Troel or Troela and no known void, every unseen card belongs to the
same eligibility group. The first and only feasible split of the group
counts never consumes a reservoir ticket. Prepare the pool and counts
once, including exposed and played cards, then use the same subset order
on each attempt. Keep the existing ace checks, eight-attempt bound and
exact fallback. Declarations can still have multiple ownership branches
even with no voids.

Temporary counters measured these fixed-work searches in one worker.
Each avoided call to `PrivateChoice::consider` removed exactly one split
weight calculation. Counts include retries and all nested decisions.

| Searches | Private draws | Weight calculations before | After | Saved |
| --- | ---: | ---: | ---: | ---: |
| 40 ordinary bids | 1,624,303 | 3,455,915 | 2,326,190 | 1,129,725 |
| 64 ordinary cards | 776,736 | 2,378,481 | 2,296,550 | 81,931 |
| 80 targeted searches | 911,408 | 2,313,188 | 1,990,883 | 322,305 |
| Total | 3,312,447 | 8,147,584 | 6,613,623 | 1,533,961 |

Take the first eligible positions from tags `213 + 3*i`, following
the #27 seed recipe with 32 fixed sweeps. The scenarios in zero-based
order were ordinary bid (20, excluding alone), ordinary play (32),
declaration, reopened, alone and exchange (3 each), void, swapped,
refused, open, Troel, Troela and late (4 each). All 184 comparisons
matched on choices, value bits, ordered private draw checksums, retries
and work, including 326 fallbacks. Separately, 512 seeds across ten
direct fixtures matched the parent sampler's hands or errors and next
four random words. These included incomplete declarations, exchanged
aces in both directions, impossible holdings and 460 successful exact
fallbacks on one highly constrained fixture.

The uninstrumented extensions also matched on all 256 observations
and non-time results. This includes the six additional modes from #27
at 16 sweeps on the first stream of each scenario except exchange.
Local extension SHA-256 prefixes were `9d5249751605` and `e12b82a8ac64`.
The 18.8% reduction is in split weight calculations on this mix of
positions. Throughput and playing strength remain unmeasured.

## Recheck payouts after a trick closes

**Exact work reduction from 2cc0917.** With the contract fixed, both
tricks won and `ceil(cards left / 4)` stay constant between trick
boundaries. Check settlement on entry even in a partial trick, then
only after each fourth card. The outer rollout applies any forced root
card before its first check. A score-only private trial can stop before
that card. Full trials still finish the deal and cancellation checks
stay in place.

Temporary counters recorded calls to `Position::settled` in the two
loops. Each row includes both search streams and all nested decisions.

| Searches | Checks before | After | Saved |
| --- | ---: | ---: | ---: |
| 32 ordinary bids | 116,785,620 | 33,802,814 | 82,982,806 |
| 64 ordinary cards | 50,663,298 | 13,808,379 | 36,854,919 |
| 100 targeted searches | 95,302,476 | 27,063,244 | 68,239,232 |
| Total | 262,751,394 | 74,674,437 | 188,076,957 |

For zero-based scenario i, scan from `s = (252 << 56) + (i << 32)`.
Use the first eligible `position_case` results with multiple choices.
The scenarios in order were ordinary_bid (16, excluding alone),
ordinary_play (32), simultaneous (4), multi (6), then four each of
piccolo, closed, open, solo, abondance, late, troel, troela, swapped
and alone. Use `s + (j << 56) + n` for zero-based position n within
each scenario, j = 1, 2 and 32 fixed Rust A sweeps on one worker.

The 98 positions included 56 partial tricks and seven with multiple
independent declarers. All choices, value and positive probability bits,
work and early exits matched, including 254,471,028 tree visits,
2,804,697 private draws and ordered checksums of 713,168 reply seeds.
Of the checks saved, 187,549,313 came from private trials and 527,644
from the outer rollout. No generated root was already settled. A separate
settled open Misérie fixture covered all four offsets in a trick. Both
builds made the same 16 entry checks, consumed no reply seeds and
returned identical trick counts for each requested mode.

The uninstrumented extensions (SHA-256 prefixes `e12b82a8ac64` and
`88e6806129f7`) matched on all 280 observations and non-time results,
including the six additional modes from #27 at 16 sweeps on the first
stream of the first position in each scenario. The 71.6% reduction
measures payout checks on this mix. Throughput and playing strength
remain unmeasured.

## How far does private UCT influence play?

**Fixed work at 34cd65f.** Extra private draws often changed the
simulated actor's choice. Most use of backed-up values was confined to
the first two replies. Full play to settlement still supplied the scores.

**Card roots.** `Evidence::choose` skips singletons and forces each
candidate at depth 0 on every common private draw. It compares mean
personal points outside UCT. Within effort-32 searches, compare that
same actor's choice after draws 4 and 12 with its final choice.

| Outer search | Nonforced private card decisions | Changed from 4 | Changed from 12 |
| --- | ---: | ---: | ---: |
| Bid | 43,525 | 14.5% | 11.0% |
| Play | 19,473 | 40.2% | 29.9% |

Omitting any one deal gave 14.1–15.1% and 38.8–40.7% respectively for
the first comparison. At draw 32 the earlier choice scored strictly
lower in 13.9% and 38.7% of all decisions. These are changes in sampled
preferences, with no independent evidence of better play.

**Deeper cards.** Percent of all replies after the forced candidate,
weighted by visits. Count a singleton first. For a new edge distinguish
a new parent, a revisited parent with no legal overlap, and widening
with at least one visited legal option. Count UCT only when selecting
between at least two visited legal edges, even if their means tie.

| Search | Draws | Singleton | New parent | No overlap | Widen | UCT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Bid | 4 | 18.74 | 75.60 | 2.36 | 2.48 | 0.81 |
| Bid | 12 | 18.67 | 72.99 | 2.12 | 3.86 | 2.36 |
| Bid | 32 | 18.74 | 69.99 | 2.29 | 3.97 | 5.02 |
| Play | 4 | 32.02 | 64.50 | 1.26 | 1.63 | 0.58 |
| Play | 12 | 32.05 | 62.66 | 1.18 | 2.39 | 1.71 |
| Play | 32 | 31.99 | 60.93 | 1.20 | 2.55 | 3.34 |

Now restrict to **multiple legal cards at each depth**. Each cell gives
UCT selection % / % picking a different card if the means were zeroed
at that selection alone. Preserve availability, visits and sibling tie
order. This local comparison holds the path fixed.

| Search | Draws | Reply 1 | Reply 2 | Reply 3 | Reply 4 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bid | 4 | 12.69 / 0.70 | 0.29 / 0.03 | 0.01 / <0.01 | <0.01 / 0 |
| Bid | 12 | 34.53 / 2.50 | 2.96 / 0.24 | 0.16 / 0.02 | 0.02 / <0.01 |
| Bid | 32 | 65.96 / 6.45 | 12.96 / 0.97 | 0.93 / 0.12 | 0.13 / 0.02 |
| Play | 4 | 15.23 / 2.57 | 0.64 / 0.10 | 0.05 / 0.01 | <0.01 / <0.01 |
| Play | 12 | 39.99 / 9.63 | 6.59 / 1.11 | 0.77 / 0.13 | 0.11 / 0.02 |
| Play | 32 | 68.30 / 23.28 | 20.61 / 4.22 | 3.71 / 0.61 | 0.69 / 0.13 |

Across replies 5–7 at effort 32 the rates were 0.005 / 0.001% in bids
and 0.038 / 0.007% in play. **Bid pricing** is separate. A simulated
bidder ranks bids outside the tree. Its standing-contract trials start
UCT on the lead. At efforts 4, 12 and 32 the multi-card lead rates were
25.16 / 0.43%, 34.63 / 1.59% and 42.11 / 3.17%. At 32 the next two
cards fell to 3.77 / 0.13% and 0.03 / 0.003%. History pricing stays at
four draws. Count it and exchanges separately from standing contracts.

**Disposable follow-up.** Across all contexts, depths 8+ contained
130,566,141 multi-card turns. Only two used UCT and one changed with
means zeroed. Keeping edges only for depths 0–7 and using the usual
first-expansion rule thereafter, still to settlement, cut edge creations
from 272,925,146 to 94,137,087. All 120 choices and 1,458 action prices
matched, but 15 path checksums and eight visit counts changed. Widening
also uses history. Reject this as an exact optimization. No speed or
strength claim. Keep the live tree unchanged.

**Reproduction.** Scan `position_case` from `tag << 48` for the first 16
`ordinary_bid` auctions and 24 `ordinary_play` positions with multiple
choices, tags `0xe6a1` and `0xe6a3` respectively. Use `((tag+1)<<48)+n`
for zero-based index n in each group. Run single-worker Rust A review
on eight fixed sweeps, setting initial fixed effort to 4, 12 or 32 as
in the allocation probe. Retain the native nested Vraag widths.
In a disposable archive classify each `Tree::select` result before
backup by caller and zero-based path length. Counts reconciled with
all 300,746,480 visits. Choices, work and action estimates matched the
counter-free control throughout and the unmodified extension at effort
4 (SHA-256 prefix `88e6806129f7`).

## Defer edges on a new private path

**Exact work reduction from c1b7320.** On the final private card draw,
each forced candidate enters its own branch once before reset. In
auction pricing only the last world of that local comparison guarantees
no future use. Nested Vraag comparisons have their own widths. Exchange
trees can be reused across samples, with at most one call per requested
card per sample. A temporary version stopped storing descendants of a
new edge on those final draws. It matched every path, but saved only
24.0%, 8.9% and 4.0% of edge creations at efforts 4, 12 and 32.

Instead, after a new edge, follow the same first-expansion order through
settlement. Store a long continuation as the cards and four utilities.
On a revisit restore the original child before filtering legal siblings,
including when that card is absent. This preserves the history lost by
the earlier eight-card experiment. A short continuation uses normal
edges based on its actual length, including early settlements.

| Private draws | Edges before | Edges after | Compact continuations | Record bytes saved |
| --- | ---: | ---: | ---: | ---: |
| 4 | 22,129,864 | 2,419,852 | 970,038 | 65.0% |
| 12 | 63,798,413 | 7,158,830 | 2,798,760 | 64.7% |
| 32 | 164,335,439 | 18,906,157 | 7,071,995 | 64.8% |
| Total | 250,263,716 | 28,484,839 | 10,840,793 | 64.8% |

Temporary counters summed records created, excluding root sentinels.
An edge occupied 16 bytes and a continuation 88 on this build. Restoring
children costs extra records. Nine of 186 searches, all with at most ten
cards left, used 1.4–6.0% more record bytes. These counts do not measure
peak memory, allocation traffic, throughput or strength.

**Reproduction.** Scan `position_case` from `tag << 48` with
`tag = 0xe701 + 2*i` in zero-based scenario order. Take the first
multi-choice ordinary_bid (12 auctions), ordinary_play (20), declaration,
simultaneous, reopened, alone, multi, open, swapped, void, late, troel,
troela, solo, piccolo and abondance cases (two each except three each
for multi and late). Use `((tag+1)<<48)+n` for zero-based case n per
scenario, one worker and six fixed Rust A review sweeps at each effort.

Both versions matched the control on 1,926 action rows, all decisions,
work counters and two ordered checksums covering trial boundaries,
legal masks, seats, cards and terminal tricks over 275,401,884 visits.
Separately, comparing fully expanded copies after each of 1,536 trials
matched all 1,062,540 edge records in sibling order, including availability,
visits and score bits. Uninstrumented extensions (SHA-256 prefixes
`88e6806129f7` and `ec1c9f75a5d4`) matched all 158 non-time results.
These included the 62 effort-four reviews plus Rust A, contract_ranks,
uniform, inference, follow_count and stratified at 16 sweeps on the first
case of each scenario. The policy and full-depth settlement stay unchanged.

## What did the bid shortlist miss?

**Fixed work at 327d0e8.** Pass plus the three best other bids kept both
independent reviewers' favorites in all 52 auctions. Confirming every
legal bid on the same fresh draws changed no choice. A predeclared
variable shortlist also kept every favorite and cut total tree visits
by 13.0%. Keep this experimental. The sample contains little evidence
about strong rare bids or the effect of spending saved work.

**Design.** For zero-based scenario i use `tag = 0xe901 + 4*i`. From
`tag << 48` scan `position_case` for the first multi-choice auctions
in ordinary_bid (32, excluding alone), opening, join, reopened,
simultaneous and declaration (four each), then ordinary_play (24).
Use `((tag+j)<<48)+n` for zero-based case n per scenario. One worker,
fresh development deals and Rust A throughout.

- Stream 1 used 16 screening sweeps at four private draws, then 16 new
  confirmation sweeps at eight. Replay with every bid active, retaining
  the depth change. Cards used 160 sweeps at four draws with normal
  elimination or none. Check identical outer streams and retained prices.
- Streams 2 and 3 independently priced every action at eight private
  draws for 48 bid or 64 card sweeps each. On one review select the best
  legal and best retained action. Price their difference on the other,
  swap roles and average. Tied maxima count as covered. All 76 current
  searches matched the uninstrumented extension `ec1c9f75a5d4` on all
  non-time fields.

| Decisions | Reviewer favorites differed | Deals missing a best action on either review | Mean exclusion loss |
| --- | ---: | ---: | ---: |
| 32 ordinary bids | 3 | 0 | 0 |
| 20 targeted bids | 3 | 0 | 0 |
| 24 ordinary plays | 13 | 0 | 0 |

Zero observed loss gives a degenerate bootstrap. Even with independent
ordinary deals, zero misses in 32 gives a one-sided 95% upper frequency
of 8.9% for missing either reviewer's best bid. Reviews share the deal
and bounded policy. They do not establish true action values.

**One alternative.** Test if any strict miss occurs or if confirmation
uses ≥10% of visits and ≥10% of finalists fall outside the proposed
band. The latter held (49.4% and 97/208). Always keep Pass, plus bids
within 3.25 paired standard errors of the screen leader, using native
`Comparison` on the common weighted draws. Keep the current list below
eight effective samples (three cases). This borrows the card multiplier
as a heuristic. There is no cap or claim of calibrated coverage.

| Bid family | Legal options | Current finalists | Variable finalists | Chosen by both rules | Review favorites / 104 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pass | 52 | 52 | 52 | 37 | 81 |
| Vraag | 12 | 12 | 12 | 8 | 16 |
| Meegaan | 20 | 20 | 11 | 0 | 0 |
| Piccolo | 37 | 31 | 19 | 5 | 3 |
| Abondance | 588 | 43 | 12 | 1 | 2 |
| Closed Misérie | 38 | 8 | 6 | 1 | 2 |
| Open Misérie | 52 | 14 | 4 | 0 | 0 |
| Solo including slim | 312 | 28 | 0 | 0 | 0 |

The variable list narrowed 45 times and widened three times. It left
only Pass 17 times. The closest excluded alternative on either review
was 0.93 points behind (Meegaan), versus 5.23 for the current list.
Six rejected bids had zero observed paired error. None of the 52
confirmation winners changed. These results warrant a fresh check
where high bids are competitive before considering a policy change.

| Bid confirmation | Root evaluations | New plays | Reused plays | No play | Private draws | Tree visits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All actions | 17,776 | 17,073 | 191 | 512 | 2,243,014 | 191,144,952 |
| Current | 3,328 | 2,770 | 46 | 512 | 857,198 | 92,973,612 |
| Variable | 1,856 | 1,310 | 34 | 512 | 638,166 | 68,472,912 |

Screening added 95,342,728 visits in each run. Cached standing values
answered 83,552/284,029 queries in current confirmation and
40,238/227,606 with the variable list. Including screening, visits fell
13.8% on ordinary auctions and 11.5% on targeted ones. The pooled
reduction was 13.0% [10.0%, 15.9%], 12.5% excluding the largest change.
Intervals resample deals within scenario 10,000 times (seed 20261230).
Two deals cost more visits. Visits omit paired-statistic overhead
(209,648 pair updates). Throughput and strength are unmeasured.

**Selection noise.** Both reviews preferred the same different bid on
three deals. All three 32-sweep choices were Piccolo. In opening
case 2, confirmation put Piccolo at +7.19 versus Vraag at −2.13. Both
reviews favored Vraag at −0.25 over Piccolo at −6.77 and −5.00. Both
bids survived both screens. Selecting on one review and pricing on the
other improved on the current choice by an estimated +0.12 points per
auction [−0.16, +0.44], falling to +0.01 without that opening.

**Cards.** Existing bounds removed five of 117 cards on four deals at
sweep 120. Visits fell from 126,584,028 to 125,823,196 (0.6%). No choice
changed. The two reviews disagreed on 13 plays. On 12, each strictly
preferred its own choice. Keep card elimination unchanged.

### Can the shortlist drop a competitive rare bid?

**Yes, in a selected stress case.** At `b06dfd4` both independent
reviews priced two excluded Solo bids above every current finalist on
one deal. The variable rule from [the first check](#what-did-the-bid-shortlist-miss)
kept all 82 review favorites across 41 auctions. Its estimated benefit
changed sign without that deal, and it used more visits on this panel.
Keep the current policy. Neither the panel mix nor these bounded values
estimate playing strength.

**Selection before scoring.** Use one worker. For row i from zero,
scan natural `Game::deal` seeds from `t << 48`, where `t = 0xeb01 + 8*i`.
Use only public facts and the actor's hand. The first three groups
open without a declaration. In the last, script two passes over an
anonymous Troel or Troela and exclude the caller as acting bidder.
Require the following holdings and run an independent all-action pilot
of 12 sweeps at four private draws, seed `((t+1)<<48)+p` for zero-based
pilot p. Accept a target within eight seat points of the pilot leader.
For the last group require Pass to win and open Misérie to trail by
at most 28. Stop at 12 acceptances, 80 pilots or 20 million deals.

| Target | Private filter | Deals scanned | Pilots | Accepted | Target wins in pilot / reviews |
| --- | --- | ---: | ---: | ---: | ---: |
| Any Abondance | ≥6 in one suit headed AKQ and two aces total | 3,421 | 19 | 12 | 6/12, 12/24 |
| Open Misérie | No card above ten, ≥3 twos | 141,280 | 55 | 12 | 4/12, 2/24 |
| Solo including slim | Two suits, both headed AK, ≥1 queen | 20,000,000 | 59 | 5 | 5/5, 6/10 |
| Open Misérie over a declaration | No card above queen, ≥2 twos | 4,636 | 40 | 12 | 0/12, 0/24 |

Freeze the manifest before scoring. For zero-based accepted index n
within each group, seed `((t+2)<<48)+n` prices the current shortlist,
every bid and the unchanged variable rule on identical streams. Use
16 screening sweeps at four private draws, then 16 fresh sweeps at
eight. No reinvestment. All retained confirmation prices matched the
all-action run. All 41 current decisions matched every non-time field
of the uninstrumented extension `51e06620ec0e` built at `de51f07`
(only the experiment log differs from `b06dfd4`). Two independent
all-action reviews use offsets 3 and 4, each 48 sweeps at eight draws.

**Points represented.** On each review choose the best legal bid and
the best retained bid. Price both against Pass on the opposite review,
then average directions. A tied maximum counts as covered. The last
column instead prices the actual 16-sweep confirmation choice on both
reviews. All numbers are mean seat points relative to Pass except loss,
which is the full-set value minus the retained value.

| Confirmation set | Finalists | Strict misses / 82 reviews | Retained value | Exclusion loss | Actual choice value |
| --- | ---: | ---: | ---: | ---: | ---: |
| All legal | 879 | 0 | +5.93 | 0 | +5.73 |
| Pass plus three | 164 | 6 | +5.82 | +0.12 | +5.62 |
| Variable | 177 | 0 | +5.93 | 0 | +5.73 |

The current list missed three Abondance and three Solo favorites on
five deals. Pricing on the selecting review suggested a loss of 0.57.
The two opposite-review estimates were +0.66 and −0.43, averaging
+0.12 [−0.45, +0.96], or −0.24 without the largest case. Reviewers
picked different actions on 11 deals, including one numerical tie
within 1e−10. In four cases both preferred the same alternative to the
current decision even though it survived screening. Intervals are
95% percentiles from 10,000 resamples of whole deals within group
(seed 20261231). Zero misses give no useful bootstrap bound.

**Three changed decisions.** Variable confirmation chose the same bid
as confirming everything on all 41 deals. The changes from current
confirmation illustrate both the cost of exclusion and the risk of
choosing a noisy winner. Indices start at zero.

| Case | Current → variable | Review 1 change | Review 2 change |
| --- | --- | ---: | ---: |
| Abondance 6 | Abondance 10 ♠ → 11 ♠ | −2.00 | +3.25 |
| Solo 3 | Abondance 11 ♥ → Solo ♦ | +4.63 | +27.04 |
| Solo 4 | Abondance 11 ♠ → Solo ♦ | −5.83 | −18.25 |

On Solo 3 the three non-Pass slots all went to Abondance in hearts.
Solo ♦ screened at +9.38 against +22.13 for Abondance 11 ♥, with
19.34 points of paired standard error. Both reviews favored Solo ♦
and Solo without trumps over every retained action. On Solo 4 a fresh
+46.88 confirmation for Solo ♦ fell to +15.63 and +3.13 on review.
Across the panel the change averaged +0.11 [−0.87, +1.17], falling
to −0.29 without Solo 3. Five selected Solo cases give weak evidence
about the frequency of either outcome.

**Pass alone and work.** Only the declaration group produced Pass-only
lists (nine deals, 63 excluded bids). Both reviews preferred Pass on
all nine. Even the nearest excluded bid trailed by 21.82 on its own
review. Choosing the best excluded bid on one review and pricing it on
the other gave −30.05 [−32.31, −27.70] versus Pass. This leaves close
Pass-only exclusions untested.

The variable list shrank 20 times and grew 14 times. At confirmation
it required 2,832 evaluations versus 2,624, including 399 versus 243
reused plays. Across both stages it needed 2,018,650 private draws
versus 1,930,238 and 191,617,548 visits versus 184,171,380, a visit
increase of 4.0% [−2.2%, +11.4%]. This excludes the cost of 168,240
paired updates. A future study should separate shortlist coverage from
the reliability of final comparisons under a common work budget.

## Adaptive auction screening

**Candidate evaluated against 03b9170.** Can we spend fewer continuations on
clearly inferior bids without losing a competitive rare overcall?
The original reference confirmed the top three non-Pass bids and Pass.
The [earlier shortlist](#what-did-the-bid-shortlist-miss) and
[rare-bid audit](#can-the-shortlist-drop-a-competitive-rare-bid)
found both missed alternatives and noisy fresh winners. A small or
empty observed variance is insufficient grounds for elimination.

Every retained root sees identical weighted deals. After each complete
batch during screening, compare the leader to Pass on paired seat points.
Use Pass as the comparison until a leader clears 3.25 paired standard
errors against it. Always retain Pass. For any other bid with at least
16 effective samples, drop it only if its deficit to the comparison
exceeds the following margin in points.

```text
3.25 × paired_SE + 180 × (exp(log(100) / ESS) - 1)
```

The first term uses the same squared-weight moments as review. The
multiplier comes from the earlier screen. The second term lets an unseen
reversal move the gap by the full difference between extreme individual
payouts. For example, with zero observed variation the margin is about
60 points at 16 effective observations and 13.4 at 64. The guard uses
the odds of an event with a 1% chance of being missed in ESS independent
draws. That independence is an approximation. The minimum, multiplier
and tail risk are provisional engineering choices. Repeated looks, a
selected leader, changing inner effort and importance weights preclude
a calibrated confidence claim.

At halfway, after at least eight completed screening sweeps, take Pass
and at most the three highest surviving non-Pass bids by screening EV.
Never restore a cut action to fill the list.
Even if only Pass survives, it gets deeper confirmation at halfway.
A failed first confirmation sweep leaves the screening decision intact.
Eliminated rows stay analyzable and cannot displace a surviving option.
Deal streams, auction evidence, simulated replies and card search are
unchanged. Fewer actions reduce per-sweep work. In timed use the shared
budget can buy more draws or deeper replies. Fixed sweeps do not spend
the saving automatically.

### Reproducing the comparison

Use the native `position_search` call with the original synthetic
observation, distinct search seed, `fixed=N` and `trace_bids=True`.
Compare `fixed_shortlist` and `rust_a` on builds marked `paired_screen_v2`,
then use independent `review` streams for all-action repricing. The former
candidate name `adaptive_auction` belongs to the [archived comparison](PAIRED_ALLOCATION_AUDIT.md)
at 991366e (uncapped) and a01cf8b (capped). Use a new `SearchProfile` for each
instrumented call. Frames retain the entire legal order. Time and visits
can include an interrupted sweep. Only completed samples affect estimates.
An equal number of sweeps does not imply equal work. Match actual visits
separately, retain repeat disagreements and group uncertainty by deal.

- `draws` includes `confirmations`. `full` is the sum of all initial
  and confirmation root evaluations. `eliminated` counts early gap cuts
  for adaptive bidding. Pass-only confirmation still counts draws.
- `bid_trace` lists the evaluated bids in legal order. `action` is the
  native ID. `screen_n`, `screen_ess`, `screen_ev` and the corresponding
  `confirm_` fields are stage-specific. Unsupported stages have zero
  samples and null value. The deterministic decline of unjoined Vraag
  costs no evaluations. Only its acceptance is priced.
- `reason` is `gap` for a statistical cut, `rank` for a shortlist
  exclusion, `confirmed` for finalists, `focus` for comparison-only
  fresh work or `screen` for initial work only.
  On a cut, `screen_n` is the last completed sweep for that bid. `witness`,
  `gap` (witness minus bid), `gap_se` and `threshold` use the last shared
  prefix. Unsupported comparisons are null. A zero gap is a tie. Control
  traces expose the hypothetical comparison without applying the cut.

Profiles also include `declaration` as a pair of name and zero-based
public caller, or null. No partner or forced opening is added.

For advice use the native Rust A default or `adaptive_auction=False`
for the earlier bid control. Only `exhaust_candidates=True` disables
narrowing for validation.
Known hands bypass the outer evidence only.

**Initial fixed-work check.** With synthetic seed 0, empty prefix,
search seed 20261228 and 96 sweeps, both policies selected Vraag.
The candidate dropped 11 bids during screening but confirmed 16 instead
of four. The reference spent 11,139,376 tree visits across 1,488 root
evaluations. The candidate spent 14,898,508 across 1,841. This is a
real cost risk with small effective samples. It does not measure typical
speed, seat-point gains or the frequency of missed rare contracts.
The first checkpoint `cbc7432` also kept a sole Pass at shallow effort
for the whole search. The revised path deepens that estimate at halfway
without bringing excluded bids back.

### Capped confirmation and paired precision

On the same opening the capped candidate selected Vraag after 1,265
root evaluations and 11,000,264 visits. Eleven bids left early, another
twelve missed the cap. The four finalists each received 48 new draws.
Focusing the first rank exclusion gave it 41 extra draws before it
separated, for 1,306 total evaluations. The winner and its EV held.
This illustrates accounting only. Verify rank exclusions independently
on fresh development positions, including competitive rare contracts.
Early and final estimates can differ due to both random samples and
continuation depth. A small paired error cannot correct policy bias.

Rust A now uses paired card pruning as well. The card leader and all active
challengers share draws.
Compare against the current leader after complete batches with the same
effective count and margin as bidding. Replace 180 with the maximum actor
payout swing for the standing contract, derived from settlement including
every independent declarer. Keep all aliases together. Once dropped, a
card's stale EV cannot win. A focused card uses the same paired loss test
as all challengers. A forced or single-class review still estimates the
settlement unless Rust can prove it. The original control uses its earlier
separate marginal bounds.

Use `position_search(..., comparisons=True)` with either policy or the
exhaustive `review` oracle. Optional `focus` is a legal action ID and
implies comparisons. The output adds `allocation` and `comparisons`
parallel to legal IDs. Only the public estimates and comparison statistics
are returned. The native API marker is `PAIRED_REVIEW=1`. Advice
accepts the played label for `focus`, including suit or NT for Solo
and Abondance, or the physical card. A rank exclusion in focus may
receive fresh draws alongside finalists until its loss clears the
paired margin. It cannot change the finalist list or win via those
extra draws. `confirmed` indicates eligibility. `confirmation_samples`
counts fresh work, including comparison-only work.

Each option has its own EV, positive probability and sample count.
`paired_gap` is final winner minus option in seat points. `paired_se`
uses squared-weight residuals centered on that same gap, with the
original weight denominator. `paired_samples` counts overlapping
deals. `paired_stage` identifies `confirm` if both received fresh draws,
otherwise `screen` for bids, `play` for cards, `exact` for proved results
or `unpaired` if unavailable. No pooling. `bid_trace.gap` remains a
different comparison against the screening witness. `contender` keeps
unresolved alternatives visible even at zero observed variance.
A zero gap for the winner or an alias establishes only equivalence to
that row. Missing pairs give descriptive standalone differences only.

### Exact bounds on private auction replies

The offline `bounded_replies` option in native `position_search` uses Rust A
with a change to the work inside each simulated bidder. Live Rust A stays
unchanged. Compare with `rust_a` at fixed draws, including the complete
`actions`, `comparisons` and `bid_trace` outputs. For development case 210
use deal 1152921504606847399, empty prefix, observation
`8807f87a4c8bddc1`, search seed 3170534137668829394, 256 fixed draws,
`comparisons=True` and `trace_bids=True`. A nominal 1 ms clock is ignored
in fixed mode.

Price Pass first because it already wins ties. Leave every other relative
priority intact. For a standing bid, add the actor's maximum settlement
from each remaining private deal to the weighted sum in normal draw
order and divide as for a complete price. Stop if even that result cannot
beat the incumbent. This uses the existing settlement table, including
the other declarers' contributions. Never assume a fixed anonymous
partner. Always finish the observed action used to price auction evidence.
The join decision compares against the value of passing and letting the
asker decide. The asker's private acceptance compares against zero.

A cached bound only rules a bid out. For a weaker incumbent or an exact
request, resume with the original trees, weighted sum and next draw.
Reweighting a reply invalidates both kinds of cached result. Saving only
a bound cost 38,680 evaluations on restarts on case 210, including
reopened suffixes. One of 36 other development cases regressed.

Single-worker fixed work on the paired reference at `8823534` with
disposable counters on each private contract trial gave the following
totals. Each row charges work to the root that ran it, including any
later resumption. Terminal play is counted once per distinct resolution
per outer draw. Counts for Pass and Vraag are subsets of the first row.

| Case | Private evaluations saved / original | Original visits | Bounded visits |
| --- | ---: | ---: | ---: |
| 210, 256 draws, effort 4 then 8 | 77,059 / 364,154 | 24,399,980 | 22,784,136 |
| Pass | 17,551 / 162,114 | 9,906,128 | 9,388,140 |
| Vraag | 9,782 / 84,896 | 5,539,908 | 5,152,588 |
| 210, 96 draws, effort 8 then 16 | 77,714 / 383,732 | 25,767,580 | 23,612,832 |
| 210, 32 draws, effort 16 then 32 | 76,704 / 421,526 | 25,963,484 | 23,267,224 |
| Other 36 development cases combined | 265,692 / 744,126 | 55,438,372 | 51,857,196 |

At 256 draws, 6,123 resumptions reopened 20,142 of 97,201 skipped
terms. Both arms selected Vraag and priced 1,796 root actions. Nested
unjoined acceptance alone cost 4,716,660 visits under Pass and 2,174,796
under Vraag, explaining 58% of their original difference. The bound
removed only 2.3% and 2.6% of that work. Direct Misérie and Solo family
prices combined cost 72,580 and 8,624 visits respectively.

The other cases covered opening, ordinary bidding, joining, reopening,
overcalls, suit raises, simultaneous bids, declarations and unjoined
decisions. For each category i in that order, use the first eligible
multi-option position from deal seed `0x4070000000000000 + 4096*i + 1024*j`
and search seed `0x4071000000000000 + 4*i + j` (zero-based). The four
test settings j were Rust A 24 draws at initial effort 4, exhaustive
10 at 8, inference 5 at 12 and uniform exhaustive 4 at 16. The latter
three are test-only controls. Visits fell in 33 cases and tied in three.

All 39 pairs agreed on the selected bid, prices, paired comparisons,
screening and confirmation, private draw counts, observed regrets,
simulated auction decisions, play streams and subsequent cards.
These are fixed-work checks. Retained trees and computing bounds cost
memory and CPU. Elapsed time and playing strength remain unmeasured.

### A tighter private ceiling before the first lead

The preceding `bounded_replies` measurements use the version at
`efa5ff0`. The follow-up changes only that offline option. For a standing
contract, a lone declarer whose complete hand lacks the trump ace must
lose at least one trick. Use the same payout table with at most 12 tricks.
This caps an unjoined Vraag at +27 and rules out making a trump Solo.
For example, after a −36 outcome the two-draw acceptance estimate cannot
exceed (−36 + 27) / 2. Never apply this to an outer bid that may be
overcalled, another seat's hand, a partnership, no trump or card play.

Replaying the same 39 fixed cases across Rust A, the preceding bound
and this version matched all 9,126 root outcomes, action prices, gaps,
observed regrets and continuation paths. The disposable Rust check also
compared seeds and 7,494,482 sampler draws including requested ranges,
word widths and rejected draws. It checked the ceiling against every
completed private contract trial, including those skipped by the candidate
and fully evaluated by the control.

At 256 draws on case 210, visits fell a further 4.30%, from 22,784,136
to 21,803,680. Of the 980,456 saved visits, 933,660 came from nested
unjoined acceptance and 46,796 from Solo with trump. The totals charged
to Pass and Vraag were 8,744,388 and 4,846,856. All three versions chose
Vraag. The additional reductions at the two higher private efforts were
4.35% and 6.57%. Across the other 36 cases the reduction was 1.28%,
from 51,857,196 to 51,191,816. Three tied. No change to terminal play
or direct no-trump Solo visits. This reused development panel measures
work only and cannot establish speed or playing strength.

### Deferred symmetry checks after bidding awareness

Audit rank contraction in simulated opponents at every depth, including
compact tails. First test equally exposed runs within one public hand
with identical disclosure history, such as open Misérie. Preserve live
trick barriers, turned, refused, exchanged, declared and forced card
identities, all legal IDs, observed action likelihoods and seeded physical
alias execution. Then consider nontrump suits only under a relabeling
that preserves the actor's information, public history, voids, auction
suit evidence, special hearts rules, forced actions and payouts. Similar
hidden completions alone cannot establish equivalence. No work on these
experiments is scheduled during the bidding study.
