# Why the search overvalues difficult individual bids

> Historical experiment. Use the [current evaluation guide](EVALUATION.md) for new runs.


These results predate the [shared ranking for live and simulated
cards](DECISIONS.md#one-card-ranking-for-real-and-simulated-turns).
The examples and A/B descriptions below refer to the measured versions.

## A defender can predict a win and throw it away

In game 165 of the [10× audit](BIDDING_AUDIT.md), seat 2 played Solo
without trumps. The hand was ♣ K 9 7 3, ♦ A 8 5 4, ♠ A Q J 10 9.
Seat 3 held the club ace. Keeping it until clubs are led guarantees a
defensive trick. In a sweep the declarer must keep the lead and eventually
lead a club. The opponent can discard every other card first.

In the first fixed-deal replay, the declarer led the spade ace. Seat 0
dropped its king despite holding the five. The declarer ran five spades.
On trick eight the declarer led the diamond four. Seat 3 discarded the
club ace while holding the club eight. The declarer swept. This exact
holding supplies a check on the model independent of actual match results.

Across 32 seeds the baseline discarded that ace 21 times and awarded the
declarer 21 wins. With the new tie-break there were zero discards of that
ace and zero Solo wins. The defender also won some games before clubs
were led. This single hand identifies a failure mechanism. There were
too few actual Solo auctions to estimate population accuracy.

## Where the error enters

1. **The simulation of a future turn is cheaper than an actual search.**
   An actual card decision tests the alternatives on hidden deals where
   later seats run their own private searches. In a simulated turn, the
   actor compares cards using a much smaller private tree. At low visit
   counts many continuations consist mostly of newly explored edges.
2. **The score gives little information to the three defenders.** Winning
   the first defensive trick against Solo and winning it much later both
   earn exactly 25 points. If each private trial predicts that the declarer
   fails eventually, every card looks equally good. Three defenders can
   each expect another seat to finish the job. Meanwhile the declarer can
   exploit the mistakes. In joined Vraag, even two winning continuations
   with different trick totals usually earn different points. The same
   advantage appears in Vraag alone.
3. **Exact ties had an accidental preference.** The private search first
   compares personal scores, then prefers a move immediately fixing the
   payout. For remaining ties Rust's `max_by` returns the last equal
   card in bit order. This systematically favors the highest card when
   following suit. At a live root, a stable descending score sort instead
   keeps the first equal card. Neither ordering models an expert defender.
4. **Selection magnifies the error.** Each bidder selects a maximum over
   many actions and trump choices. A few optimistic estimates survive
   even an independent second round. The prior [settlement audit](SETTLEMENT_AUDIT.md)
   shows how much initial winners fell on fresh draws. In game 165
   even a fixed contract, fixed deal and fixed declarer produced spurious
   wins, so auction selection alone cannot explain the problem.

A sole declarer knows their own 13 cards, but the other 39 remain hidden.
The absence of a partner removes one coordination problem. It does not
remove uncertainty about adverse suit breaks, control cards or how three
opponents will cooperate. A single Piccolo declarer earns +15 or −15.
A ten percentage point error therefore shifts expected points by 3. The
corresponding swings for closed Miserie and Solo are 4.2 and 15 points.

## Controlled replay before changing the bidder

I held the original hands, turned card, dealer, contract, declarer and
trump fixed. For each case, Rust ran 32 continuations per setting. Seats
saw their own hands and public information. Open hands, legal swaps and
forced moves followed the existing engine. The dealer could reconsider
a swap on each replay. No new auction was simulated. Seeds were
`541720 + 100 × case + repetition` with repetitions 0–31. These are
fixed-work diagnostics on selected cases. Repetitions reuse the same
deal and do not supply independent observations of bidding strength.

The main sample contains the 120 rotations from seed 412803 with one
individual declarer or a Vraag partnership. The tie column counts
defensive decisions with multiple legal moves during the first three
tricks where **every card** received exactly the same total points in
the baseline private trials. Other percentages are declarer success.

| Contract | Cases | All cards tied | A, 8 draws | Defenders 32 | Everyone 32 | Timing on defense | B, timing for all | Actual |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Abondance 9 | 21 | 85.1% | 49.4% | 24.4% | 26.8% | 4.6% | 3.4% | 0/21 |
| Abondance 10 | 2 | 94.9% | 6.2% | 0% | 1.6% | 0% | 0% | 0/2 |
| Miserie | 23 | 23.8% | 54.5% | 26.6% | 34.6% | 20.8% | 23.5% | 3/23 |
| Piccolo | 31 | 15.0% | 50.0% | 38.8% | 49.1% | 40.9% | 43.9% | 8/31 |
| Joined Vraag | 29 | 1.8% | 90.4% | 86.5% | 93.8% | 90.4% | 90.4% | 27/29 |
| Vraag alone | 14 | 2.4% | 87.9% | 83.5% | 85.0% | 87.9% | 87.9% | 12/14 |

A and B use eight private draws here. The defender-only interventions
leave declarers at the original settings. Extra draws apply to private
card choices. The two additional controls chose among already tied moves
by a seeded random key or first card. They produced 9.2% and 7.4% on
Abondance 9, 27.0% and 22.0% on Miserie, and 45.8% and 44.7% on Piccolo.
Much of the benefit comes from breaking the storage-order preference.
Only B's deterministic settlement rule entered the new tournament.

**Piccolo remains the harder diagnostic.** More draws for defenders
lowered its success rate by 11.2 percentage points. Increasing the
declarer's effort too largely reversed that effect. Unlike Miserie,
taking one trick is required and taking a second loses. Zero and two
tricks both lose, so very different continuations can give the same
reward. These replays cannot separate all errors in planning when to
win the single trick from errors in predicting defense.

### Higher contracts

I also replayed distinct non-shared open Miserie, Abondance 11–12 and
Solo holdings from earlier local logs without compulsory declarations.
Cases were deduplicated by contract, strain and declarer's hand, retaining
the first record ordered by log name and game. Historical opponents and
clocks varied. These are additional stress tests.

| Contract | Cases | All cards tied | A | Defenders 32 | B | Actual |
|---|---:|---:|---:|---:|---:|---:|
| Open Miserie | 42 | 21.2% | 16.0% | 8.9% | 10.2% | 5/42 |
| Abondance 11 | 3 | 97.0% | 24.0% | 9.4% | 0% | 0/3 |
| Abondance 12 | 1 | 100% | 0% | 0% | 0% | 0/1 |
| Solo | 1 | 99.5% | 65.6% | 50.0% | 0% | 0/1 |

There was no natural Solo slim case in these logs. A separate negative
control assigned Solo slim to the holder of the turned suit's ace on
54 boards without compulsory declarations from seed 412803. Neither
version produced any sweeps. This says little about genuine candidates
for Solo slim. The native tests also check the opposite extreme of a
dealer holding all 13 trumps.

## The new comparison

The tournament code at `4395dba` promotes the previous B to A. Both
versions weight previous bids, recheck leading bids against Pass and
stop when payouts are final. After points and immediate settlement are
tied, B compares the sum of unused tricks multiplied by the sign of the
actor's payout on each trial. An earlier win or a later loss is better.
If all trials last 13 tricks, the new value is zero. This applies only
to simulated card choices in bid and play continuations. It does not
change scoring, root EVs by arithmetic adjustment, or the real player's
primary objective. The live engine remains A.

Run the [duplicate commands](EVALUATION.md) with `--seed 615029`,
60 boards and six workers. The new default is 25 times the card clock,
including the decision to play an unjoined Vraag. A and B therefore
share both clock changes. Cross-match differences from the previous
10× sample mix policies, deals, load and time. Only within-match A/B
differences compare the same starting hands at the same clock.

## Results on 60 fresh boards at 25× bidding time

Seed 615029 produced 240 rotations, 152 played contracts and 88 declined
Vraag redeals. Every player saw every hand. There were 35 early settlements
and 1,552 forced plays without a card search. Visits are private tree
positions, including repeats, per searched decision. Positive scores use
all 240 rotations as the denominator.

| Player | Points | Positive | Provisional rating | Visits per bid | Visits per card |
|---|---:|---:|---:|---:|---:|
| A 100 ms | −122 | 28.3% | 1459.7 | 13.95M | 491k |
| A 250 ms | +104 | 33.3% | 1531.6 | 34.70M | 1,300k |
| B 100 ms | −32 | 29.2% | 1495.7 | 14.12M | 477k |
| B 250 ms | +50 | 31.2% | 1512.9 | 34.35M | 1,281k |

B gained 0.38 points per game at 100 ms and lost 0.23 at 250 ms relative
to A. Averaging the two clocks gives +0.075 per player per game, with a
95% bootstrap interval of −1.02 to +1.14 across complete boards. The
direction is uncertain. **Keep A in the app.** Both longer-clock players
scored more than their shorter-clock counterparts. Neither within-policy
difference excluded zero.

### What the bidders got right

These are conditional forecasts for bids that stood, pooled across players.
Count each Piccolo or Miserie declarer separately and each partnership once.
A bid's expected value during the auction also includes possible overcalls.

| Contract | Boards | Made / attempts | Forecast | Actual | Forecast points | Actual points |
|---|---:|---:|---:|---:|---:|---:|
| Abondance 10 | 1 | 0/1 | 89.8% | 0% | +14.34 | −18.00 |
| Abondance 9 | 4 | 1/7 | 69.9% | 14.3% | +5.96 | −10.71 |
| Miserie | 14 | 11/30 | 64.4% | 36.7% | +6.27 | −5.13 |
| Piccolo | 17 | 17/30 | 57.9% | 56.7% | +2.53 | +2.00 |
| Troel | 12 | 34/48 | 67.4% | 70.8% | +2.58 | +3.21 |
| Troela | 1 | 0/4 | 34.1% | 0% | −3.69 | −7.50 |
| Joined Vraag | 6 | 8/14 | 83.1% | 57.1% | +1.68 | −1.43 |
| Vraag alone | 7 | 19/20 | 89.5% | 95.0% | +7.64 | +10.05 |

No higher Abondance, open Miserie or Solo was played. Several apparently
large samples contain just a handful of distinct deals. On board 55 all
four rotations had the same six spades headed by A K Q and five diamonds
headed by A K J. The four Abondance forecasts ranged from 88.6% to 97.8%.
Only one made nine. In game 219 the declarer lost the opening heart ten,
discarded a club on the heart return and later led the spade six into the
eight. The fourth defensive trick came when the diamond nine beat the
eight. Both policies struggled on this particular deal.

### What changed between players

- At 100 ms the players chose different bids on 27 of 205 matching
  decisions and different cards on 9 of 86. At 250 ms these counts were
  16 of 194 and 16 of 91. Comparisons stop when public histories diverge.
- A bid Abondance 9 or higher 46 times. B did so 23 times.
  A valued those bids at +4.98 on average and passing at +0.30. B valued
  its selections at +4.04 and passing at −0.18. Only three of A's choices
  and none of B's had negative estimated value. The apparent attraction
  was mostly the estimated upside. Actual scores on those turns averaged
  −3.39 and −1.65 respectively, including subsequent auction changes.
- On 12 matched single-declarer Miseries played by A, A predicted 69.9%,
  B 50.8% and 41.7% succeeded. On ten played by B, both still overestimated
  success at 63.9% and 60.6% against 30%. An alternative can have fewer
  samples when it misses the finalist recheck.
- Piccolo's aggregate masks opposite errors. A expected 58.2% and made
  9/20. B expected 57.3% and made 8/10. On 14 matched individual Piccolos
  played by A, B predicted only 43.3% against A's 58.6% and 57.1% made.
  B may be declining good opportunities. A stronger defense alone cannot
  explain all bid errors.

The next comparison should freeze identical candidate bids on independent
boards, give both forecasts equal search effort, and vary declarer and
defender effort separately. Include declined bids to measure missed
opportunities. Keep the 25× clock fixed across those tests.

### Timing and retries

The six-worker run took 17 min 17 s from log creation to its last record.
Of completed search time, 4,904 seconds went to 1,124 bid decisions
(including 108 unjoined decisions) and 920 to 5,680 card decisions.
Bids used 84.2%. Search seconds overlap across workers.

This run used the version 5 runner. Under load 15 rotations on eight
boards restarted after a card search ran out of time. Repeating just
their four initial bid budgets costs 262.5 worker-seconds at nominal
clocks. Excluding all eight boards gives B +0.28 with an interval of
−1.01 to +1.46, still inconclusive. The [updated runner](EVALUATION.md)
preserves prior decisions on retry and measures the discarded search
separately. No retry savings are included in this match.

## How many hidden deals support a card choice?

In the 240 rotations above, 511 decisions on trick one had multiple legal
cards. None reached the point where a card was dropped. These are medians
of the minimum completed sample count across legal cards at each decision.
A common draw tests all active cards. The attempts counter can also include
unfinished work.

| Legal cards | Decisions at 100 ms | Median deals per card | Decisions at 250 ms | Median deals per card |
|---|---:|---:|---:|---:|
| 2–3 | 114 | 12 | 116 | 31 |
| 4–7 | 84 | 7.5 | 88 | 20 |
| 8–13 | 57 | 3 | 52 | 7 |

With eight or more options the highest recorded expected score was exactly
tied on 44/57 turns at 100 ms and 25/52 at 250 ms. Contract mix, early
settlement, CPU load and private effort varied. These are descriptive
numbers from the six-worker match. Deep tree visits also count repeated
positions on the same deals.

A tie can be real. It can also mean that none of the sampled continuations
exposed the difference. For example, if one card costs points on 10% of
independent draws and the cards otherwise give identical payouts,
four draws miss the difference about 66% of the time (0.9 to the fourth
power), even if each continuation is evaluated perfectly. More draws
reduce this sampling error. They cannot correct systematic mistakes made
by the continuation search.

### Nine-second illustration after sharing the card ranking

Replaying the opening of game 35 with API 10, live A, seed 35, and the
app's default nine seconds per decision gave the following single run.
Use the actual recorded club seven as the lead for the response. Give
each actor only their own cards and the public record.

| Decision | Cards | Completed deals per card | Best estimated points | Private tree visits |
|---|---:|---|---:|---:|
| Abondance 9 in diamonds, opening lead | 13 | 785 for three, 1,377 for one, 3,121 for one, 3,486 for eight | ♣7 −14.656 | 612,603,019 |
| Next defender following clubs | 6 | 2,502 each | ♣8 +4.924 | 415,011,465 |

The club queen scored +4.920 for that defender. This is too close to
claim a meaningful advantage for the eight. The number of deals depends
on how quickly each line settles and how much work is spent inside each
private choice. This example used a different clock, parallelism and
engine revision from the tournament. It measures neither a speedup nor a
change in playing strength.
