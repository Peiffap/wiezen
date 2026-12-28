# Early settlement and bid accuracy

> Historical experiment. Use the [current evaluation guide](EVALUATION.md) for new runs.


## What changed

The experiment used the native engine in `4d736de`, runner in `bcf4a39`
and matched analysis in `ceba211`. Use the [evaluation commands](EVALUATION.md)
with `--baseline rust_a --seed 412803 --boards 60 --workers 6 --bid-multiplier 10`.
Each of 60 fresh shuffles had four rotations, one Rayon thread per game.
Every player held every hand once. The auction clocks were 1 and 2.5 seconds.

- A uses the bidding policy from `61d1b71`. Its private tree and card
  continuations already stopped when all scores were known. Its outer
  auction continuations still finished the hand for trick counts.
- B ends those continuations at settlement. It also weights compatible
  hands by observed opponents' bids and rechecks up to three candidates
  plus Pass on fresh deals. See [the algorithm](ARCHITECTURE.md#hidden-cards).
  The live assistant now uses this experimental policy. No tournament
  results or contract-specific corrections feed the estimates.
- Both versions share the new table rule. No player receives a turn after
  settlement. Consequently B's zero-sample response for an already settled
  position has no effect on tournament card decisions.

This is a combined change. A separate cutoff-only comparison would be
needed to attribute a speed or strength gain to it. Other tests, builds
and a small diagnostic ran during parts of the match. Clocks include
scheduling noise. Game 218 timed out before a complete card comparison
and restarted once at the original clocks. Of the 6,042 searches in the
completed games, 15 exceeded budget, with a largest excess of 104 ms.

## Results

| Player | Points | Positive / 240 | Declaring | Defending | Ask | Join | Higher bids | Pass | Relative Elo |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A 100 | −54 | 79 | −177 | +123 | 29 | 7 | 32 | 183 | 1484 |
| B 100 | +54 | 88 | −94 | +148 | 50 | 8 | 21 | 172 | 1519 |
| A 250 | −76 | 78 | −182 | +106 | 38 | 6 | 27 | 180 | 1487 |
| B 250 | +76 | 87 | −84 | +160 | 59 | 9 | 15 | 173 | 1510 |

B gained 0.45 points per game at 100 ms (95% interval −1.01 to +1.82)
and 0.63 at 250 ms (−0.48 to +1.76). Pooling clocks gives +0.54
(−0.47 to +1.57) and +3.75 percentage points in positive scores
(−1.25 to +9.17). Intervals resample complete shuffles 4,000 times.
The sample leaves both the version and clock rankings uncertain.
The two longer-clock players made fewer high bids within each version.
Their combined point total was zero, as was the shorter-clock pair's.

B gained 181 points relative to A while declaring and 79 on defense.
Combining both roles, games played as Abondance, Piccolo or Miserie
accounted for 220 of the 260-point spread. These are descriptive
breakdowns. The auction itself affects which role each player gets.

### Work saved

145 games went to play. There were 2 all-pass and 93 declined Vraag
redeals. 67 played games ended before trick 13, saving 357 of 1,885
tricks (18.9%) or 1,428 card entries. These include forced plays, so
the percentage is a reduction in cards recorded. Elapsed savings were
not measured independently. The 357 tricks comprised 137 in Miserie,
114 in Piccolo, 96 in Abondance 9 and 10 in Abondance 10. Replay of
all 145 games confirmed the first fixed boundary. Awarding all remaining
tricks to each seat in turn preserved each player's payout.

| Player | Visits/bid | Visits/searched card | Bid visits/s | Card visits/s |
|---|---:|---:|---:|---:|
| A 100 | 9,908,233 | 886,598 | 10,083,144 | 9,981,824 |
| B 100 | 10,247,690 | 883,618 | 10,442,856 | 9,925,366 |
| A 250 | 25,074,942 | 2,332,881 | 10,104,977 | 9,982,526 |
| B 250 | 25,680,510 | 2,333,467 | 10,357,068 | 9,991,104 |

Visits count repeated positions and interrupted work. On matched bids B
visited 2.6% and 2.7% more positions at 100 and 250 ms. It completed fewer
outer draws (55 vs 69 and 99 vs 116). Extra work goes into opponent evidence
and deeper finalist comparisons. On matched card decisions B visited 2.3%
and 2.2% fewer positions. The underlying card policy is the same at these
unsettled positions. Small visit differences warrant a quiet-machine repeat.

## Why the high bids lost

Across 95 bids above Vraag and joining, including overcalls, **90 had
positive estimated value**. At the point of choosing a higher bid, the
average estimate for Pass was +0.31 for both A and B. A expected +3.75
from its selected high bids and actually averaged −9.93. B expected
+4.95 and averaged −11.22. Counts include rebids, so the same outcome
can contribute more than once. B bid high less often (36 vs 59) and
asked more often (109 vs 67). B declined 60 unjoined asks, A declined
33. The 93 declines averaged −21.26 estimated points for playing alone.

| Standing contract | Attempts | Forecast | Made | Forecast points | Actual points |
|---|---:|---:|---:|---:|---:|
| Abondance 9 | 21 | 60.8% | 0/21 | +3.25 | −15.00 |
| Abondance 10 | 2 | 62.7% | 0/2 | +4.59 | −18.00 |
| Miserie | 25 | 64.0% | 3/25 | +6.14 | −15.40 |
| Piccolo | 39 | 60.8% | 11/39 | +3.51 | −6.28 |
| Troel | 20 | 75.5% | 16/20 | +4.00 | +4.00 |
| Vraag with partner | 29 | 84.0% | 27/29 | +1.72 | +2.93 |
| Vraag alone | 14 | 90.2% | 12/14 | +8.16 | +8.14 |

Count independent declarers separately and partnerships once. Use the
joiner's forecast for joined Vraag and the acceptance for Vraag alone.
Other contracts had no attempts. All 23 Abondance games came from just
11 boards. A made 8/20 Piccolos against 60.4% expected, B made 3/19
against 61.2%. Actual hand selection differs across versions. We still
have substantial error conditional on playing a difficult contract.

### Where valuations diverged

Compare only the same board, seat, clock, and public history. Bids
differed in 39/156 cases at 100 ms and 34/152 at 250 ms. Among these
disagreements, the mean absolute difference on Pass was 0.68 and 0.52
points. On A's chosen bid it was 3.42 and 3.86 points. Some of B's
alternative values are initial estimates only. Where A alone chose a
high bid it earned less in 20/25 comparisons. Where B alone chose a
high bid it earned less in 8/9. Diverging subsequent play and changing
opponents prevent a causal interpretation. Cards differed on 5/85 and
16/92 shared choices with multiple legal moves.

B's initial leader changed on 23.9% of 100 ms auctions and 20.3% at
250 ms. The average initial leader lost 0.92 and 0.86 estimated points
on recheck. Initial Piccolo leaders fell from +3.79 to −0.64 on average
and survived 6/26 rechecks. Initial Miserie leaders fell from +6.81 to
−1.69 and survived 3/17. New leaders are themselves selected from noisy
estimates. Effective sample counts averaged only 17.7 and 28.9 on B's
rechecked choices. The second round also changes private search effort,
so the move in estimates combines sampling and depth effects.

First-bid mean absolute point error fell from 4.45 to 3.83 at 100 ms and
4.03 to 3.51 at 250 ms. Brier scores for a positive personal score got
worse, from 0.151 to 0.183 and 0.142 to 0.168. A player can improve its
score by avoiding bad contracts while remaining poorly calibrated.

### Three hands revisited

I repeated the following auctions with B using eight seconds per bid,
one Rayon thread and seeds 92710, 92711 and 92712. Each replay used only
the acting hand and information available at the time. These examples
were selected after observing outcomes.

- **Board 7, games 25–28.** Seat 3 held clubs K-Q-8, diamonds 8-6-3,
  hearts 9-7-5-4-2 and spades 6-5. A 100 opened Miserie and lost 21.
  A 250 opened Piccolo and lost 15. Both B players asked. On the
  250 ms comparison Piccolo went from +2.05 for A to −4.57 for B.
  All three longer checks asked and gave Piccolo a 46–47% chance.
- **Board 16, games 61–64.** Seat 0 held clubs 7-8 and the ace of
  spades among its cards. In game 61 it rebid Miserie and led the
  club seven. Its four sampled continuations all succeeded. The actual
  defenders played the five, three and six, ending the deal immediately.
  Rechecking the opening produced Vraag, Piccolo and Miserie respectively.
  The Miserie values ranged from −5.00 to +4.77. This hand remains unstable.
- **Board 24, games 93–96.** Every player bid Abondance 9 on Q-10-8-4-3
  of spades with a heart void. The ace, king and jack were split across
  opponents. All four declarers took just one trick before elimination.
  Each repeat of game 93's second bid chose Pass. The estimated success
  of Abondance fell from 53.5% to 36–48%.

The optimism persists into play. On Abondance 9, the first chosen lead
averaged 87.3% predicted success over only 9.4 sampled deals per choice.
The first searched declarer turns on trick one predicted 68.7% for both
Piccolo and Miserie, excluding forced cards. Private trees at these clocks
can spend most visits expanding alternatives before learning replies.
The observed gap is consistent with weak simulated defense and selection
of noisy maxima. This experiment cannot distinguish those mechanisms.

## Next comparison

Freeze the same candidate bids and hands before any further tuning.
Compare the current private continuations with higher-effort defenders
on those same sampled deals. Measure forecast drift separately from
the effect of selecting the highest estimate. Then vary weighting and
rechecking independently on fresh duplicate boards. Avoid using these
selected outcomes as a hard-coded penalty by contract.
