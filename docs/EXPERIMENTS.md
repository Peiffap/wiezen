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

## Rust MCTS status

Rust A remains the table player. The letter B has denoted different
experiments over time. Compare versions by revision and method.

| Method | Status | What the evidence supports |
|---|---|---|
| [Compact trees, allocation reuse, cheaper scoring and selection](SEARCH_PERFORMANCE.md) | Live | Identical outcomes and visit counts, 18.5% and 22.0% higher median throughput at 8 and 32 private draws. |
| [Forced moves and early settlement](SETTLEMENT_AUDIT.md) | Live | Stopping when every payout is fixed saved 357 of 1,885 tricks in one match. This counts omitted tricks, including forced plays. |
| [Bid evidence and fresh rechecks including Pass](SETTLEMENT_AUDIT.md) | Live | First-bid point errors fell at both clocks. Probability errors got worse. The combined experiment gained 0.54 points per seat per game [−0.47, +1.57]. |
| [Settlement timing as a tie-break](RARE_CONTRACTS.md) | Retired | No clear points advantage on 60 boards. Live and simulated seats now rank by the same seat points. |
| [Consecutive private ranks](SEARCH_PERFORMANCE.md#consecutive-ranks-at-equal-clocks) | Research only | B sampled 8.6% more deals per matched bid and 17.7% more per matched play, with only 13 matched card choices. The [102-board follow-up](#rank-contraction-in-the-reopening-league) also left the strength difference unresolved. |
| [Late card elimination](ARCHITECTURE.md#where-a-card-decision-spends-its-time) | Live outside deep review | At least 120 common deals are required. No eliminations in 980 decisions with seven or more legal moves in the four-clock study. |
| [Paired v1 and adaptive v2](../rl/RESULTS.md#paired-search-pilot-100--2500-ms) | Retired | Both used frozen neural estimates to schedule work and full scores to choose. The six-board pilots against A were inconclusive. |
| Full-settlement shortlist | Fixed-work study | Rechecking discarded cards changed the shortlist in about 61% of the fresh Vraag replay decisions. |
| Incumbent v1 | Retired | Compare each card with the current leader and stop when paired evidence rules it out. Superseded by the combined pruning trial. |
| [Incumbent v2](#incumbent-v2-against-rust-a) | Retired | Paired pruning in bidding and play drew the match 13/76/13. Only 26 of 102 boards were decisive. |

The [four-clock study](EVALUATION.md#four-clock-rust-a-comparison-seed-150427)
found the highest total score at the longest clock on its sample.
The [forecast audit](FORECAST_AUDIT.md) shows that the same action's
estimated success probability becomes more repeatable with extra time.
Systematic forecast gaps on rare bids remain a separate problem.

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
| Wider rank grouping | Consider gaps containing only publicly played cards after validating the adjacent-rank experiment. |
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

### Private deal sampling cost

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
declarers score individually. Reproduce the frozen table from the root
with a new output path and the same Rust build.

```sh
export CHOICES="$(mktemp -d)/choices.txt"
uv run --no-sync cargo test --release --locked --manifest-path rust/Cargo.toml --features rl --lib collect_choices -- --ignored
uv run --no-sync python -m experiments.fit_beliefs "$CHOICES" > "$CHOICES.rs"
diff rust/src/likelihoods.rs "$CHOICES.rs"
```

**Limitations.** The teacher uses bounded private search. It produced no
closed Miserie, Abondance 11 or 12, Solo or Solo slim choices. Those rows
borrow half the log ratios of open Miserie or Abondance 9 respectively.
This is a provisional approximation. The fit has no human labels.
Frequent ranks and repeated observations are correlated. The model
shrinks sparse counts toward zero and halves the combined log evidence.
It can never make a legal deal impossible. This compact statistical model
approximates action likelihoods. It does not encode every hand interaction.

**Test plan.** Use 102 new boards with four balanced rotations per board,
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
