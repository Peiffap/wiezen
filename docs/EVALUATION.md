# Comparing Wiezen players

## Reproduce a duplicate match

From the repository root, use a current native extension and fresh output paths.

```sh
uv sync --locked --reinstall-package wiezen-assistant
uv run python -m experiments.duplicate --boards 60 --workers 6 --seed 20261227 --output /tmp/wiezen-match.jsonl
uv run python -m experiments.ratings /tmp/wiezen-match.jsonl --steps /tmp/wiezen-steps.csv > /tmp/wiezen-match.md
```

The first command rebuilds the extension. The second runs actual games.
The third checks the recorded games and builds the report without rerunning
any simulations. Raw JSON lines contain a run header followed by one record
per rotation. The CSV separates every auction turn, unjoined Vraag and all
52 play positions. Output paths for raw data and CSV must be unused.

## Schedule and fairness

- A board is one shuffle with a fixed dealer and turned card. Seat 0 through
  seat 3 always start with the same four hands across its four games. Rotate
  the agents so that every player receives every starting hand once. Change
  opponent order between boards. Six boards cover all 24 assignments. Use
  multiples of six for a balanced comparison.
- A redeal gives everyone zero for this board. Keep it in the denominator
  to avoid selecting a different set of cards per agent. A swap or different
  auction is allowed to change what happens after the initial deal.
- Compare Rust players at 100 and 250 ms per play. Each game runs
  sequentially in one process with one Rayon worker. Use fewer concurrent
  games than physical cores. The app normally allows Rayon to use more cores.
  The deal seed and nominal budget are fixed. Actual search counts depend on
  timing, contention and the last batch. Repeating a run can change decisions.
- The same shuffle seeds each rotation. Search continues until trick 13 or
  until settlement is fixed. Search breadth varies. One draw can
  support many action evaluations, and late in play draws can repeat the
  same cards. Forced leads are recorded without a search. The current Rust
  player also skips single-card decisions. Use the multiple-option report
  when comparing effort between players.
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
of the current player at each budget played 240 more rotations. The search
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
