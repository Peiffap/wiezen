# Bidding with ten times the card budget

> Historical experiment. Use the [current evaluation guide](EVALUATION.md) for new runs.


The Rust search policy is the baseline from `42bb38c`. The match used the
counter and logging changes in `38d5014` and the review in `d9c743a`. Run
`experiments.duplicate` with 60 boards, six workers, seed 221178 and
`--bid-multiplier 10`. Both 100 ms players bid for 1 second. Both 250 ms
players bid for 2.5 seconds. Each process used one Rayon worker.

All 240 rotations matched the [earlier 3× match](EVALUATION.md#full-depth-private-tree-results)
in hands, dealer, turned card and player assignments. The earlier match
preceded the timing reserve adjustment. Timing, instrumentation, load and
later decisions differ. This is a repeat diagnostic on known boards.
A direct comparison of 3× and 10× at a fixed card clock still needs a
mixed lineup on fresh boards.

## Where the points went

| Player | Points | Declaring | Defending | Positive | Pass | Ask | Join | Piccolo | Closed | Open | Abondance | Solo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 ms A | −243 | −283 | +40 | 79 | 176 | 40 | 8 | 11 | 10 | 1 | 4 | 1 |
| 100 ms B | −71 | −172 | +101 | 86 | 175 | 41 | 7 | 13 | 10 | 1 | 4 | 1 |
| 250 ms A | +185 | +28 | +157 | 92 | 184 | 48 | 6 | 7 | 6 | 1 | 4 | 0 |
| 250 ms B | +129 | −24 | +153 | 94 | 185 | 43 | 7 | 6 | 9 | 1 | 3 | 0 |

Bid counts include rebids and displaced bids. Each player had 240 seat
results. The longer-clock pair scored +314 in total against −314.
Resampling the 60 shuffles gives a mean advantage of **1.31 points per
seat per deal** (95% interval +0.43 to +2.37), and +4.38 percentage points
in positive scores (+0.83 to +8.12). The longer clocks gained 459 points
relative to the other pair while declaring and 169 while defending.
Role mix and playing strength both affect these totals.

Across pairs with different clocks, choices differed on 99/789 shared bids
and 127/254 shared card decisions. Within a clock the counts were 16/424
and 32/340. Require identical public histories in the same seat on the
same board. Comparisons stop when histories diverge. The replicas share
seed streams, so these fractions are descriptive. A different move can
also be strategically equivalent.

## Does the engine gamble to avoid a small loss?

The root sorts by mean personal settlement. It has no separate bonus for
variance or risk. For this check group all bids above Vraag and joining.
There were 93 such bids, down from 126 in the 3× match. The 100 ms seats
chose 56 and the 250 ms seats chose 37.

| Selected action | Count | Pass EV below 0 | Both EVs below 0 | Mean Pass EV | Mean bid EV | Actual mean |
|---|---:|---:|---:|---:|---:|---:|
| Piccolo | 37 | 21 | 3 | −0.36 | +2.21 | −9.16 |
| Closed Miserie | 35 | 22 | 0 | +0.38 | +6.33 | −11.00 |
| Open Miserie | 4 | 4 | 0 | −1.42 | +26.65 | +21.00 |
| Abondance 9 | 11 | 7 | 0 | +0.09 | +3.82 | −14.27 |
| Abondance 10 | 4 | 3 | 0 | −0.06 | +3.16 | −18.00 |
| Solo | 2 | 0 | 0 | +0.60 | +19.07 | −75.00 |
| All above | 93 | 57 | 3 | −0.04 | +5.40 | −10.96 |

Only games 14, 56 and 227 had a losing high bid chosen over a more
negative Pass. All three were Piccolo. In the other 90 decisions the
selected estimate was positive. The main observed problem is optimism.
An error in a high-stakes contract can swamp a reasonable low-stakes bid.
For a sole Piccolo player a ten-percentage-point error changes expected
points by 3. For closed Miserie it changes them by 4.2, and for Solo by 15.

There were ten board, seat and bid-prefix combinations with both a Pass
and a higher-stakes bid across rotations. Average repetitions within
each choice and weight the ten situations equally. The higher bids
earned −10.50 versus +1.30 on Pass. The higher bid did worse eight
times, tied once and did better once. These are selected disagreements
with different opponents and clocks. They do not measure the effect of
passing in every game.

## Pass mechanics and accuracy

In this historical run (before the [Vraag return rule](RULES.md#bidding)),
`auction_terminal` permanently removed a passer. The root resolves the
remaining auction and scores seat zero on the resulting hand. A redeal
pays zero. The tests cover closing an all-pass auction for zero and
defeating a Solo for +25. Overcalls and the unjoined asker's opt-out
are included. A Troel caller who passes still has a compulsory contract
if it survives.

There are two important limits. Within a simulated bidder's own search,
`Bidder::choose` generally values the standing bid as final. With no
standing bid that makes Pass worth zero at this layer. Vraag has an
additional join and opt-out calculation. Also, the current sampler
enforces hard evidence but does not weight ordinary hidden hands by how
likely their owners were to make the observed bids. In particular, a
defender can sample a weak hand for an opponent who voluntarily bid Solo.
The arithmetic can be correct while the distribution being scored is poor.

| Standing bid | Actual passes | Forecast | Actual |
|---|---:|---:|---:|
| None | 72 | −0.17 | −0.47 |
| Vraag | 311 | +0.15 | +0.08 |
| Joined Vraag | 12 | +4.78 | −2.83 |
| Piccolo | 74 | +2.58 | +3.78 |
| Closed Miserie | 79 | +5.11 | +3.99 |
| Open Miserie | 12 | +12.82 | −7.00 |
| Abondance 9 | 31 | +4.38 | +4.23 |
| Abondance 10 | 11 | +5.64 | +6.00 |
| Solo | 6 | +24.91 | +25.00 |
| Troel | 112 | +0.74 | 0.00 |
| Total | 720 | +1.76 | +1.13 |

Averages cover only decisions that actually passed. The 12 open Miserie
passes were on a single shuffle. The last defenders there assigned
96–97% to gaining points, while the declarer forecast about 82% success.
The players had different information. The forecasts need not add to
zero. This is a useful stress test for modeling hands conditional on a bid.

Of 172 asks, 28 joined, 49 were overcalled and 95 reached the solo decision.
Seven accepted. The 88 declines and two all-pass deals gave 90 redeals,
up from 77. Declined solos averaged 4.9% and −19.63 in the forecasts.
Negative estimates beat an even worse Pass on 36 asks, so the loss
avoidance pattern is more common on Vraag than on high bids.

## Results when the contract stood

| Contract | Attempts | Distinct shuffles | Forecast | Made | Forecast points | Actual points |
|---|---:|---:|---:|---:|---:|---:|
| Vraag alone | 7 | 4 | 84.2% | 5/7 (71.4%) | +5.51 | +0.86 |
| Vraag together | 28 | 8 | 88.8% | 28/28 (100%) | +2.26 | +3.79 |
| Abondance 9 | 10 | 5 | 65.9% | 0/10 | +4.76 | −15.00 |
| Piccolo | 34 | 13 | 57.2% | 5/34 (14.7%) | +2.23 | −10.59 |
| Abondance 10 | 4 | 2 | 58.8% | 0/4 | +3.16 | −18.00 |
| Closed Miserie | 35 | 10 | 64.4% | 8/35 (22.9%) | +6.35 | −11.00 |
| Open Miserie | 4 | 1 | 81.7% | 3/4 (75%) | +26.65 | +21.00 |
| Troel | 28 | 7 | 73.8% | 23/28 (82.1%) | +3.22 | +6.50 |
| Solo | 2 | 1 | 62.7% | 0/2 | +19.07 | −75.00 |

Use the joiner's estimate for partnered Vraag and final acceptance for
Vraag alone. Count each independent declarer separately. There were 33
closed Miserie games. Other contracts had no observations.

## Follow-up on specific hands

- **Piccolo.** Of 29 misses, 27 took too many tricks and two took none.
  The shorter clocks made 1/22, the longer clocks 4/12. Repeat each
  selected bid twice with the same public prefix and clock, adding
  87514049 and 175028098 to the original seed. Only 39/68 repeats still
  ranked Piccolo first. Fresh forecasts averaged 53.0% and +0.92 points.
  In a separate hindsight test, hold the actual deal and recorded first
  lead fixed. Run the native review continuation with seeds 0–127, with
  each actor still using private information. Mean success was 44.7%.
  Simulated play still looks much easier than actual play. The tests
  change different inputs and their gaps cannot be added.
- **Closed Miserie, games 13–16.** All four declarers held a singleton
  7♠. The opponents led the 3♠ or 5♠, played the 2♠ or 4♠ and ducked
  with the 6♠ while holding higher spades. The declarer took the trick
  and lost every time. The same fixed-deal replay made 72.3% on average.
  The simulated defenders often missed the sequence needed to force a
  trick, even with the actual distribution fixed.
- **Open Miserie, games 137 and 140.** On the same opening K♦ the 100 ms
  player discarded 4♥ and lost. The 250 ms player discarded Q♥ and won.
  The first search visited 982,060 inner positions, but 39 root evaluations
  over 13 cards meant only three complete deals per card. Three separate
  2.5 s searches with seeds 3101–3103 preferred Q♥ over 4♥ each time,
  although the top card varied. On the actual deal, native hindsight
  continuations with seeds 0–255 won 239 times with Q♥ versus 179 with 4♥.
  These model estimates cannot prove which move is best.

## Work and reliability

The match recorded 25,573,936,139 inner card visits including repeats.
The 100 and 250 ms groups averaged 9.40 and 23.50 million visits per
bid, and 0.66 and 1.72 million per searched play. They averaged 70.0
and 127.3 outer deals per bid. The tool already skips single legal card
decisions in live play, tournament play and the simulated actor's choice.
The inner tree still advances the public history through forced moves.
The tournament skipped 1,631 of 7,800 card turns including forced leads.

A comparison expired before producing an answer after 112 rotations had
been saved. The remaining 128 rotations were rerun with the original
clock settings and all saved rotations were preserved. Timings cover
completed games only. Two of 1,108 bids and 15 of 6,169 searched plays
exceeded their nominal clock. Some builds and checks ran concurrently.
The runner now reports failures promptly and retries a timed-out game
once at its original budget.

The next comparison should isolate one change. Test more accurate
private continuations on the fixed failure cases, then verify on unseen
boards. Separately test conditioning hands on bids and independent
resampling of finalists. Keep stake changes and rank contraction out of
those comparisons.
