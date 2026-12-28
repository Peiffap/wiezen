# Neural search pilot

Revision `1b486d8` introduced `observer_puct_v1`. The app's Rust A did
not train or change. See [training and evaluation](README.md) for search
details and [the historical pilot](PILOT.md) for the earlier algorithm.
The matches below cover the initial CPU run, seed 314159. The continuation
at the end used self-play only.

The first run produced 239,868 examples in 96 seconds on an Intel Mac with
five Rust workers and PyTorch 2.2.2. The network has 71,060 parameters.
Training used 24 trials per card decision and 96 per bid. Network matches
used 48 and 192 respectively. The 120 boards start at seed 928139 and
the extra 480 start at 928259. Each has four seat rotations. Points gaps
are candidate minus reference per seat per game. Elo is relative to each
opponent, with half credit for draws and one smoothing draw. The intervals
use 2,000 bootstrap samples of complete boards.

## What changed with training?

The initial network was too weak to track progress after 2,048 deals.
Against it, all four trained checkpoints earned 5,900 points from 118
Solo games and 2,970 from 165 Abondance 12 games, per checkpoint.
At 16,384 deals these two contracts accounted for 83% of the net gain.
Avoiding expensive mistakes already beat this opponent by a wide margin.

| Training deals | Against initial network, W / D / L | Points gap | Relative Elo [95% interval] |
|---:|---:|---:|---:|
| 2,048 | 109 / 10 / 1 | +21.77 | +498 [409, 610] |
| 4,096 | 108 / 7 / 5 | +21.52 | +438 [346, 565] |
| 8,192 | 109 / 9 / 2 | +21.97 | +485 [400, 610] |
| 16,384 | 109 / 9 / 2 | +22.27 | +485 [391, 610] |

The next opponent was the same search with frozen 2,048-deal weights.
It played the same 120 boards plus 480 more. The later checkpoints had a
small advantage. Their intervals overlap and the ordering is uncertain.

| Training deals | Against 2,048 deals, W / D / L | Points gap [95% interval] | Relative Elo [95% interval] |
|---:|---:|---:|---:|
| 4,096 | 32 / 550 / 18 | +0.09 [0.01, 0.18] | +8 [0, 16] |
| 8,192 | 36 / 546 / 18 | +0.08 [−0.01, 0.17] | +10 [2, 18] |
| 16,384 | 35 / 547 / 18 | +0.16 [0.04, 0.29] | +10 [2, 18] |

The 16,384-deal checkpoint won 35 of 53 decisive boards (66%).
The reference has a serious limitation as a measure of bidding strength. In 499 of 600 boards all four rotations were redeals.
Of the 2,400 games, 2,002 were redeals, 388 were Troel or Troela and
only 10 reached voluntary contracts. Troel contributed 348 of the
candidate pair's 392 net points. A better Troel player can gain Elo here
while making little progress in the auction.

## Why so many redeals?

On the 502 boards without a compulsory declaration, all four trained
networks ranked Pass first for the opening seat before search. These are
the initial probabilities used to guide search over legal bids.

| Training deals | Mean prior for Pass | Mean prior for Vraag |
|---:|---:|---:|
| 0 | 4.0% | 3.5% |
| 2,048 | 67.6% | 4.8% |
| 4,096 | 79.6% | 5.0% |
| 8,192 | 82.2% | 4.5% |
| 16,384 | 87.1% | 2.3% |

Training samples visits with root noise. The match player takes the most
visited action without adding noise. In all 16,384 training episodes,
8,164 were redeals and only 18 ended in joined Vraag. Meegaan was legal
at 2,359 training decisions and received a visit in 1,160 of them.
Visiting a bid does not ensure it is chosen or survives a raise.

On those same 502 opening hands, the 16,384-deal model chose Pass every
time at 192 trials. It visited an average of only 4.3 of 27 legal actions
and spent 96.8% of its visits on Pass. These numbers come from replaying
the first decision with the match seed and exploration noise disabled.
They tell us little about a long timed search.

## Initial run against Rust A

Both players had 100 ms per card and 2.5 seconds per bid. Evaluation stopped
early to prioritize training. The 47 completed boards starting at seed
902900 gave 7 wins, 23 ties and 17 losses, a −1.33 point gap. The seat
cycle is incomplete. Treat this as a diagnostic only. Of 188 games,
113 were redeals. The two neural seats together lost 126 points in the
two forms of Miserie, 92 in the two forms of Vraag and 32 in Troel.
Piccolo was even.

One deal (902907) cost 84 points. Seat 2 held H2 H3 H10 C6 C7 D4 D5 D9
S3 S5 S7 S8 SK. Seat 0 dealt and showed SA. Seat 2 got +21 in closed
Miserie twice for Rust A and −42 in open Miserie twice for the network.
Without that board the gap would still have been −0.90. The logs do not
preserve the bid order. In a separate diagnostic, after a hypothetical
opening Vraag, seat 2 preferred Pass at 192 trials and open Miserie at
19,200 trials. Closed Miserie got only one visit at the higher budget.
After an opening Pass, open Miserie led at both budgets. Visit share
measures search allocation. It cannot tell us the chance of winning.

Preserve these comparisons for context. Repeated matches against the
initial or 2,048-deal weights have little value. For a future challenge
use a recent trained predecessor or the live Rust A player. Check search
coverage and the diversity of the auction before interpreting Elo.

## Self-play continuation through 49,152 deals

The [latest-weight trainer](README.md#train-from-the-latest-weights) started
from the 16,384-deal network. The original weights were identical to the
continuation's starting weights. AdamW and replay started fresh. Six CPU
workers generated 32,768 additional deals starting at seed 330543 with
48 trials per play and 192 per bid. The learning rate was 0.001. After
each batch of 64 games the trainer made 16 updates and sent the latest
weights to all four seats. It encoded 457,010 examples in 161.8 seconds
including self-play and 8,192 optimizer steps. All eight new snapshots
loaded successfully and passed a Rust inference check.

| Training slice | Redeals | Piccolo | Joined Vraag | Meegaan received visits when legal |
|---|---:|---:|---:|---:|
| First 4,096 new deals | 2,410 (58.8%) | 35 | 3 | 278 / 384 |
| Last 4,096 new deals | 2,271 (55.4%) | 107 | 10 | 370 / 434 |
| All 32,768 new deals | 18,790 (57.3%) | 492 | 30 | 2,854 / 3,736 |

These are exploratory training games with different hands and changing
weights. They leave the quality of bidding and the effect on playing strength
unresolved. No evaluation games were run for the continuation. Keep the
49,152-deal weights as the starting point for the next training run.
The local checkpoint is `tournament_results/az-next-330543/0032768.safetensors`.
The filename counts the deals added in this run.

## Why rare bids appear in self-play

A further training run started from 49,152 deals with the same 48 / 192
search budgets. This diagnostic uses **only its first 16,384 new deals**
starting at seed 363311. It adds [auction diagnostics](README.md#follow-the-learning-curve)
without changing action selection. These are exploratory decisions by an
evolving player. They do not measure the contract distribution of human
players or the performance of the app.

Of 2,515 requests, 2,148 were declined after nobody joined. A higher bid
replaced 239 before a partner joined and two afterwards. Only 90 became
Vraag alleen and 36 became joined Vraag. The search visited Meegaan on
2,035 of 2,545 legal opportunities, but chose it just 38 times. In all
2,238 actual accept-or-decline decisions the highest visit count favored
declining. Accepting alone won 30 of 90 and cost the asker 987 points
in total. Joined Vraag won 19 of 36 and cost the declaring pairs
140 points in aggregate (70 per partner role). Small and selected samples
cannot establish how profitable either bid would be on well-chosen hands.

| Bid | Sampled | Search favorite when sampled | Only one visit | Final games | Successful declarers |
|---|---:|---:|---:|---:|---:|
| Solo | 1,089 | 0 | 1,068 | 1,071 | 0 / 1,071 |
| Solo slim | 237 | 0 | 237 | 237 | 0 / 237 |
| Miserie op tafel | 320 | 50 | 205 | 304 | 36 / 308 |

Training adds 25% root noise and samples actions in proportion to visits.
A bid tried once has a 1/192 chance of being sampled. Five Solo options
each visited once would together receive 5/192. High bids can replace lower
bids and frequently survive. Open Miserie can also have multiple declarers.
These effects explain much of the skew. The policy's heavy preference for
Pass and the scarcity of played partnerships remain learning concerns.

For a future change, separate how widely search explores from how often
a low-visit action is actually played. Simply choosing the favorite would
also suppress Vraag. Check that the player still learns from enough
partnership games before changing exploration across all decisions.

## Exploring alternatives to Pass

The original training run kept its existing policy. Its first 8,192 new
deals ended in 56.3% redeals. In the 8,192 ending at 114,688 total training
deals, 39.6% were redealt and the average payout for accepting Vraag alone
went from −9.62 to +4.33. Only 112 partnerships played in that later block,
but that was up from 20. This comparison uses different hands, changing
weights and noisy training moves. A falling redeal rate by itself is
insufficient evidence that the player is choosing well.

To isolate a change in **search allocation**, use the frozen 114,688-deal
weights (`az-363311/0065536.safetensors`) with `rl_training_batch` on
1,024 identical deal seeds starting at 745102. Run once with each value
of `active_bids`. Each seat used the same frozen weights, 48 trials per
card and 192 per bid with training noise. No weight updates or tournament
were involved. The first 841 eligible openings are paired by deal. Later
auctions can diverge, so the sets of opportunities to join differ.

| Observation | Standard | Active bids |
|---|---:|---:|
| Mean visits to Vraag at an eligible opening | 18.35 | 22.89 |
| Mean visits to Pass at those openings | 156.82 | 152.97 |
| Mean visits to Meegaan when legal | 11.27 | 14.02 |
| Opportunities to join | 374 | 527 |
| Vraag alone played | 170 | 175 |
| Average declarer points when playing alone | +4.76 | +5.11 |
| Joined Vraag played | 12 | 36 |
| Average points per partner when joined | +2.58 | −0.22 |
| Solo or Solo slim played | 91 | 71 |
| Four passes | 290 | 266 |
| Declined after asking | 112 | 148 |
| All redeals | 402 | 414 |

The experiment gave both common bids more search work. Four-pass redeals
fell by 24, while declined requests rose by 36. The change did not establish
a lower overall rate or better playing strength. Keep it opt-in. Track how
many profitable bids are missed on passed hands before considering any
stronger intervention. Preserve the real zero-point settlement for a redeal.

## Half-temperature auction and rare contracts

The run beginning at seed 625455 continued from
`az-363311/0204800.safetensors` (253,952 cumulative deals). The first 32,768
new training deals used 48 trials per play and 192 per bid. The search
ranked no Abondance or Solo action first. Self-play nevertheless selected
43, 33, 12 and 14 final Abondances at levels 9 through 12, 16 Solos and
one Solo slim. All lost. Searches gave Abondance 9 an average of 3.56
visits per legal decision over the first 8,192 deals and 3.49 over the
fourth block of 8,192. The low coverage was already present at the start.

### Strong-hand diagnostic

To separate value error from action sampling, query the value head just
before the first lead. Make the player left of the dealer the bidder.
Use no Troel declaration, then the contract followed by three passes.
Give the declarer the highest N trumps for target N and fill the remaining
hand with the lowest ranks of the next suit in H, C, D, S cyclic order.
Use all four trump suits and each off-suit turned card outside this hand.
These are constructed observations, with repeated hands across exposed
cards. Values are in seat points after undoing the factor of 30.

| Contract | Positions | Available payout | Mean value at 253,952 deals | Mean value at 274,432 deals |
|---|---:|---:|---:|---:|
| Abondance 9 | 140 | +15 | −10.81 | −10.88 |
| Abondance 10 | 144 | +18 | −16.53 | −15.71 |
| Abondance 11 | 148 | +24 | −21.03 | −22.05 |
| Abondance 12 | 152 | +27 | −22.68 | −22.89 |
| Solo | 156 | +75 | −62.57 | −61.24 |

The declarer can cash every top trump in succession. With all 13 trumps
any play wins. Every estimate was negative at both checkpoints. This checks
the network before search. It cannot establish how the timed search would
bid, or whether the earlier training losses caused the error.

For a follow-up experiment, keep ordinary deals as the main training
stream. Add a small separate stream of contract starts with both strong and
borderline hands. Train on actual seat payouts and card search targets.
Keep forced bids out of the auction policy labels. Revisit the corresponding
auctions with fresh hidden hands and compare all legal options including
Pass. Measure missed opportunities and false positives on held-out hands,
then compare points on untouched random boards.

### Duplicate match against Rust A at 100 ms

The [match dashboard procedure](README.md#separate-match-dashboard)
used frozen weights `az-625455/0020480.safetensors` (274,432 cumulative
deals), seeds 941025–941049 and four concurrent workers. Both policies
had 100 ms per card and 2.5 seconds per bid. Training continued on the
same machine. Timing and search throughput can vary. Every player saw
every hand once per board. The 25th board starts an extra layout cycle.

| Final contract | Games | Neural points | Rust A points |
|---|---:|---:|---:|
| Vraag + meegaan | 56 | −16 | +16 |
| Vraag alone | 2 | 0 | 0 |
| Troel | 12 | −12 | +12 |
| Piccolo | 8 | −10 | +10 |
| Miserie | 4 | −28 | +28 |
| Miserie op tafel | 1 | −28 | +28 |
| Abondance 9 | 2 | 0 | 0 |
| Redeal | 15 | 0 | 0 |
| Total | 100 | −94 | +94 |

The network won 4 boards, tied 13 and lost 8. Its average seat result
was −0.47 against +0.47. The estimated gap was −0.94 points per seat
(95% board bootstrap interval −2.16 to +0.20). Relative Elo was −54
(−141 to +40). A mixed partnership can cancel exactly within a game.

All final Piccolo, Miserie and Abondance declarers were Rust A seats,
as inferred from individual settlements. These 15 games accounted for
66 of Rust A's 94 net points. Board 1 alone gave Rust A 42 points from
winning closed and open Miserie on the same hand in different rotations.
Excluding that board leaves a 52-point Rust lead. Board 21 added 24 points
from winning both Miserie and Piccolo. Board 6 cost Rust A 20 points
from Piccolo. The match logs record the final contract and scores.
They cannot identify displaced bids or prove which missed bids would
have paid off against different defenders.

### Rare-contract practice and the trump control

We branched from `az-625455/0077824.safetensors` (331,776 cumulative
ordinary deals). Both branches continued on ordinary seeds 703279–715566.
The practice branch restarted its optimizer and replay. It also played
eight targeted starts and, from batch two, four free auction revisits per
64 ordinary deals. Both used 48 trials per card and 192 per ordinary bid.

The table reports mean network value in seat points before any card search.
The opener has all 13 cards of one suit. For the win control it declares
that suit as trump. For the loss control it declares the preceding suit
in the engine's cyclic order. Three opponents hold all 13 trumps, so at
least one trump must be played on the opening trick. We vary the turned
card across suits outside both the declared trump and the opener's hand.
Every other seat passes. These are extreme diagnostic observations.

| Additional ordinary deals | All trumps, true +75 | No trumps, true −75 |
|---|---:|---:|
| Starting weights | −62.19 | −70.92 |
| 4,096 with practice | +8.80 | −11.04 |
| 8,192 with practice | +23.29 | +4.80 |
| 12,288 with practice | +35.98 | +12.15 |
| 12,288 without practice | −61.23 | −69.40 |

The win control covers 156 observations and the loss control covers 104.
The model learned that holding a very long suit can help, but assigned
positive value even to certain losses on average. The next curriculum
blocks add alternate trump on the same deals. Track both controls and
the separation between their values. Recheck natural hands before
inferring improvement in playing strength.

Ordinary self-play over the same 12,288 starting deals produced the
following individual declarer results. Only the free auctions on ordinary
deals count. Multiple Piccolo declarers each contribute a result.
Preferred means the sampled bid was also the most visited action.

| Contract | Without practice W/played | Practice W/played | Practice points | Preferred with practice W/played | Preferred points |
|---|---:|---:|---:|---:|---:|
| Abondance 9 | 0/6 | 50/136 | −540 | 47/94 | 0 |
| Piccolo | 0/2 | 11/37 | −215 | 10/28 | −110 |
| Miserie | 0/1 | 103/208 | −42 | 90/176 | +84 |
| Miserie op tafel | 8/21 | 20/42 | −84 | 17/38 | −168 |
| Solo | 0/3 | 0/8 | −600 | 0/0 | 0 |

All eight Solo declarations came from exploration. Abondance 9 lost
all its net points on bids outside the search's first choice. Piccolo
and open Miserie also lost points when they were preferred. Redeals
fell from 5,836 to 5,720, joined Vraag rose from 1,352 to 1,524 and
Vraag alone fell from 2,918 to 2,440. All seats changed together.
These are behavior diagnostics. Measure strength against a fixed opponent.

A second diagnostic froze the same 12,288-practice checkpoint before
training on alternate trumps. Rust replayed 256 practice starts with IDs
1200–1455, seed 12099442 and 48 trials. Of these, 148 were eligible for
a second game on the same hand. The original trump won 58 games, the
alternate won none. The network predicted a positive opening value for
14 of the 148 alternate games, including 6 of 30 Solo hands. Future
comparisons should repeat both sides. A lower false-positive count is
unhelpful if the network misses the original winners again.

### Paired search pilot, 100 / 2,500 ms

Version `56334d0` used the practice checkpoint at 4,096 deals for the
two-trick estimate. On seeds 18000001–18000006 against Rust A at the
same clock it won two boards, drew two and lost two. It earned −2 points
over 24 games (+12 on Vraag alone, −14 on Miserie, zero elsewhere).
The estimated difference was −0.08 points per seat [−2.83, +2.67].
Across 163 eligible decisions it completed 17,148 full evaluations and
8,947 intermediate readings, skipped 463 continuations, rechecked 44
paused cards and restored eight. Work counts exclude incomplete sweeps.
This verifies the mechanism. It does not resolve relative strength.

Before paired training, the frozen network at 49,152 new practice-line
deals missed one of nine original Solo wins and gave positive values
to eight out of 30 alternate Solo losses. The mean estimates were −9.65
and −23.99 points against realized means of −30 and −75 respectively.
Re-run the same check following the first paired block.

### Adaptive v2 pilot

Version `2e26616` replayed the same six seeds and weights against Rust A
as the paired pilot. It won one board, tied three and lost two. It earned
−26 points over 24 games (+4 on Vraag alone, −30 on Piccolo, zero
elsewhere). The gap was −1.08 points per seat [−2.92, +0.33]. It made
15,792 full evaluations on 158 screened decisions with 6,955 intermediate
readings. It capped 209 continuations and skipped 72. There were 19 full
rechecks and 15 restorations across full and short probes.

The observed work saved was small. The adaptive match had nine Piccolo
games versus eight for v1. The auctions use the same Rust A algorithm
but timed searches vary between runs. This precludes attributing the
score difference to the caps alone. Neither version has earned promotion.
Use fixed positions for the next search study before allocating a larger
match. Keep the 100 ms anchor unchanged.

### First frozen curriculum checkpoint against the anchor

At 397,312 cumulative ordinary deals we froze
`az-practice-703279/0065536.safetensors` and played Rust A at 100 ms
per card and 2,500 ms per bid. Seeds 18000101–18000112 covered two
complete layout cycles with two workers. Training continued. All 48
games count, including three redeals.

| Contract | Games | Neural pair points |
|---|---:|---:|
| Vraag + meegaan | 19 | +6 |
| Troel | 12 | −4 |
| Troela | 4 | 0 |
| Piccolo | 9 | −60 |
| Miserie | 1 | +14 |
| Redeal | 3 | 0 |

The neural pair won one board, drew six and lost five. It finished at
−44 points. The per-seat gap was −0.92 [−2.17, +0.17]. The league fit
put the checkpoint near 1,390 [1,192, 1,587] with Rust A fixed at 1,500.
The older network at 274,432 deals had a gap of −0.94 on a different
set of 25 boards. These samples do not demonstrate a trend.

On boards 5 and 9 the same seat lost a single-declarer Piccolo in both
rotations where the network held it. Each loss cost the neural pair ten
net points. Another twenty were lost in a multiple-declarer game on board
10. Final scores alone cannot reveal an overcalled bid or distinguish
which player made a particular card error. Retain the match log and seeds
18000105 and 18000109 for an auction replay. Test on additional hands
before assuming a general weakness from two examples.

### Paired trump training and a matched restart

From the same 397,312 weights and fresh optimizer, compare the first
128 batches of `az-factory/after-397312` with `az-control-397312`
using the trainer at `3f5fea0` and the same native wheel. Both used
seed 1099512025088, 8,192 ordinary deals, 2,048 updates, 48 simulations
and the rare practice curriculum. Only the paired run added alternate
trumps to practice. This matches training steps, not elapsed time or
replay contents. The same 148 suited starts from `rl/calibration.py`
were checked under both trumps. MAE is mean absolute error in points
between opening value and self-play settlement.

| Model | Original wins missed | Original losing hands valued above zero | Original MAE | Alternate losses valued above zero | Alternate MAE |
|---|---:|---:|---:|---:|---:|
| Parent | 4/61 | 11/87 | 15.44 | 12/148 | 17.25 |
| Control +4,096 | 2/56 | 19/92 | 15.51 | 18/148 | 19.15 |
| Paired +4,096 | 13/61 | 8/87 | 16.37 | 5/148 | 10.98 |
| Control +8,192 | 5/59 | 8/89 | 14.60 | 13/148 | 16.60 |
| Paired +8,192 | 11/60 | 8/88 | 16.21 | 0/148 | 8.62 |

All alternate hands lost with each model. The paired run improved the
estimates on those losses, but the original hands show a cost in missed
wins. Outcomes depend on each model's own play. A single restart and
a probe with no alternate winners cannot establish a strength gain.

In ordinary self-play, paired training had 3,860 redeals (47.1%) versus
3,740 (45.7%) for the control. It played 874 joined Vraag games versus
820, 146 Piccolo games versus 205 and 21 closed Miseries versus 70.
For Piccolo declarations that search ranked first and ultimately played,
the paired run won 48/104 for −120 declarer points. The control won
83/157 for +130. Those are different sets of selected hands, with other
players also changing. Check whether the loss of recall persists and
replay identical auctions before altering the deployed policy. Include
alternate-trump winners in the next independent probe.

### First shared Rust A 50 ms comparison

Frozen neural players had 100 ms per card and 2,500 ms per bid against
Rust A at 50 and 1,250 ms respectively. Both used the same six fresh
boards 18000201–18000206 and identical seat rotations. The local reports
are in `league/neural-528384-rust50` and `league/neural-397312-rust50`.
The two-worker matches ran sequentially alongside training.

| Ordinary deals | Board W/D/L | Pair points | Points gap per seat | Neural trials/s | Rust A tree visits/s |
|---|---:|---:|---:|---:|---:|
| 397,312 | 2/3/1 | −66 | −2.75 [−10.00, +1.42] | 76,286 | 16.07M |
| 528,384 | 1/3/2 | +2 | +0.08 [−3.25, +4.50] | 62,839 | 17.33M |

The throughput columns count different work and include both bidding
and play. Timed runs varied in background load. Each match had 11 joined
Vraag games, six Troels, four redeals, two open Miseries and one Piccolo.
The neural pair scored zero net on every joined Vraag. On board 4,
Rust seat 2 played open Miserie twice. It won both against the earlier
network and lost both against the later network. That single hand moved
the neural comparison by 112 points. Troel changed from −20 to −44 and
Piccolo from +10 to −10. Removing board 4 reverses the overall ordering.
The logs record results, so attribution to a specific play needs a replay.
Board rating and points disagree here. There is no basis for promotion.

On 2,048 ordinary training-style deals from seed 730010000, the 528,384
network made 511 of its 772 requests after three passes. Of the 512 solo
Vraag games, 481 were by the dealer. It chose Vraag on 67/1,687 legal
first-seat opportunities and 511/1,375 last-seat opportunities. Check
the value of asking early versus passing with the same hands before
changing partner acceptance. The earlier network played 94 Piccolos and
the newer network played eight. On the 148 paired trump probes the new
checkpoint gave no losing alternate hand positive value but missed 15
of 56 original wins. This warrants checking excessive caution.

### Piccolo defense and network width

The `rl/activity.py` default probe uses the 397,312 player to generate
observations and settlement targets. At 528,384 all 64 ReLUs were
inactive in 265 of 626 Piccolo defense decisions (42.3%). That left a
constant −1.096 point estimate and policy logits equal to their biases
before masking. It happened in none of the 210 declaring decisions.
The earlier model was already inactive in 201/626 defensive decisions.
Search can still distinguish moves through later observations and actual
settlements. Inactivity alone does not explain the earlier bidding errors.

Train another 8,192 ordinary deals plus the same practice schedule from
528,384 with the same seeds and optimizer restart. Use 64 units in the
main run and 80 in the side experiment (`b91b4bf`). The added units
start with zero outgoing weights. The first batches had identical contract
counts and 1,922 decisions each. Compare the resulting 536,576 versions.

| Measurement | 64 units | 80 units |
|---|---:|---:|
| Parameters | 71,060 | 88,804 |
| Inactive Piccolo defense decisions | 244/626 | 73/626 |
| Piccolo defense point MAE | 4.60 | 5.04 |
| Overall MAE on 14,364 decisions | 4.61 | 4.67 |
| Paired probe original wins missed | 9/56 | 4/58 |
| Paired probe alternate losses valued above zero | 0/148 | 1/148 |
| Ordinary redeals in training | 3,728 | 3,581 |
| Joined Vraag in training | 865 | 974 |
| Search-preferred Piccolo wins and net declarer points | 32/72, −120 | 40/78, +30 |

A fresh 1,024-deal check from seed 730020000 with the same observation
source found 506/1,217 inactive Piccolo defense decisions for 64 units
and 161/1,217 for 80 units. Defensive MAE changed from 4.95 to 4.88
while overall MAE changed from 4.39 to 4.41. Width consistently reduced
inactivity. The error change was small and reversed direction between
samples. Training outcomes reflect different selected hands and evolving
opponents. Keep the 64-unit line running. Test how much point information
is available across plausible hidden deals for the same observation,
then compare with network estimates and account for inference cost.

### Self-play after one million ordinary deals

The first 90,112 ordinary deals of each block give equal windows ending
at the same number of optimizer updates since a restart. They use different
hands and evolving models. Joinable means at least one opponent still
had the option to say Meegaan. Played counts exclude successful overcalls.

| Block starts at | Redealt | Asks | Joinable | Joined when possible | Played together | Played alone |
|---|---:|---:|---:|---:|---:|---:|
| 397,312 | 49.6% | 28,184 | 8,798 | 84.8% | 7,389 | 18,974 |
| 528,384 | 44.9% | 32,269 | 12,418 | 83.5% | 10,200 | 19,854 |
| 659,456 | 50.9% | 26,178 | 6,297 | 96.8% | 5,959 | 18,409 |
| 790,528 | 53.6% | 23,045 | 3,218 | 98.9% | 3,138 | 18,677 |
| 921,600 | 53.9% | 22,441 | 2,980 | 96.6% | 2,810 | 18,334 |

Most of the decrease in partnership play came from fewer early requests.
In the last window 19,461 requests followed three passes. Mean visits
per eligible Vraag fell from 23.53 in the second window to 15.60 in the
last. Visits to Meegaan rose from 107.49 to 158.95 when it was available.

At 1,011,712 the fixed paired trump probe missed 6/59 original wins and
valued 15/89 original losses above zero. No alternate hand won and all
148 received nonpositive values. The respective MAEs were 13.92 and 5.28.
On 1,024 fresh ordinary deals from seed 730030000, using the 397,312
player as the observation source, the model at 528,384 was inactive
on 542/1,232 Piccolo defense decisions. At 1,011,712 this fell to
245/1,232, yet defensive MAE barely changed (4.90 to 4.88). Declaring
MAE rose from 16.02 to 16.70. Greater activity still gives little
evidence of better Piccolo predictions.

### One-million checkpoint against Rust A

At `6e299ae` the 1,011,712 model (SHA-256 prefix `01b7b17e`) faced
Rust A at 100 ms per play and 2,500 ms per bid for both players.
Seeds 18000301–18000312 gave 12 boards with four rotations each in
`league/neural-1011712-rust100`. The two-worker match overlapped with
training and diagnostics. All 48 rotations passed the layout, weight
identity and settlement sum checks.

The neural pair won two boards, drew six and lost four for −32 points.
The gap per seat was −0.67 [−2.62, +1.00]. Its provisional league
rating was 1,446 with an approximate margin of 191 against 1,500 for
Rust A. The previous 397,312 comparison at this clock gave −0.92 on
different boards. The evidence cannot yet resolve a trend.

| Contract | Games | Neural pair points |
|---|---:|---:|
| Vraag + meegaan | 21 | 0 |
| Troel | 12 | −24 |
| Piccolo | 5 | −20 |
| Redeal | 4 | 0 |
| Miserie | 4 | +28 |
| Abondance 9 | 1 | −10 |
| Vraag alone | 1 | −6 |

Troel board 9 accounts for the entire margin. The neural pair lost 16
points in each of two rotations where its players held the same side. On board 11 the same seat
failed Piccolo in both rotations where the neural network held it.
Rust also failed both single-declarer Piccolos it played. All joined
Vraag games gave the neural pair zero net points. A partnership split
between models yields no comparative information in that rotation.
The logs lack the full actions needed to attribute card mistakes.
The network completed 44,330 trials/s and Rust A counted 12.51 million
private tree visits/s. Those quantities describe different units of work.

On 512 fresh noncompulsory openings from seed 740010000, the 1,011,712
network preferred Pass 495 times and Vraag four times with 192 noiseless
bid trials. Force each opening action on the same initial deal and let
all seats play out the auction and cards using 192/48 noiseless search.
On the 495 passes, asking averaged −6.22 against −0.60 for passing.
The next player joined 483 of those requests. There were 112 higher
scores after asking, 25 ties and 358 lower scores. One trajectory per
action cannot label an individual opening as a mistake. Forced requests
violate what the partner learned to infer from a rare early request.
Check partner selectivity before forcing more asks into self-play.
The disposable Rust harness and raw results are in
`tournament_results/replay-1011712`. This is a fixed-work diagnostic.

Before the longer evaluation policy, a separate 4,096-deal training
branch from 921,600 enabled the existing active-bid exploration option.
The control used the same parent, seeds, curriculum and step count.
Joined games increased from 119 to 142, but points per joiner fell
from +1.16 to +0.30. Redeals fell from 2,301 to 2,024 while closed
Miserie grew from 41 to 199. The paired-trump probe missed 6/61 original
wins versus 8/58, both with zero positive estimates on alternate losses.
Keep this option experimental.

## Opening passers can join Vraag

The [auction rule](../docs/RULES.md#auction-state-diagram) changed in
`8d7d3cb`. Previously an opening pass removed the seat entirely. A late
Vraag could therefore bypass every potential partner. The new auction
offers those seats Meegaan or Pass in order while the request remains open.

### Paired neural self-play

Replay seeds 19,000,500 through 19,004,595 with `rl_training_outcomes`
in batches of 64. Use 48 trials per card, 192 per bid, ordinary exploration
and bid temperature 0.5. Freeze all four seats at the same weights throughout
each column. The first two columns use the 1,261,568-deal network
(`az-factory/after-1183744/0077824.safetensors`). The third uses an
independent continuation from that file with the corrected engine, seed
19,006,000, 128 batches of 64, curriculum enabled, and learning rate 0.001.
No evaluation deal is in the additional training seed range. All three
columns start each deal with the same cards and dealer. Different searches
can consume different random draws and change the initial bids.

| Outcome | Previous auction | Corrected auction | After 8,192 more training deals |
| --- | ---: | ---: | ---: |
| Vraag announced | 1,071 (26.1%) | 793 (19.4%) | 374 (9.1%) |
| Requests with a legal join decision | 132 | 793 | 374 |
| Joined, including subsequent overcalls | 123 | 786 | 362 |
| Joined by earlier passers / return turns | — | 666 / 679 | 249 / 266 |
| Vraag + meegaan played | 118 (2.9%) | 779 (19.0%) | 354 (8.6%) |
| Vraag alleen played | 908 (22.2%) | 0 | 4 (0.1%) |
| Declined alone | 32 | 0 | 0 |
| Four passes | 2,136 | 2,416 | 2,622 |
| All redeals | 2,168 (52.9%) | 2,416 (59.0%) | 2,622 (64.0%) |
| Joined success rate | 81.4% | 69.7% | 73.7% |
| Mean points per partner | +1.46 | +0.05 | +0.54 |

At fixed weights, joined contracts increased by 16.14 percentage points
(approximate paired 95% interval +14.94 to +17.33). Redeals increased
by 6.05 points (+5.10 to +7.01). Intervals use the standard error of the
4,096 per-deal differences. Of 908 previous solo Vraag deals, 621 became
partnerships and 263 became redeals. Of the 908, 907 originally followed
three opening passes. All 665 fourth-seat requests in the corrected run
found a partner. There was no decision to play alone in that sample.

For the first 1,024 corrected deals, 155 return turns had a mean raw network
prior of 94.0% on joining and a mean search visit share of 90.3%. Squared
visits selected Meegaan 154 times. Across the full sample, returning
partners averaged −0.18 points (approximate 95% interval −0.57 to +0.20).
After the extra training they averaged +0.46 (−0.15 to +1.07). Request
frequency fell much more than willingness to join. More selective requests
can change partner outcomes even with the same joining policy. These
short self-play results cannot establish improved strength or isolate the
effect of training from ordinary checkpoint variation. Track returning
players separately before tuning bidding exploration.

### Rust decision replay

On the historical 48-board four-clock run (seed 150427, four rotations
per board), 26 of 86 redeals had missed return turns on 18 distinct boards.
Hold the original bidding prefix fixed up to each missed turn. Ask the
corrected Rust engine for that player's decision on their own hand, using
the original bid budget (0.75, 3, 7.5 or 22.5 seconds) and one Rayon thread.
Continue through earlier passers until a join or three refusals.

Rust chose Pass 26 times in 27 decisions. The only join came from the
0.75-second bidder in game 156. Its estimated advantage over Pass went
from +0.74 points at 59 draws to −0.73 at 468 draws on a 15-second recheck.
The average estimated join advantage across the 27 turns was −4.50 points.
These are selected, correlated decisions on previously declined deals.
They show little direct change to those redeals. A fresh tournament can
also change earlier decisions because every simulated Vraag now invites
opening passers.

## Pending responses at every auction level

Commit `902d091` also gives earlier passers one match-only turn at a new
Piccolo, Miserie or open Miserie while space remains. An unbeatable Solo
slim closes immediately. See the [terminal conditions](../docs/RULES.md#bidding).
The earlier section isolates the first Vraag change. For the complete
state machine, repeat its 4,096-deal test with the same 1,261,568-deal
weights and settings.

| Outcome | Original rules | Vraag change only | Complete state machine |
| --- | ---: | ---: | ---: |
| Vraag announced | 1,071 | 793 | 789 |
| Played together | 118 | 779 | 781 |
| Played alone | 908 | 0 | 0 |
| Redealt | 2,168 | 2,416 | 2,420 |
| Joined win rate | 81.4% | 69.7% | 70.0% |
| Mean points per partner | +1.46 | +0.05 | +0.10 |

Relative to the original rules, joined contracts rose by 16.19 percentage
points (paired 95% interval +14.98 to +17.39) and redeals by 6.15 points
(+5.20 to +7.11). All 2,420 redeals followed four passes. Of the original
908 solo Vraag games, 620 became partnerships and 262 became redeals.
Returning players joined 669 times in 681 opportunities, averaging −0.15
points each. Changes to other contract levels moved the aggregate totals
very little, although 363 final outcomes by contract name differed from
the Vraag-only run.

### Training after the rule change

The continuous trainer switched engines at the 1,314,816-deal boundary.
Compare its initial and 8,192-deal weights on the same 2,048 separate
deals (seeds 19,020,500 through 19,022,547). Both use the complete state
machine and the same self-play exploration as above.

| Metric | Initial | After 8,192 |
| --- | ---: | ---: |
| Asked | 376 | 136 |
| Played together | 374 | 134 |
| Played alone | 0 | 0 |
| Returning players who joined / chances | 328 / 328 | 103 / 106 |
| Mean points per returning partner | −0.18 | +1.16 |
| All-pass redeals | 1,217 | 1,467 |

The frequency of asking fell sharply while returning players still joined
nearly every time. Check both choices on identical hands, including hands
where the network prefers Pass. Better payouts on selected contracts alone
cannot tell us whether the network is missing profitable requests.

### Reopening at 2,100,032 deals

The checkpoint with SHA-256 prefix `0de35d12408f` took 0 of 62 opportunities
to join after an earlier pass on 256 new self-play deals. It explored 44 of
those joins. Mean policy probability was 0.43% and mean search share 0.40%.
There were 102 Piccolo games, 80 redeals and no Vraag partnerships.

To distinguish exploration from estimation, freeze these weights and
replay 512 separate ordinary deals starting at seed 18014398510591984.
Follow the most visited move from neural search without root noise, using
768 trials per bid and 192 per card. At every auction decision and the first
two nonforced cards, compare two searches at a quarter of those budgets
with identical starting histories, root noise and random seeds. Exclude
exchanges and the separate play-alone decision. All variants use private
observations and the clockwise reopening rules in `4378e39`.

The experimental search adapts [KataGo's forced playouts and policy
target pruning](https://arxiv.org/pdf/1902.10565#page=5). For a move
already visited, prioritize deficits below the square root of twice its
noisy prior times total root visits. Preserve the leader and trim visits
from challengers in the training target while their PUCT scores remain
below the leader's. Discard remaining singleton challengers and normalize.

| Position | Count | Ordinary | Forced | Forced with pruning | Change vs ordinary, 95% interval |
|---|---:|---:|---:|---:|---:|
| Auction | 2,820 | 0.01422 | 0.05728 | 0.00777 | −0.00645 [−0.00732, −0.00555] |
| Card | 742 | 0.01379 | 0.01916 | 0.01465 | +0.00087 [+0.00012, +0.00167] |

Values are mean sums of squared differences from the deeper search's
visit distribution. Intervals use 4,000 paired resamples of deal seeds.
Pruning improved imitation during bidding but worsened it on early cards.
It reduced the average number of bids receiving positive target weight
from 17.52 to 2.52. None of the three searches preferred joining on any
of 1,098 legal offers, including both first and returning responders.
A higher budget using the same evaluator can reproduce its errors.
Keep the existing training targets. No weights were trained on this probe.

### Where does the preference for passing arise?

At the first Meegaan offer on each of 420 deals, compare joining with
passing. On 371 deals with a card choice, compare the deeper search's
first card with its runner-up. For every comparison sample 256 legal
worlds from the acting seat's view. Play the two actions on each world
with matched random streams. After that, every actor samples from the
frozen policy on their own observation. Record the original seat's value
at its next three nonforced decisions and use the exact payout once
settled. Evaluate each predicted difference using **512 additional worlds**
from a disjoint part of the stream, played to settlement.

| First action minus alternative | First prediction | Independent payout | Mean absolute gap error at first / second / third prediction |
|---|---:|---:|---:|
| Meegaan minus Pass | −4.09 | −2.81 | 1.59 / 1.24 / 1.21 |
| Leading card minus runner-up | +0.43 | +0.16 | 0.65 / 0.52 / 0.47 |

The first leaf undervalued joining by 1.28 points [1.14, 1.41] on
average. It favored passing on all 420 deals. Independent settlements
favored joining on 24, only seven by more than two estimated standard
errors before any multiple-testing correction. For example, on seed
18014398510592371 joining went from −2.78 relative to passing at the
first leaf to +1.71 in the independent check. On seed 18014398510592441
an apparent +2.20 at settlement on 256 worlds became −0.19 on the next
512. A small sample can also overstate the case for changing the bid.

These are restricted pairwise estimates. The policy samples its replies
without further tree search, and the world sampler does not condition
private hands on the likelihood of voluntary bids. An overbid can beat
both alternatives. Longer rollouts consume more work per world.

### Does spending more on each rollout help at fixed cost?

Give each pair the number of network evaluations used by 96 shared
first-leaf worlds in bidding or 24 in play. This is a compute proxy.
It excludes card logic and wall time. Compare only complete paired
samples within the cap. Break ties with equal weight. Score the chosen
action using the separate 512-world settlement estimates above.

| Position | Stop at own decision | Mean paired worlds | Absolute gap error | Change in expected seat points vs first [95%] |
|---|---|---:|---:|---:|
| Join or pass | First | 96.0 | 1.59 | 0 |
| | Second | 53.2 | 1.50 | −0.035 [−0.077, −0.003] |
| | Third | 37.5 | 1.62 | −0.071 [−0.126, −0.025] |
| | Settlement | 14.0 | 2.18 | −0.209 [−0.288, −0.137] |
| Early card | First | 24.0 | 0.70 | 0 |
| | Second | 13.5 | 0.82 | −0.030 [−0.091, +0.020] |
| | Third | 9.5 | 0.95 | −0.032 [−0.083, +0.015] |
| | Settlement | 3.9 | 2.85 | −0.047 [−0.097, −0.001] |

The second bid prediction reduced average error slightly but introduced
nine decisions to join. Together those choices lost expected points
relative to always passing in this restricted comparison. The intervals
are exploratory and unadjusted for testing multiple depths. Keep the
first-leaf search. Test selective corrections on independent positions
before changing either training or tournament play. None of these probes
estimates Elo or compares full engines at long clocks.

### Does the result depend on short searches?

Repeat the decision pairs with disjoint simulation streams and larger
forward-call budgets. Reuse the independent 512-world payout estimates.
The entries show the change in estimated seat points from stopping at the
third private decision instead of the first, with 95% paired intervals.

| Budget multiple | Meegaan or Pass | Early card |
|---|---:|---:|
| 4× | +0.002 [−0.011, +0.016] | +0.059 [+0.011, +0.112] |
| 8× | +0.002 [−0.011, +0.016] | +0.057 [+0.012, +0.106] |
| 16× | +0.007 [−0.0002, +0.019] | +0.039 [−0.002, +0.084] |

The direction changed with more compute. At 8×, the deeper estimate
reduced average absolute error by 0.38 points in the auction and 0.11 in
play. It still favored joining on only four hands. These estimates come
from the same positions across budgets and are exploratory.

The separate confirmation uses 512 fresh deals from seed 18014398510671984,
the same checkpoint, the 8× allowance and only the third versus first
decision. Use 8,000 paired resamples per phase and 97.5% intervals for
the two selected-action comparisons. Require positive lower bounds for
both phases before proposing a full implementation. Promotion still
requires timed games against the reference.

### Independent depth check

The third-decision variant missed the prespecified threshold on the 512
new deals. On 414 first responses to Vraag, the estimated change in seat
points was +0.0061 [0.0000, +0.0244]. On 385 first card decisions it was
+0.0131 [−0.0298, +0.0602]. Mean absolute error in the difference between
the two actions decreased by 0.316 points in bidding and 0.084 in play.
Better estimates did not reliably move the choice to the better action.
Keep the current search and leave both variants outside Elo.

### Averaging suit permutations at inference

The symmetry treatment in [AlphaGo](https://storage.googleapis.com/deepmind-media/alphago/AlphaGoNaturePaper.pdf#page=8)
motivated testing the effect of suit names. Use the existing augmentation
maps at inference. Keep hearts fixed, undo each permutation on policy
probabilities and average the six legal distributions and seat values.
This diagnostic evaluates all permutations on the same observations.
AlphaGo sampled one orientation per evaluation during tree search.

Freeze the 2,300,032-deal network (SHA-256 prefix `2b4c438515c9`).
Rust self-play at 48 trials per card and 192 per bid generated 1,024 new
deals starting at seed 18014398511591984. Compare direct inference with
the six-way average on each recorded decision, excluding the exchange
and play-alone phases. Use 4,000 bootstrap samples of complete deals.

| Phase | Positions | Changed favorite | Change in mean absolute seat error [97.5%] |
|---|---:|---:|---:|
| Bid | 5,761 | 0.56% | +0.001 [−0.010, +0.012] |
| Card | 29,306 | 7.53% | −0.018 [−0.038, +0.002] |

There is no clear seat-error benefit to justify six forward passes.
Policy cross-entropy against the original visits increased by 0.00066
for bids and 0.00029 for cards. These targets favor the original search,
which generated them. No weights or search defaults changed.

### How closely do simulated replies match a deeper search?

[Guo et al. on temperature scaling](https://proceedings.mlr.press/v70/guo17a.html)
motivated testing a fixed temperature of 0.5 for simulated replies by
other seats. Square and renormalize their private policy probabilities
during auction and play. Leave the searching seat's PUCT, the root
decision and the 2,500,032-deal weights unchanged. This exploratory
temperature was chosen in advance, without fitting it to match games.

Start at seed 2^54 + 3,310,000. For each of 256 ordinary fresh deals,
play two games at 768 trials per bid and 192 per card with exploration
off, one with each reply rule. Compare both 192/48 searches at the same
positions along both trajectories. Brier scores compare direct policy
probabilities with the deeper choice. Seat errors compare the shallow
search forecast with the eventual payout only when all three searches
selected the same action. Changes are sharper minus original, with 97.5%
intervals from 4,000 resamples of entire seed pairs.

| Phase | Choices | Brier change | Same action | Change in mean absolute seat error |
|---|---:|---:|---:|---:|
| Bid | 2,972 | −0.0180 [−0.0213, −0.0148] | 2,867 | −0.071 [−0.169, +0.030] |
| Card | 12,933 | −0.0523 [−0.0554, −0.0492] | 7,277 | −0.016 [−0.031, +0.0003] |

The sharper distribution predicted deeper decisions better. The seat
error intervals still include zero. Among deeper Piccolo decisions,
including overcalls and later superseded bids, the original search
estimated +2.39 points and realized −2.74 across 138 choices. The sharper
search estimated +0.42 and realized −1.70 across 106. The selected hands
differ. Final Piccolo games fell from 136 to 106, redeals rose from 38 to
66, and both played just one joined Vraag. Keep the existing default
pending independent timed checks. These are calibration diagnostics
outside the rating pool.

### Sharper replies at match clocks

On 24 separate bids and 24 plays, changing the reply distribution at
2,500,032 deals changed one choice per phase. Both players had 15 seconds
per bid and one second per card. The Rust A reviewer used 60 seconds and
10 seconds. Mean estimated differences were +0.045 [0, +0.136] in bidding
and +0.010 [0, +0.031] in play, with 95% resampling intervals. Use first
stage bid values so the shortlist cannot censor either choice. One
disagreement per phase is insufficient to change the reply policy.

### Why does Piccolo displace Meegaan?

Use the 2,700,032 checkpoint throughout. Replay 512 ordinary self-play
deals starting at 2^54 + 4,610,000 with 192 bid trials and 48 card trials,
including training noise. Ask a second search without noise at four
times the budget to choose on exactly those histories. For comparison,
replay all 12 legal prefixes leading to a join opportunity on each of
192 fresh ordinary deals starting at 2^54 + 4,410,000. Reweight these
controls by the frequency of each exact prefix in the natural sample.

| Opportunity | Natural Piccolo choices | Piccolo on controls | Difference in percentage points [97.5%] |
|---|---:|---:|---:|
| Initial response | 126/984 (12.8%) | 13.0% | −0.2 [−3.9, +3.4] |
| Returning after Pass | 61/82 (74.4%) | 33.4% | +41.0 [+27.6, +54.3] |

The intervals resample both sets of deals separately 4,000 times. The
hands that reach a second bid are highly selected. The change in legal
history alone cannot explain this frequency. Meegaan was never the
deeper favorite on the natural histories and won the search on only
4/2,304 controls. A compulsory history says nothing about whether each
player would have made those bids voluntarily.

On the same 192 control deals, hold the second seat fixed. Compare an
opening Vraag to three passes, Vraag by the dealer and one further pass.
For each prefix compare Pass, Meegaan and Piccolo on the same 256 private
worlds sampled from hard constraints. All seats sample the frozen policy
using their own cards and public facts. Compare the first leaf forecast
on 128 worlds with full settlement on the other 128.

| Relative to passing | First forecast | Independent settlement | Forecast bias [97.5%] |
|---|---:|---:|---:|
| Meegaan on first response | −1.23 | −3.00 | +1.77 [+1.45, +2.09] |
| Meegaan on return | −2.79 | −2.60 | −0.19 [−0.43, +0.06] |
| Piccolo on first response | −2.56 | −2.71 | +0.14 [−0.24, +0.51] |
| Piccolo on return | −0.67 | −2.17 | +1.50 [+1.08, +1.92] |

A blanket bonus for joining would amplify the first-response error.
One open question is how much information other players' choices provide
about their hands. Uniform legal worlds ignore why the asker bid Vraag.

### Action probabilities from search values

[Grill et al., equation 8](https://arxiv.org/pdf/2007.12509#page=3)
suggest replacing visit frequencies with the solution of a regularized
policy optimization problem. On the 512 ordinary deals above, compute
the alternative target from the same search statistics. Set the weight
to `1.5 × sqrt(visits + 1) / (visits + legal actions)`. Use the root
value for an unvisited action.
Normalize by bisection. Compare the search prior with a second variant
using the original network prior before adding exploration noise.
No training or action sampling was changed.

The original prior reduced mean Jensen–Shannon divergence from the deeper
visit distribution by 0.0131 for bids and 0.0061 for cards. Check actual
consequences separately. For each changed favorite, simulate both choices
on 128 matched private worlds, drawing follow-up actions from the network
on each seat's own observation. Count unchanged favorites as zero.
Use the first maximum for ties, then repeat excluding tied visit counts.

| Phase | Changed / total | Mean simulated point gain [97.5%] | Excluding ties |
|---|---:|---:|---:|
| Bid | 29 / 2,996 | −0.088 [−0.169, −0.030] | −0.089 [−0.169, −0.030] |
| Card | 5,114 / 13,020 | +0.023 [+0.011, +0.035] | +0.017 [+0.006, +0.029] |

In 13 changed bids the new favorite had at most three trials. At seed
18014398514092232, one trial gave Solo in spades 82% of the alternative
target after Pass, Vraag, Pass. Independent settlement put it 74.58
points behind passing. The card signal merits another trial with
single-sample estimates pulled toward the starting value in both phases.
Keep the existing training targets. These estimates use correlated
decisions, resampled by deal, and are outside Elo.

### Testing whether bids and plays predict hidden cards

Following [Rebstock et al.](https://arxiv.org/abs/1905.10911), generate
128 hands consistent with the actor's public evidence and private cards
at each decision. Replay the history on each sampled deal. Each other
seat predicts its recorded actions using its own cards at that point.
Multiply those probabilities, skipping forced actions and the observer's
own choices. Compare equal weights, auction likelihood alone, full history
likelihood and its square root. No actual hidden cards enter the weights.

Use the 2,700,032 checkpoint on 1,024 separate training-style deals from
2^54 + 5,210,000 at 192/48 trials. Take the first legal opportunity to
join before and after the player's initial pass, plus the first choice
from the start and after 16 and 32 plays. Skip continuations through an
exchange. Score the probabilities of each unseen card's actual owner and
average within each position. The table shows Brier score changes from
equal weights. Lower is better. The last two columns use square-root
weights and report 97.5% deal bootstrap intervals and median effective
sample size out of 128.

| Stage | Positions | Full likelihood | Square root | Effective draws |
|---|---:|---:|---:|---:|
| Initial response | 828 | −0.00028 | −0.00175 [−0.00243, −0.00110] | 113 |
| Return | 189 | +0.00062 | −0.00108 [−0.00263, +0.00023] | 115 |
| Early play | 720 | +0.00325 | −0.00291 [−0.00395, −0.00184] | 95 |
| Middle play | 648 | +0.00302 | −0.01185 [−0.01400, −0.00975] | 72 |
| Late play | 538 | −0.02821 | −0.03251 [−0.03662, −0.02852] | 82 |

At midgame full weighting left a median of 33 effective samples.
Tempering helped preserve diversity. The evidence is strongest during
play. Returning bids remain uncertain. This test predicts a network's
own behavior and spends extra time replaying actions. Check independent
Rust opponents and fixed-clock seat gains before changing either sampler.

### Confirming the effect of noisy search values

On 512 fresh games at 2,800,000 deals from 2^54 + 5,610,000, repeat the
regularized target experiment with four extra observations equal to the
starting network value for each action. This reduces the influence of a
single sampled deal. The new target's favorite changed 14 of 3,051 bids
and 6,304 of 14,711 plays relative to the original visit distribution.
Using the same 128 paired world check, mean estimated seat gain per
decision was −0.010 [−0.029, +0.004] in bidding and +0.024 [+0.011,
+0.036] in play. Removing tied visit leaders still gave +0.018 [+0.004,
+0.030] for plays. Intervals use 4,000 whole-deal resamples at 97.5%.
These numbers evaluate favorites under a frozen continuation policy.
They cannot establish the effect of learning from softer targets.
Preserve the training stream and test against independent search
opponents before considering a change.

### Frozen 2,100,032 network against Rust A at 1,000 / 15,000 ms

Both policies used build `d6027fca` and the clockwise reopening auction.
The network SHA-256 begins `0de35d12408f`. At seeds 31020000–31020101
the four balanced rotations produced 408 games on 102 independent boards.
The network won 13 boards, drew 42 and lost 47. Its paired difference was
−1.62 points per seat [−2.40, −0.90] with a direct Elo difference of
−119.15 [−171.16, −71.84]. Intervals resample whole boards at 95%.
With Rust A fixed at 1500 the league estimate was 1381.

In response to a live Vraag the neural seats picked Piccolo 91 times
and Meegaan zero times in 375 opportunities. Rust A chose them 24 and
22 times respectively in 349 opportunities. The neural seats gained
points in 36 of their 98 Piccolo declarations, averaging −4.08, versus
19 of 36 for A, averaging 0. Unjoined askers went alone 7/69 times
for the network and 1/64 for A. There were 125 redeals. No rating deals
enter training or tuning. This older match does not rate later weights.

The frozen neural engine spent a median 19.49 ms beyond its bid clock
and 17.89 ms beyond its card clock, including cleanup. Rust A typically
returned 15 ms early. In 5,980 timed neural choices only two exceeded
the limit by more than 50 ms. Investigate freeing the search tree and
reserving return time in both phases before another neural rating.

## Full reopening at 2.8 million deals

The earlier [Vraag fix](#opening-passers-can-join-vraag) let opening
passers join. This is a separate comparison of the last restricted
auction (`af67c99`) with full clockwise reopening (`02c495d`). Both
versions permit a returning player to join Vraag. Full reopening also
lets that player overbid.

Freeze the 2,800,000-deal network trained under full reopening in all
four seats. Run each revision's native `rl_training_outcomes` on 1,024
ordinary deals from seed 18014398516291984 with standard exploration,
bid temperature 0.5 and 192/48 trials per bid/card. Pair the same deals
and bootstrap 5,000 times over whole pairs. The deals match, but the
search can consume randomness differently. The revision also changed
the order in which the pass features are emitted.

| Outcome | Restricted | Full reopening | Change in percentage points [95% interval] |
|---|---:|---:|---:|
| Vraag announced | 813 | 827 | +1.37 [+0.59, +2.25] |
| Vraag + meegaan played | 23 | 1 | −2.15 [−3.12, −1.27] |
| Vraag alone played | 62 | 35 | −2.64 [−4.00, −1.27] |
| Piccolo | 289 | 513 | +21.88 [+18.85, +24.80] |
| Miserie | 43 | 63 | +1.95 [+0.88, +3.12] |
| Redeal | 396 | 199 | −19.24 [−21.97, −16.60] |

The final contract label changed on 331 deals (32.3%, interval 29.5–35.2%).
Of 279 returning opportunities to join, 227 became Piccolo bids,
six became Miserie bids and 46 passed. Of 196 prior redeals that became
Piccolo, the 198 declarers averaged −0.86 points [−2.93, +1.22].
This is a selected subset. The evidence supports a change in auction
behavior for these weights. It cannot establish a strength gain, a
change in Rust A's play or how a network trained from scratch would bid.

### How often search considers joining

On 131,072 ordinary self-play deals following 2,756,608, Meegaan was
legal 267,831 times. Search visited it 221,158 times at least once,
but gave it just 435,477 visits in total, averaging 1.63 of 192 per
opportunity. It led the search 10 times, was sampled 116 times and
survived as the final partnership 75 times. Earlier passers joined
14 times in 50,390 opportunities. Piccolo accounted for 70,264 deals.

These results are consistent with an exploration problem. A very small
policy prior can yield few visits, and the visit proportions become the
next policy targets. The logs cannot establish a local minimum or how
often joining was profitable. Each block already resets AdamW and replay
while retaining the weights. Before changing the learning rate, compare
the values of Pass, Meegaan and the strongest overbid on fresh, matched
private hands with enough independent search per alternative. Keep those
hands separate from rating boards. Judge any intervention on held-out
points, calibration and performance in play as well as bidding.
