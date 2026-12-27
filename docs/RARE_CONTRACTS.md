# Why the search overvalues difficult individual bids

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
