# Comparing Wiezen players

See [search performance](SEARCH_PERFORMANCE.md) for the current comparison,
[forecast audit](FORECAST_AUDIT.md) for sensitivity to the clock,
and the [rare contract investigation](RARE_CONTRACTS.md) for the preceding one.
Earlier results are in the [settlement audit](SETTLEMENT_AUDIT.md)
and [10× bidding audit](BIDDING_AUDIT.md).

## New candidate comparisons

Use the [long-clock match runner](../rl/README.md#long-running-comparisons)
for new Rust and neural strength tests. Each player gets at least one
second per card and 15 seconds per bid. Play at least 100 independent
boards, normally 102 with four seat rotations each. Keep this league
separate from the older studies below.

## Reproduce a historical duplicate match

From the repository root, use a current native extension and fresh output paths.

```sh
uv sync --locked --reinstall-package wiezen-assistant
uv run python -m experiments.duplicate --boards 60 --workers 6 --seed 20261227 --output /tmp/wiezen-match.jsonl
uv run python -m experiments.ratings /tmp/wiezen-match.jsonl --steps /tmp/wiezen-steps.csv > /tmp/wiezen-match.md
```

To compare four distinct thinking times with the same live Rust A engine,
use `--clocks-ms` in place of `--baseline`. The 48 boards below cover
all 24 seat orders eight times. A redeal scores zero without changing
the hands used in another rotation.

```sh
uv run python -m experiments.duplicate --boards 48 --workers 8 --seed 150427 --clocks-ms 50 200 500 1500 --bid-multiplier 15 --output /tmp/wiezen-clocks.jsonl
```

The default `--baseline current` uses the live policy as A. Both sides use bid evidence,
a finalist recheck and score-only auction continuations. Only B groups consecutive private
cards of one suit, both at the table and inside simulations. Each policy
plays at 100 and 250 ms. Use `--baseline control` for two live replicas at
each clock. Version 7 records `contract_ranks` and the card representatives.
The log's `comparison` describes the policies on the console, live
scoreboard and Markdown report.
For older logs the report recognizes known lineups from player settings.

Commit `08cd287` predates the shared ranking. Use that revision and its
matching extension for the original tie-break experiment. At that revision
`--baseline rust_a --bid-multiplier 10` selects the preceding comparison.
Use revision `84bee6f` for the shared ranking with the timing experiment.
Player suffixes A and B are local to a match.

The first command rebuilds the extension. The second runs actual games.
It automatically validates the rotations and writes `wiezen-match.report.md`
and `wiezen-match.steps.csv` beside the log. The optional third command
regenerates the analysis elsewhere without rerunning simulations.
Version 6 retries only a decision that exhausted its clock before a
complete comparison. It discards the empty search, restarts once from
the same position, seed and clock, and preserves every earlier choice.
`failed_attempt_seconds` records wasted time separately in that decision.
The report splits retries into bids and plays. Older logs marked full-game
retries with `timeout_retry`. A second empty search or other error leaves an
incomplete log and suppresses the final report. Raw JSON lines contain a run header followed by one record
per rotation. Open `/tmp/wiezen-match.live.html` while the second command runs. The
report updates in completion order and uses the same player order for
every game's scores. Each player cell includes that game's bidding and
card visits. The totals section gives averages per searched decision.
Version 4 logs include the estimate for every searched card alternative
and separate initial and rechecked auction values. Both versions of the
player share the same table cutoff. The log stops at settlement and
contains exactly four plays for each completed trick. Version 3 logs include every bid alternative and
write completed games immediately. The ratings tool restores rotation
order before validation. Tree visits count card positions traversed inside
private trials, including repeats, forced moves and work in discarded
comparisons. They exclude the outer game loop and the separate dealer
exchange decision. Archived runs of the retired fixed policy lack this counter.
The CSV separates every auction turn, unjoined Vraag and all
52 play positions. Output paths for raw data and CSV must be unused.

## Reading the post-match review

- Compare total points earned while declaring and defending alongside
  how often each player took those roles. Count both partners as declarers.
- The disagreement table compares decisions by different players on the
  same board in the same seat. It stops matching once a public bid or
  played card differs. Some positions occur more often than others.
- The Pass table uses actions actually taken. The alternatives table uses
  all chosen bids, even those later displaced. It includes the Pass forecast
  available to that player. The final score under an unchosen Pass remains
  unknown. Use `contract_forecasts` for success conditional on standing.
- Large differences or surprising failures warrant an inspection of the
  recorded tricks and, when useful, fresh samples with the public prefix
  held fixed. Keep these checks separate from the primary tournament.

## Faster iteration with unchanged clocks

Use `--boards 12` for a screening run. That plays 48 auctions covering
all 24 seating permutations twice. The default 60 boards covers them ten
times. Use fresh boards for confirmation. Keep all four rotations and
redeals, even for short comparisons. A screening run has wide uncertainty
and can easily miss rare bids.

The duplicate runner processes independent games concurrently. With no
`--workers` setting it uses half the logical CPUs, capped at four and
with a minimum of one. Use `--workers 1` for a serial control. Each game
still gets one Rust thread. On a busy or thermally limited host, running
more games concurrently can reduce the work completed inside every clock.
Avoid other CPU-heavy tasks, compare visits per second and inspect retries.
For fresh reports from existing logs use `experiments.ratings` alone.

### Runner timing check

One board with seed 615031 and the default 25× clocks took 95.73 s with
one worker and 24.55 s with four (3.90× speedup). Both used the same
four Troel rotations, one Rust thread per game, and no retries. This is
a short throughput check against serial execution. The 60-board audit
already used six parallel workers.

| Player | Bid visits, 1 worker | Bid visits, 4 workers | Card visits, 1 worker | Card visits, 4 workers |
|---|---:|---:|---:|---:|
| A 100 ms | 36.39M | 40.79M | 1.33M | 1.28M |
| A 250 ms | 90.24M | 99.21M | 3.54M | 3.31M |
| B 100 ms | 35.50M | 39.90M | 1.32M | 1.27M |
| B 250 ms | 86.80M | 97.01M | 3.54M | 3.30M |

These are averages per searched decision. All four sequences of played
cards differed. Three scores matched and the fourth partnership won 12
tricks in serial play and ten in parallel. Fixed clocks permit different
sample counts. Compare both work and score when changing concurrency.

## Schedule and fairness

- A board is one shuffle with a fixed dealer and turned card. Seat 0 through
  seat 3 always start with the same four hands across its four games. Rotate
  the agents so that every player receives every starting hand once. Change
  opponent order between boards. Six boards cover all 24 assignments. Use
  multiples of six for a balanced comparison.
- A redeal gives everyone zero for this board. Keep it in the denominator
  to avoid selecting a different set of cards per agent. A swap or different
  auction is allowed to change what happens after the initial deal.
- Compare Rust players at 100 and 250 ms per play. Bidding gets 2.5 and
  6.25 seconds respectively, including the unjoined decision. Change this with
  `--bid-multiplier` (default 25, tournament bids limited to 50–120000 ms).
  Each game runs
  sequentially in one process with one Rayon worker. Use fewer concurrent
  games than physical cores. The app normally allows Rayon to use more cores.
  The deal seed and nominal budget are fixed. Actual search counts depend on
  timing, contention and the last batch. Repeating a run can change decisions.
- The same shuffle seeds each rotation. Search continues until trick 13 or
  until settlement is fixed. Search breadth varies. One draw can
  support many action evaluations, and late in play draws can repeat the
  same cards. Forced leads are recorded without a search. The current Rust
  player also skips single-card decisions. Use the multiple-option report
  when comparing effort between players. Card draw counts include attempted
  batches. Candidate evaluations and bid samples count completed comparisons
  only. Neither measures inner tree nodes.
- The report verifies all starting hands, seats, card ownership, turn order,
  follow suit, forced openings, trick winners and final scores. A missing
  rotation makes the report fail.

## Score and rating

For each player track average personal points per deal and the fraction of
deals with positive settlement. The two can disagree because a costly missed
contract can outweigh several small wins. A neutral seat gets zero. Measure
forecast quality by comparing the player's first auction decision to their
eventual points and whether they gained points. The Brier score averages
squared probability errors for the latter event. Lower is better. The
opponent model and subsequent decisions affect these diagnostics.

For ratings, first total each player's points over the four games of the
board. Compare all six pairs on those totals. Award one for a win, half for
a tie and zero for a loss. Fit the Bradley–Terry probabilities

```text
P(i beats j) = 1 / (1 + 10 ^ ((rating_j - rating_i) / 400))
```

Each pair gets one additional draw for stability. The field average is
1500. Fit all results together to avoid dependence on game order. The
scale is relative to this field. A 100-point lead predicts about 64% of
the paired comparison points under this model. It says nothing directly
about the chance of making a particular contract.

For uncertainty, resample entire shuffles with replacement 4,000 times and
report the 2.5th and 97.5th percentiles of the paired differences. Games
sharing cards and the six comparisons from a board are dependent. Treat
close Elo rankings as provisional. A speed advantage alone is insufficient
evidence of a stronger policy.

## Future Rust comparisons

Keep a named baseline build and stable opponent configurations. Compare
variants at equal budgets and record the engine revision, configuration,
machine and seeds. Use fresh boards for confirmation after tuning. Keep
the same anchor opponents when extending the rating pool. Vary only the
bidding policy or only the card policy when attributing an improvement to
one phase. Compare paired points alongside positive-score rate and forecast
error. Avoid repeatedly stopping a match when an interim lead looks large.

## Diagnosing a forecast gap

Run `uv run python -m experiments.ratings /tmp/wiezen-match.jsonl --replay`
to compare each pair of players and replay the recorded independent contracts.
This diagnostic uses the previous deterministic Rust policy. The current
private search is evaluated through the tournament and the review screen.

Start with the exact cards and contract used in play. Run the quick card
policy once. Then fix the first played card and let the policy finish the
hand. Repeat with two recorded cards, then three, through card 52. Record
how the number of successful declarations changes on each substitution.
This accounts for interactions in play order. It does not isolate a causal
effect or tell a live player which hidden cards to assume.

In the 60-board benchmark with the original policy, open Miserie bids that
stood averaged 72.2% predicted success. The quick policy on the actual hands
made 70 of 111 declarations. The players searching again at each turn made
29. Replacing defender plays accounted for a net reduction of 92 successes
along the replay paths, offset by 51 from the declarers' own decisions.
Piccolo went from 52 of 85 to 29. This points to a gap in simulated card
play even with the deal and contract held fixed.

Rust at 100 ms outscored Rust at 250 ms on 13 boards, tied on 37 and lost
on 10. Its lead of 1.88 points per deal had a paired 95% interval from
−0.48 to +4.50. The observed lead does not establish a stronger time budget.

## Open Miserie diagnosis and policy change

In game 29 the declarer led K♣. The next two plays were 7♣ and Q♣. The
last defender held A♣ and 4♣ in clubs. The old quick policy spent the ace
to take the trick. The tournament player played the four, leaving the
declarer with the trick and an immediate failure. The regression test
`leave_the_exposed_king_winning` preserves this decision.

The original 72.2% forecast combined two engines and two short budgets.
To compare the policies at equal time, rerun the Rust auction from each
of the 111 historical open bids that stood. Rotate each actor to seat zero,
use their starting hand, the dealer, turned card, anonymous declaration
and preceding bids. Do not supply future exposed hands. Select the open
bid's conditional success estimate even when another bid now ranks first.

The check used one second per bid, one Rayon worker per search, four
concurrent searches and seed `20261227 + shuffle_block * 10007 + bid_index`
with zero-based indices. The reference outcomes are the original 29
successes in 111 declarations (26.1%).

| Rust revision | Mean bid forecast | Brier score | Times open ranked first | Quick policy successes on actual hands |
| --- | ---: | ---: | ---: | ---: |
| `9acb0ab` | 66.4% | 0.378 | 90 | 70 |
| `36f4167` | 29.3% | 0.185 | 21 | 47 |

The final column fixes the contract and the actual hands and uses the
quick policy throughout. The forecast column samples possible hands and
auction responses. Those two quantities answer different questions.

These hands were selected by the original agents and also informed the
policy change. The replay measures how forecasts changed on known examples.
Validate win rates and calibration on fresh shuffles before making strength
claims. Piccolo remains a separate calibration problem.

## Bounded private search results

The first two matches used the **same 30 fresh shuffles**, seed 170173.
Each lineup played four rotations per shuffle, for 120 auctions per match.
The comparison ran with six workers, one Rayon thread per game, in release
mode. Search and lineup revisions were `b48ee0a` and `e671fea`. A later
change shared dealer exchange search with the tournament. The new Rust
player was never a dealer declaring closed Miserie in either match.

The Python comparison was retired after these measurements. Reproducing
those historical lineups requires revision `e671fea` and its matching binary. Change the board count and seed to match the
experiment and give each run fresh file paths. Timing can change decisions.

| Comparison at equal time | New Rust points/deal | Baseline points/deal | Paired gain [95% interval] | Positive outcomes, new vs baseline |
| --- | ---: | ---: | ---: | ---: |
| Previous Rust, 100 ms | +3.01 | −2.83 | +5.83 [+3.90, +7.90] | 56.7% vs 33.3% |
| Previous Rust, 250 ms | +1.41 | −1.59 | +3.00 [+0.93, +5.13] | 47.5% vs 38.3% |
| Python, 100 ms | +2.27 | −4.24 | +6.52 [+3.37, +9.38] | 50.8% vs 30.0% |
| Python, 250 ms | +2.81 | −0.84 | +3.65 [+1.52, +5.78] | 54.2% vs 38.3% |

Differences use unrounded scores. Against previous Rust, the new players
earned +271 and +207 points as defenders and +84 and −34 as declarers
at 100 and 250 ms respectively. The rest came from partnership seats.
Previous Rust lost 406 and 365 points declaring. The experiment changes
bidding, sampling and play together. It cannot attribute the gain to a
single component. In the previous-Rust lineup the new 100 ms player led
its 250 ms counterpart by 1.60 points per deal. Against Python the 250 ms
player led by 0.53.

### Work per decision

These means count outer deals for decisions with multiple legal options.
The private player also performs smaller searches within each trajectory.
An action evaluated on a deal counts once even if two bids share the result.
Distinct positions and private trial counts were not instrumented.

| Lineup | Player | Bids 100 ms | Bids 250 ms | Plays 100 ms | Plays 250 ms |
| --- | --- | ---: | ---: | ---: | ---: |
| Rust comparison | Previous Rust | 451.2 | 3,321.3 | 1,268.4 | 4,091.6 |
| Rust comparison | New Rust | 31.4 | 79.2 | 777.8 | 1,959.1 |
| Python comparison | Python | 7.7 | 19.7 | 180.3 | 473.1 |
| Python comparison | New Rust | 33.6 | 91.1 | 895.3 | 2,124.1 |

### Isolating time

With `--baseline rust --boards 60 --seed 221178 --workers 6`, two copies
of the earlier private player at each budget played 240 more rotations. The search
was revision `2bc5df6`. The same-engine lineup and pooled analysis are
available from `fef4a23`. Each budget gets eight observations per shuffle.
Combine the copies before resampling the 60 shuffles.

| Measure | 100 ms | 250 ms |
| --- | ---: | ---: |
| Points over 480 seat results | −74 | +74 |
| Positive scores | 101 (21.0%) | 113 (23.5%) |
| Mean outer deals per bid | 22.2 | 56.0 |
| Mean outer deals per card decision | 998.1 | 2,450.9 |
| Median outer deals per card decision | 116 | 290 |
| Median outer deals on trick one | 41 | 99 |
| Mean root action evaluations per card decision | 2,155 | 5,139 |

The paired 250 ms advantage was +0.31 points per deal [−0.18, +0.77] and
+2.50 percentage points for positive outcomes [+0.21, +4.79]. More search
clearly increased work. The points result remains uncertain. Card counts
vary widely because score cutoffs and short endings make some draws cheap.

**129 of 240 auctions ended in a declined unjoined Vraag.** All rotations
redealt on 25 of the 60 shuffles. Retain them in the comparison. The inner
bid model assumes the contract stands, even though the outer auction can
end with the asker declining. Test that assumption independently.

Forecast calibration remains open. On the all-Rust table, 19 standing
Piccolo bids averaged 56.0% predicted success and made 6 (31.6%). Only
two open Miserie bids stood. These small, selected samples cannot establish
reliable probabilities. See the [experiment backlog](EXPERIMENTS.md).

## Forecast audit before replacing the random leaves

The 60-shuffle Rust-only log (seed 221178, engine before the tree change)
has 111 played deals and 129 redeals. The archived logs store bid-level
points including overcalls, and conditional win probability only. We
reconstructed conditional points in an isolated checkout of `37adca5`.
For each recorded decision, rotate the bidder to seat zero, replay the
prefix with the original seed `shuffle_block * 10007 + bid_index`, and
stop after the recorded number of draws on one worker. All 111 overall
expected scores matched within 0.0000001. All stored conditional win
probabilities matched exactly. No future cards entered these bid estimates.

Each row uses the deciding seat's own points, conditional on playing the
contract. Use the joiner's decision for joined Vraag, the final accept
decision for Vraag alone and the caller's pass conditional on Troel
surviving. For Troel we added that conditional counter to the replay.
All independent declarations here were single. The number of distinct
shuffles shows how often observations repeat the same cards.

| Contract | Deals | Shuffles | Predicted made | Made | Predicted points | Actual points |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Vraag alone | 13 | 6 | 81.6% | 11/13 (84.6%) | +5.69 | +5.54 |
| Vraag + meegaan | 39 | 11 | 89.2% | 32/39 (82.1%) | +2.11 | +1.21 |
| Abondance 9 | 4 | 1 | 60.7% | 3/4 (75.0%) | +3.22 | +7.50 |
| Piccolo | 19 | 11 | 56.0% | 6/19 (31.6%) | +1.77 | −5.53 |
| Miserie | 6 | 3 | 76.1% | 4/6 (66.7%) | +10.98 | +7.00 |
| Open Miserie | 2 | 1 | 66.7% | 2/2 (100%) | +14.00 | +42.00 |
| Troel | 28 | 7 | 71.7% | 23/28 (82.1%) | +3.02 | +7.86 |

Abondance 10–12, Troela, Solo and Solo slim had no played observations.
These are selected bids on repeated hands. Treat them as diagnostics.

### Piccolo

- The selected bids averaged 23.8 standing samples. On the same public
  prefixes, 256 fresh outer draws per bid (seed offset 87514049) produced
  41.3% and −2.62 points. Picking the highest of many noisy estimates can
  select favorable errors. More draws with an independent seed reversed
  the sign of the estimate on this set.
- Fix the contract and replay each actual deal 256 times with the old
  private policy, seeds 0–255. Success averaged 45.9%. Even with the actual
  cards, the simulated continuations beat the observed 31.6%. This comparison
  changes both opponents' and declarers' choices. The two gaps are not additive.
- Two failures took zero tricks. Eleven took at least two. Defenders ducked
  14 of 17 opportunities to leave a one-trick declarer winning when they
  could also have overtaken. In game 233, trick four, the declarer led C10.
  Two defenders could take it and instead played C7 and C9. A random
  finish can incorrectly rescue the declarer. Four private draws frequently
  tie on the same flat payout. The small sample cannot establish a true rate.

### Vraag

Of 207 asks, 26 were overcalled, 39 joined and 142 left alone. Of the 142,
only 13 accepted. The other 129 account for every redeal. In 174 asks
there were no simulated standing outcomes, including 35 of the 39 real
joins. The old reply search valued passing as though the asker must play
alone. A weak asker then looked profitable to defend against. The outer
auction let that asker decline, so the simulated gain could never occur.
The correction must value the option to redeal from the asker's own
information and preserve the chance that a strong asker accepts. Giving
Pass a constant zero would miss strong hands.

## Full-depth private tree results

The same 60 shuffles (seed 221178, six processes, one Rayon thread each)
produced 240 auctions. All original hands, dealers and turned cards matched
the [earlier audit](#forecast-audit-before-replacing-the-random-leaves).
The run used the tree and timing parameters of `ff4604b` at both clocks.
A short-budget branch in the test build was never used in this match and
was removed before commit. The bid budget was tripled, and both auction
replies and card search changed. This measures the combined system.
Use fresh boards to verify any improvement.

### Conditional results

Count individual declarations in simultaneous contracts and one result
per partnership. Use the same deciding seats as in the earlier audit.
All attempts have both forecasts. Points are personal, per declaring seat.
For simultaneous contracts an individual's points also depend on the
other declarers. Repeated rotations and co-declarers are correlated.

| Contract | Attempts | Shuffles | Predicted made | Made | Predicted points | Actual points |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Vraag alone | 5 | 3 | 94.0% | 4/5 (80.0%) | +11.27 | +10.20 |
| Vraag + meegaan | 18 | 8 | 86.2% | 15/18 (83.3%) | +1.87 | +1.44 |
| Abondance 9 | 10 | 4 | 71.9% | 2/10 (20.0%) | +6.58 | −9.00 |
| Piccolo | 49 | 17 | 61.0% | 15/49 (30.6%) | +3.53 | −5.82 |
| Abondance 10 | 2 | 1 | 64.9% | 0/2 | +5.36 | −18.00 |
| Miserie | 38 | 13 | 63.7% | 9/38 (23.7%) | +6.32 | −9.58 |
| Abondance 11 | 4 | 2 | 72.2% | 0/4 | +10.67 | −24.00 |
| Open Miserie | 14 | 7 | 63.1% | 2/14 (14.3%) | +11.03 | −30.00 |
| Troel | 27 | 7 | 72.3% | 22/27 (81.5%) | +3.28 | +7.78 |
| Solo | 2 | 1 | 65.4% | 0/2 | +23.08 | −75.00 |

No Abondance 12, Troela or Solo slim was played. Several rows represent
only one or two distinct shuffles. These data do not establish population
rates. The large errors extend beyond Piccolo.

### What changed for Piccolo and Vraag

- Of 34 Piccolo misses, 33 took at least two tricks and one took zero.
  The selected bids averaged 32.7 standing samples. For each of the 49
  declarations, reconstruct the public prefix, rotate to the bidder's seat,
  retain that bid's clock and add 87514049 times 1, 2 and 3 to its original
  seed. Record the Piccolo row regardless of what ranks first. All 147
  repeats returned a forecast. The means fell to **48.9% and −0.20**.
  Only 60 of 147 repeats still ranked Piccolo first. Noisy selection is a
  material source of optimism. The remaining gap to play may include
  shallow simulated defense, different bidding behavior, repeated hands
  and ordinary sampling error. The repeat cannot isolate these effects.
- The shorter-clock declarers made 4/26 Piccolos against 63.9% predicted.
  The longer-clock declarers made 11/23 against 57.8%. They chose
  different bids on different hands. For the 11 combinations of shuffle,
  declarer and co-declarer group represented at both clocks, average the
  repetitions within each combination first. The corresponding success
  rates were 9.1% and 40.9%. Opponent assignments vary. Both splits are
  descriptive and the sample is small.
- Of 147 asks, 53 were overcalled before a join, 18 were joined and 76
  reached a solo decision. Five accepted and 71 declined. Six other deals
  passed out. Declined solo alternatives averaged 4.1% predicted success
  and −20.72 points. Accepting more weak solos would be expensive under
  that model. Their actual outcomes are unknown.
- Every ask now had at least one simulated standing result, up from
  33/207. The average predicted standing rate was 24.5%, compared with
  23/147 (15.6%) in play. Redeals fell from 129 to 77, but actual joins
  also fell from 39 to 18. More overcalls and fewer asks both contributed.
  The lower redeal count alone cannot validate the reply model.

### Time and strength

| Card / bid clock | Points over 480 seats | Positive | Mean draws per bid | Median draws on trick one | Mean draws per searched play |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 / 300 ms | −406 | 173 (36.0%) | 26.2 | 18 | 283.1 |
| 250 / 750 ms | +406 | 203 (42.3%) | 55.6 | 33 | 584.7 |

Pooling the two replicas per budget and resampling whole shuffles, the
longer clocks gained **1.69 points per seat per deal** (95% interval +0.25
to +3.32) and 6.25 percentage points in positive scores (+1.46 to +11.25).
Both clocks changed together. A factorial comparison would be needed to
isolate the extra bidding time. Cheap settled outcomes inflate mean counts.
Median draws over all searched card decisions were 21 and 35.

The measured call exceeded its budget for 7/1,096 bids and 36/6,711 plays.
The largest excesses were 49.01 and 59.02 ms respectively. This local run
overlapped builds and tests. The controller discards incomplete comparisons
but cannot force the operating system to schedule the worker on time.

### Deadline follow-up

With one worker and two boards (seed 371227), five of 79 measured
decisions exceeded the original budget. The revised clock deducts Python
validation time before dispatch and reserves 10% of the remaining budget,
up to 15 ms, inside Rust. The same seed then produced 40 bids and no
played games. To exercise card decisions as well, use two additional
shuffles with compulsory declarations (seed 221225). Those produced 32
bids and 318 searched plays. **All 390 calls** across both follow-up runs
finished within budget. The card means were 88.9 and 233.6 ms. These are
timing checks with one worker. The entire six-worker match has not been
repeated with the revised margin, and elapsed-time limits remain best effort.

## Compare A and B on identical decisions

For an A/B log from version 4 onwards add `--comparisons /tmp/wiezen-options.csv` to the
ratings command. This writes one row per option on decisions with matching
boards, seats, public prefixes and clock. The turn is one-based within bid
or play. Seats are zero-based. Unjoined decisions are in the raw log and
the Vraag analysis. Card matches also require the same contract, exchange,
refusals and previous plays. A pair stops matching once its histories diverge.
The wider the disagreement in the auction, the fewer comparable card turns.

The `ev_a` and `ev_b` columns are personal points for the named option.
`made_a` and `made_b` are conditional contract probabilities. Both
versions expose their initial values, recheck status, standing sample
counts, effective deals and conditional points. When `confirmed_a` or
`confirmed_b` is false the corresponding option received only an initial
estimate. The two result columns always describe the actual choices in
the named games. They give no direct observation of a hypothetical play.

The matched forecast table uses `played_a` and `played_b`. Each identifies
a chosen bid that stood for that seat with that exact trump, or a join
that stood. Compare both estimates against the actual result for the
indicated version, including when its counterpart passed. Two identical
choices can give two rows with different outcomes. Shared individual
declarations, unjoined decisions and missing pairs are excluded here.
The separate contract table includes all played contracts. Matched
forecasts are selected by actual play and by overlapping prefixes, so
these comparisons remain descriptive.

## Four-clock Rust A comparison, seed 150427

At `6ca0038` the same Rust A policy played 48 boards with four rotations
and 15× bidding time. Every player held every hand once per board and
each of the 24 seat assignments occurred eight times. The final audit
checked all 192 games, including legal play, cards, settlement and the
original deal for each rotation.

| Card / bid ms | Points | Relative Elo | Points declaring / defending | Mean bid visits | Mean card visits | Median full draws with ≥7 moves |
|---|---:|---:|---:|---:|---:|---:|
| 50 / 750 | −127 | 1453 | −99 / −28 | 3.85M | 0.22M | 4 |
| 200 / 3000 | −63 | 1502 | −59 / −4 | 15.58M | 0.93M | 15 |
| 500 / 7500 | +23 | 1507 | −9 / +32 | 39.03M | 2.46M | 37 |
| 1500 / 22500 | +167 | 1538 | +99 / +68 | 117.17M | 7.52M | 77 |

Visits count repeated positions in private search. The means cover
searched decisions, including the unjoined Vraag decision for bids.
Six of the 980 card decisions with seven or more moves reached 120
effective samples for the winning card. None eliminated a candidate.
See the [short lookahead study](EXPERIMENTS.md#short-lookahead-and-paired-pruning-pilot).

The 1,500 ms player outscored the 50 ms player by 1.53 points per game
(95% paired board bootstrap interval +0.01 to +3.07), the 200 ms player
by 1.20 (+0.06 to +2.42), and the 500 ms player by 0.75 (−0.48 to
+2.03). These are exploratory pairwise intervals. Elo compares board
totals inside this field. Longer clocks improved the observed ordering
but adjacent clocks are hard to distinguish.

Eight games ran concurrently with two training runs and other local
work. The retained games include five individual search retries. Eleven
other games exhausted both attempts at a card decision. We replayed
only these rotations, four at a time, retaining the original clocks, seeds
and seat assignments. The log marks games 28, 34, 41, 50, 98, 116, 125,
145, 149, 167 and 190. Removing their entire boards leaves 37 boards
with totals −91, −11, +3 and +99 in ascending clock order. The longest
versus shortest interval widens to −0.31 to +2.97. Concurrent scheduling
affects available work, especially at short clocks.

### Where the points came from

- The longest clock earned +75 in Piccolo and +63 in closed Miserie,
  including defense. It declared Piccolo six times and succeeded four
  times. The other clocks made 7/18, 5/13 and 4/10 respectively. The
  500 ms player earned +56 in Troel but lost 33 elsewhere.
- On board 15, after the same first Vraag, the same hand became Piccolo
  twice and Miserie twice. The 1,500 ms and 500 ms players chose Miserie
  and earned +21 and −21 respectively. Removing this board alone reduces
  the longest versus shortest margin to 1.20 [−0.19, +2.61].
- On board 28 each player declared Piccolo with the same hand. Only
  the longest clock won. It took the first trick with the ace of hearts
  and shed the king of diamonds under the ace on trick five. The other
  three took a second trick. The defenders also changed their cards.
- Pooling clocks, Piccolo forecast 57.6% success and +2.51 points against
  42.6% and −1.81 realized. Closed Miserie forecast 61.8% and +5.00
  against 45.5% and −1.91. Joined Vraag was much closer at 83.2% and
  +1.78 against 85.7% and +1.86. Repeated hands limit the sample.

### Vraag and Pass

Of 151 asks, 21 found partners and 42 were overcalled before a join.
The remaining 88 askers played alone twice. All 86 redeals came from
declining to play alone. The 86 initial asks averaged +0.37 against
−0.36 for Pass, with Pass below zero 68 times. Once unjoined, playing
alone averaged a predicted 8.1% success and −19.26 points against zero
for a redeal. Declined outcomes are unobserved.

In game 34 the asker held five clubs including the king and both red
aces with clubs turned. Asking was estimated at +2.34 against −0.17
for Pass. After both remaining seats declined to join, playing alone
was estimated at −0.34. The initial comparison allows a partner or
redeal, while the final choice only allows solo play or zero. Audit the
predicted response to Vraag and the conditional strength of hands after
passes before changing any bidding thresholds.

### Replaying the declined hands

We then forced Vraag alone on those 86 declined rotations (44 unique
board and asker combinations on 27 boards). For each, the correct leader
chose one card using normal advice with 500 ms and only public information
plus their own hand. We held that lead and the recorded hands fixed for 32
continuations using the Rust review kernel with eight private draws per
actor. Lead seed was 1234567 + 1024 × game number, followed by the next
32 seeds. These simulations use the same search family as the forecasts.
They do not recreate every player's tournament clock.

The asker made five tricks or more in 274 of 2,752 continuations (10.0%).
Mean payout was −18.92 against the forecast −19.26 and the observed
redeal payout of zero. Only games 3, 4 and 155 had positive simulated
means, representing two different hands. Game 34 made 13/32 with mean
−5.63. These fixed-deal replays support declining most of these asks.
They cannot establish whether those same hands should have asked in
the first place or what an unchosen Pass would have earned.

## Private position benchmark

Use the same private decisions to screen changes before paying for a full
match. Keep [duplicate boards](#new-candidate-comparisons) for Elo and for
confirming that a better decision score transfers to live opponents. An
engine can change the auctions and positions it encounters in real play.

### Development pilot

The local `tournament_results/reopen-league/positions-pilot/` separates
48 legal replays from the review estimates already collected in
`probes-007/timed.jsonl`. Each of 16 deals contributed three decisions.
All use the current reopening auction. The frozen 2,700,032-deal network
had 15 seconds per bid and 1 second per card. The Rust full rollout
reviewer had 60 seconds and 10 seconds, respectively.

| Decision | Same move | Mean estimated gap in seat points | Loss of at least one estimated point |
|---|---:|---:|---:|
| First reply to Vraag | 13/16 | −0.71 | 2/16 |
| Reply after passing | 11/16 | −1.35 | 4/16 |
| Lead in joined Vraag or Piccolo | 2/16 | −0.46 | 1/16 |

The gap is the reviewer's estimate for the network's move minus its
estimate for the reviewer's move. Bids use initial all-action values for
both choices, even when the final selection uses a second search. This
small, constructed sample illustrates why exact agreement alone can
mislead. Exclude these deals from future confirmation sets.

### Reproducible position library

Run from the root with the app wheel installed. Use a fresh directory
for generation. Review and candidate jobs can run concurrently in
separate processes. Open the directory's self-refreshing `index.html`.
For a paused job repeat its command with the original build and settings.

```sh
export RAYON_NUM_THREADS=1
D=tournament_results/positions-001
uv run --no-sync python -m experiments.positions generate "$D"
uv run --no-sync python -m experiments.positions review "$D" --workers 2
uv run --no-sync python -m experiments.positions confirm "$D" --workers 2
uv run --no-sync python -m experiments.positions run "$D" --workers 1 --name full --limit 150
uv run --no-sync python -m experiments.positions run "$D" --workers 1 --name grouped --engine contract_ranks --limit 150
uv run --no-sync python -m experiments.positions report "$D"
```

- The library has 1,000 bidding decisions including unjoined Vraag and
  2,000 card choices, each from its own deal. The first 2,000 mixed cases
  are for development. Reserve the other 1,000 for confirmation. The
  reviewer may label them in advance. Candidates default to development.
  To continue a capped development run, repeat its command with
  `--extend` and a higher limit, or omit `--limit` to finish that split.
  This preserves earlier results and requires identical builds and settings.
  Use a **new run name** with `--split holdout` for shortlisted changes.
- Keep the 1,400 ordinary histories separate from 1,600 constructed
  stress cases. Ordinary play uses a bounded Rust policy and a legal
  decision filter, so its contract mix need not mirror human tables.
  Constructed cases exercise reopened auctions, suit raises, simultaneous
  contracts, swaps, refusals, voids, exposed hands, defense and rare bids.
  The first cases cover every scenario before shuffled sampling continues.
  Use `--split diagnostic` for 32 forced moves and 16 exchanges. These
  test correctness and timing without a score label.
- Rust replays the prefix, verifies the observation and searches from the
  acting seat. Python checks the actor, legal actions and other metadata.
  Only the harness sees the original deal seed. Candidate streams are
  paired by case and independent of the deal, review and confirmation.
  Archive `manifest.json`, `cases.jsonl`, settings and outputs together.
  A resume rejects a changed library, auction version, native binary or
  configuration. Preserve the actual wheel for long runs. The writer lock
  uses POSIX flock. Completed JSON lines survive interruption.
- Run confirmation after the first review finishes. It repeats every
  tenth case plus a subset of close calls on separate draws. Keep both
  estimates. The fresh-deal comparison fixes the original player and
  reviewer choices and values both on confirmation draws. This reduces
  the advantage of choosing the highest noisy review estimate. The
  confirmation subset overrepresents close calls. The reviewer prices
  all legal actions on common hidden deals without root elimination or bid shortlisting. These estimates
  share the engine's model assumptions and have sampling error.
- To compare sampling methods, run `--engine stratified` against
  `rust_a` and `--engine stratified_ranks` against `contract_ranks`.
  Use the same binary and clocks for each pair. The report holds rank
  grouping constant in these comparisons. Fixed draw limits also work
  with both samplers. Expect different choices when the samples change.
- To isolate implementation costs use `--fixed 16` with `rust_a` or
  `contract_ranks` on both builds. Set distinct names. Timed runs can
  also use `incumbent_v1` or `incumbent_v2`. Fixed work disables the
  clock and controls the maximum number of draws. Forced and resolved
  situations can use less. Check decisions, values and counts for parity.

### Reading the dashboard

The top row explains each player and its clock. A **full rollout**
continues a sampled deal until the payout is settled. Consecutive rank
grouping shares that method and searches one representative of an
uninterrupted run of private ranks. Deep review uses the same information
with a longer clock to score every option. Confirmation repeats selected
positions using independent samples.

Choose **Bidding**, **Unjoined Vraag**, **Card play**, **Forced moves**
or **Exchange** above the results. Each table shows only that decision
type. The last two switch to diagnostic cases. Choose a position set to
separate ordinary play from constructed cases.

Each comparison has its own **Table / Graph** switch. In **Decision
quality**, point gaps are signed and thin lines show approximate 95%
intervals across deals. In **Search speed**, select one metric at a time.
The 1× line on ratio charts marks equal performance. **Choices** groups
bid rates by contract and shows how often each was available. **Coverage**
shows counts. Missing estimates are omitted. Selections survive automatic
refresh. Opening an explanation pauses the page until you click
**Resume updates**. Searches continue while the page is paused.

**Deep review** summarizes every reviewed auction decision in the selected
position set. Share of bids divides by all those decisions, including
passes. Chosen when legal divides by opportunities for that bid, counting
multiple suits only once. An action can be overcalled. Compulsory Troel
and Troela are outside this count.

Below the summary, the board table follows the selected decision type.
Search by the original zero-based board index within this selection.
The highlighted move is the recorded choice. Each legal option shows
the acting seat's estimated points and P+ in descending order of expected
points. Graphs scale each board independently. Forced moves and exchanges
have no per-option estimates. Searching or scrolling inside the table
pauses refresh so the board stays in view. Confirmation draws stay separate.

Visits count inner card positions, including repeated states and work
interrupted at the deadline. Draws count completed outer samples, shared
across actions. Evaluations count completed action searches. Search
rates divide totals by summed native search seconds. Wall time includes
the native replay and Python call. Compare matched cases because late
play and settled outcomes can have very different costs per sample.
A speedup can also come from searching fewer positions per decision.

EV is expected settlement for the acting seat. P+ is its probability of
gaining points, which differs from declarer success. Optimism compares
the player's estimate to deeper review **for that same move**. The
decision gap instead uses the reviewer's values for both moves. A small
gap can make a disagreement unimportant. The noise check uses 1.96
paired standard errors on shared draws. It is descriptive after selecting
the winner. Bid frequencies divide choices by legal opportunities, once
per level even with several legal suits. Compare on matching scenarios.
Record realized points and Elo separately in duplicate matches.

### Scoring a change

1. **Implementation speed.** Give both builds identical draws, random
   streams and work limits. Verify equivalent decisions, values and counts.
   Alternate execution order. Report elapsed time and visits per second
   separately for bidding and play.
2. **Decision quality.** Freeze a higher-budget review of every legal
   action, sharing hidden hands across alternatives. Use 60 seconds per
   bid and 10 per card for the first pass. Use separate random draws to
   confirm close or high-impact decisions and check a random subset twice
   to measure reviewer noise. Keep estimates, sample counts, uncertainty,
   reviewer build and seeds separate from candidate inputs. An unreviewed
   action has no score. Never assign it zero.
3. **Equal clocks.** Compare both builds at 15 seconds per bid and 1 per
   card. Average the reviewer's estimated points for the new choice minus
   those for the previous choice, paired by deal. Include a 95% interval
   over deals, frequency of losses of at least one point, hidden deals
   per second, completed continuations and deadline overruns. Show exact
   agreement as a secondary metric. Give verified equivalent moves equal
   credit. Run a smaller check at target clocks with independent deeper
   review. Keep unresolved comparisons visible.
4. **Promotion.** Check the untouched set once per shortlisted change.
   Refresh it after repeated use. Confirm gains against real opponents
   on new duplicate boards. A deep search can share biases with a player
   and does not establish optimal play. Only label a decision solved when
   it has an exact proof from the actor's available information.

The first review costs about 22.2 single-worker hours at full
budgets. An equal-clock pass for one build costs about 4.7 hours. Reuse
the frozen reviews across builds. First run a balanced subset for cheap
screening, then evaluate the full set for promising changes. Measure
actual throughput before estimating elapsed time under parallel load.

### Three disagreements from the first development screen

On library `bec929d7473b` with reviewer `b4e0113a1605`, we picked three
unusually large gaps from the first 34 completed reviews and froze the
full-rollout player's one-second choice and the reviewer's ten-second
choice. We repeated the ten-second review with four independent streams
(`62 * 2**56 + 1000 * repeat + id`, repeat 0 to 3). The table shows
expected seat points for the player's card minus the original review
card. Keep these exploratory repeats separate from the planned
confirmation sample.

| Case and decision | Player | Review | Initial | Four fresh gaps |
|---|---|---|---:|---|
| 25, open Miserie declarer follows ♣8 and ♣9 | ♣7 | ♣4 | −6.77 | +4.91, −4.64, −1.74, +3.67 |
| 23, defense after a refused swap | ♦4 | ♦7 | −0.95 | +0.69, −0.44, +0.50, −0.25 |
| 0, defender leads trick three in Piccolo | ♥J | ♦2 | −0.67 | −0.32, −0.12, −0.32, −0.23 |

In case 25 the exposed hand holds ♣4 through ♣7. All four lose to
the current trick and no opponent holds a rank between them. The
original review had only 211 hidden draws and picked the highest
estimate among six options. The four repeat picks were ♣7, ♣6, ♣5
and ♣5. Inspect rank-dependent exploration and sample variance before
attributing any point loss to the original move. In Piccolo the
reviewer's original card consistently outscored the player's on fresh
draws, though none of the repeats ranked it first. These cases were
selected for disagreement, so they cannot measure a population effect.

### Comparing opponent inference

From the repository root, use the RL environment with the rebuilt Rust
extension on its import path. Neither contestant uses a network. Give
each match a fresh directory and a disjoint seed range.

```sh
export RAYON_NUM_THREADS=1
export PYTHONPATH="$PWD"
mkdir -p "$RUN"
rl/.venv/bin/python rl/evaluate.py --engine inference --reference live --reference-engine uniform --trace --boards 102 --workers 4 --seed "$SEED" --bid-ms 15000 --card-ms 1000 --output "$RUN/games.jsonl"
```

Run `rl/.venv/bin/python rl/match_dashboard.py "$RUN" --boards 102`
in parallel. Omit `--reference-engine uniform` to compare against the
current Rust anchor. In the position benchmark, use distinct names with
`--engine uniform` and `--engine inference` and the same compiled extension.
The saved prefix replays all preceding auction actions, exchanges and
played cards. Earlier bids stay available even when overcalled. A changed
prefix must match the saved observation fingerprint before search.
