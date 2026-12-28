# Where the forecasts miss

> Historical experiment. Use the [current evaluation guide](EVALUATION.md) for new runs.


## Same player at two clocks

Seed 846193 used revision `84bee6f` before the speed changes, four workers
and one Rayon thread per game. All four players used live Rust with the
timing tie-break disabled. The historical control repeated Rust A at both clocks.
Each of 24 new boards was played four ways at 100 and 250 ms per card and
25 times that per bid. The 96 games include 46 redeals. Every redeal
followed an unjoined Vraag. Of 83 asks, 12 were joined, 15 were overcalled
and 10 of the remaining 56 accepted solo play. Declined solo alternatives
averaged −22.70 estimated points. There is no observed result for declining
hands played solo.

These forecasts are conditional on the contract standing. Use the joiner's
bid, final solo acceptance or compulsory caller's Pass where appropriate.
Points are per declaring seat. Rotations on the same board are correlated.

| Contract | Boards | Made | Forecast | Actual | Forecast points | Actual points |
|---|---:|---:|---:|---:|---:|---:|
| Miserie | 5 | 1/9 | 56.3% | 11.1% | +2.63 | −16.33 |
| Piccolo | 3 | 4/7 | 60.6% | 57.1% | +3.27 | +2.14 |
| Troel | 3 | 8/12 | 57.4% | 66.7% | +0.83 | 0.00 |
| Joined Vraag | 6 | 7/12 | 78.4% | 58.3% | +0.92 | −0.92 |
| Vraag alone | 4 | 9/10 | 93.4% | 90.0% | +7.91 | +7.50 |

No higher contracts were played. The 100 ms seats scored +32 and +38.
The 250 ms seats scored −14 and −56. They joined eight times between
them compared with four joins by the shorter clocks. The second 250 ms
seat lost 63 points on the declaring side. Pooling replicas, 250 minus
100 was −0.73 points per seat per game with a 95% board bootstrap interval
of [−1.96, +0.38]. The clock ordering is unresolved.

## What changes at the first lead?

On tricks 1–3, compare each chosen card's estimated probability that the
contract succeeds with the outcome of that game. The unit here is a
searched decision, so longer games and seats with more choices contribute
more. Defender probabilities below refer to **declarer** success.

| Contract | Perspective | Decisions | Forecast | Actual |
|---|---|---:|---:|---:|
| Vraag alone | Defender | 84 | 19.7% | 89.3% |
| Joined Vraag | Defender | 64 | 36.9% | 59.4% |
| Joined Vraag | Asker | 32 | 39.1% | 59.4% |
| Joined Vraag | Joiner | 35 | 81.9% | 57.1% |
| Piccolo | Defender | 62 | 15.8% | 58.1% |
| Miserie | Defender | 70 | 7.5% | 10.0% |
| Miserie | Declarer | 21 | 59.5% | 9.5% |

The auction weights possible deals using earlier actions. At play time
the reference card search validates bid labels and seats without weighting hands by those bids.
The live and simulated play samplers still enforce ownership, exposed
hands, declarations, exchanges, past cards and void suits. They do not
prefer hands that would plausibly have made the observed voluntary bids.
A player accepting an unjoined Vraag has already selected an unusually
strong holding. The defenders' samples miss that selection.

## Isolating hidden ownership

Use archived matches 412803 and 615029 as diagnostics. Take the first
searched defender action in trick one per board, contract, declarer,
partner and trump. Exclude declarations, shared independent contracts,
open hands, exchanges and refusals. Keep the actual card fixed. At
`84bee6f`, run 64 Rust review continuations per condition with eight
private draws, starting from the same public history. Vary only the
outer deal. Each simulated actor still sees its own hand and public facts.
The last two simulations use hindsight unavailable to real players.

| Contract | Positions | Defender and public facts | Also fix declarer | Fix full deal | Historical success |
|---|---:|---:|---:|---:|---:|
| Vraag alone | 13 | 21.3% | 86.4% | 90.6% | 100% |
| Joined Vraag | 25 | 50.3% | 39.2% | 83.6% | 80.0% |
| Piccolo | 38 | 20.5% | 44.3% | 45.8% | 34.2% |
| Miserie | 17 | 8.7% | 36.4% | 29.0% | 23.5% |
| Abondance 9 | 17 | 2.0% | 12.1% | 13.0% | 0% |
| Abondance 10 | 3 | 0.5% | 10.9% | 6.8% | 0% |

For joined Vraag, fixing **only the joiner** alongside the defender
raises 50.3% to 79.0%. The joiner's hand carries more information here
than the asker's hand. Knowing the full deal still leaves some optimism
on Piccolo and Abondance. A single historical game against older players
is a noisy reference. These differences measure sensitivity to hidden
ownership, not the achievable benefit of bid inference.

## Selecting the highest estimate

In the same archives, keep the first rotation per board, declaring seat,
contract and trump. Re-evaluate the exact bid prefix twice at 2.5 seconds
with live A at `84bee6f`. Seeds are 738001 + 4 × game + seat, then
100000 higher. Compare all 95 holdings, including those now rejected.
The outcome and original forecast belong to the historical rotation.
Clocks, policies and opponents differed between runs.

| Contract | Holdings | Original | Repeat mean | Historical success | Repeat points | Historical points |
|---|---:|---:|---:|---:|---:|---:|
| Abondance 9 | 17 | 59.8% | 11.9% | 0% | −11.44 | −15.00 |
| Abondance 10 | 3 | 71.8% | 23.9% | 0% | −9.40 | −18.00 |
| Miserie | 32 | 60.4% | 36.1% | 12.5% | −5.45 | −14.88 |
| Piccolo | 43 | 57.8% | 43.2% | 32.6% | −1.92 | −5.58 |

Piccolo won the bid comparison in 20 of 86 repeats. Only two hands
selected it twice. On the selected runs, the mean forecast was 60.6%.
The other seed estimated 44.6% for those same bids. Their historical
success was 35%. The other seed can supply only an initial estimate
if that bid missed the shortlist. Among all 41 historical Piccolo
losses across rotations, 40 took too many tricks and one took none.

Miserie won 18 of 64 comparisons, with six hands selected twice. Its
forecast dropped from 60.9% to 54.9% on the other seed, still far above
27.8% historical success for those selections. Selection noise alone
does not explain the gap. Abondance 9 won only twice, both on the same
losing hand. Abondance 10 was never selected.

## Sensitivity to time

The 12-board rank experiment (971026) illustrates why a single short
match can mislead. Miserie made 8/11 against a 65.0% forecast and Piccolo
7/9 against 65.6%. Both went in the opposite direction to the control
above. Failed bids and accepted bids cluster by deal.

Replay A at `dd58b3e` on both logs. Select the first eligible rotation
per board and contract with no compulsory declaration, swap, refusal or
simultaneous declarers. Take the declarer and the first defender with a
choice in trick one. Each sees their actual private hand and the public
prefix available on their turn. Test the same historical card at all
clocks to avoid moving the target when the preferred card changes.
There were 46 positions in 23 games. Two seeds per decision used the
log seed + 137 × game + prefix length and a second seed 3000001 higher.
For the 10 Piccolo and Miserie auctions, replay the same bid at each
clock with one seed (prefix offset −1). All runs used one Rust thread
per decision. Parallel jobs competed for CPU. Live defaults are 9 seconds
per play and 30 per bid.

The historical results still come from short-clock players. This measures
stability and forecasts for fixed actions. A comparison of long-clock
playing strength needs new matches where all four players get longer clocks.

| Card clock | Mean samples for fixed card | Mean tree visits per search | Mean absolute gap between seeds | Different top card | Brier score against archived result |
|---|---:|---:|---:|---:|---:|
| 100 ms | 14.5 | 1.27M | 13.5 pp | 80% | 0.320 |
| 250 ms | 27.4 | 3.35M | 10.7 pp | 61% | 0.303 |
| 1 s | 73.2 | 14.00M | 6.0 pp | 63% | 0.293 |
| 5 s | 240.4 | 69.71M | 2.9 pp | 57% | 0.289 |
| 9 s | 337.0 | 118.11M | 2.2 pp | 52% | 0.292 |

Longer searches gave much more reproducible forecasts. A different
top card may be interchangeable or nearly tied. The Brier score is the
mean squared error of the probability against the archived outcome,
with lower values better. Its small change beyond one second cannot
establish a plateau on this sample.

At 9 s, estimates of declarer success from each side were as follows.

| Contract | Games | Declarer | Defender | Mean absolute gap at 100 ms | At 9 s |
|---|---:|---:|---:|---:|---:|
| Piccolo | 6 | 56.5% | 24.9% | 43.5 pp | 31.7 pp |
| Miserie | 4 | 49.6% | 9.3% | 40.8 pp | 40.3 pp |
| Vraag alone | 5 | 90.7% | 28.3% | 42.2 pp | 62.5 pp |
| Joined Vraag | 8 | 23.1% | 32.6% | 12.2 pp | 14.6 pp |

The two actors see different hands and sometimes a different number
of cards already played. Even well-calibrated forecasts may disagree.
More time sharpens estimates under the existing assumptions, including
the use of equally weighted legal deals during play. Private search
effort also has a ceiling of 32 draws per simulated actor.

For the 10 fixed bids, average conditional samples rose from 31.8 at
2.5 seconds to 292.5 at 30 seconds. Mean success estimates moved from
48.9% to 54.9% for Piccolo and from 49.8% to 46.4% for Miserie. The
engine selected the original bid 3 times at 2.5 seconds and 5 times
at 30 seconds. Extra time did not uniformly favor conservative bidding.

## Next tests

1. Compare a soft likelihood of observed bidding and acceptance against
   today's play sampler. Use only facts available to each actor, cache
   per-deal estimates, and monitor effective sample size and latency.
   Test on new boards with the same clocks. Measure early defender
   forecasts and actual points separately.
2. On held-out Miserie and Piccolo bids, force both versions to evaluate
   the same actions. Independently vary private effort and the number of
   outer deals. Check zero, one and multiple tricks separately. Compare
   initial and fresh estimates for each bid, including rejected bids.
3. Keep these tests independent of [rank grouping](SEARCH_PERFORMANCE.md).
   No scoring or contract-specific tactics were changed for this audit.
