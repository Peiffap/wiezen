# Historical self-play pilot with full continuations

These measurements predate [neural leaf evaluation](README.md#what-learns).
Use revision `d206d29` to reproduce the earlier search and direct-policy comparison.

Only the PyTorch model learned. Rust A stayed fixed. The same Rust code
ran the game and evaluated a frozen copy of the network during each batch.
See [training and evaluation](README.md) for the architecture and commands.

## Three different budgets

| Stage | Card decision | Bid decision | Purpose |
|---|---:|---:|---|
| Self-play | 24 trials | 96 trials | Generate training examples |
| Checkpoint comparison | 48 trials | 192 trials | Compare against the untrained model at equal work |
| Live A comparison | 100 or 250 ms | 2.5 or 6.25 s | Compare different algorithms at equal nominal time |

One trial samples an unseen deal consistent with the actor's observations,
takes one action and simulates to a fixed settlement. These are totals across
the alternatives for one decision. With six legal cards the 48-trial
comparison tries each card once, then spends the remaining 42 according
to the network prior and the scores so far. The live comparison has no
fixed trial count. The number of simulated decisions in one trial depends
on how early the scoring condition is resolved.

## Learning curve

Revision `59ca243`, seed 314159, width 64, 64 games per batch, 16 optimizer
updates per batch, 256 examples per update. The two runs had identical
weights after 2,048 deals. The longer run continued through 16,384. Every
checkpoint below played the initial network on the same 60 unseen boards
starting at 800101, four rotations each. The points column is candidate
minus reference per seat per game. Elo uses the sign of the aggregate
score difference on each board, half credit for ties and one smoothing
draw. Intervals use 2,000 bootstrap samples of whole boards. These are
paired matchup ratings, with no universal rating scale.

| Deals trained | Board wins / ties / losses | Points gap | Δ Elo [95% interval] |
|---:|---:|---:|---:|
| 256 | 7 / 48 / 5 | +1.38 | +11 [−29, +52] |
| 512 | 10 / 44 / 6 | +1.30 | +23 [−23, +69] |
| 1,024 | 7 / 48 / 5 | +1.64 | +11 [−23, +52] |
| 2,048 | 8 / 46 / 6 | +1.63 | +11 [−29, +52] |
| 4,096 | 9 / 46 / 5 | +1.68 | +23 [−17, +69] |
| 8,192 | 14 / 39 / 7 | +1.75 | +40 [−6, +93] |
| 16,384 | 12 / 36 / 12 | +0.98 | 0 [−52, +52] |

## Equal clocks against live Rust A

Six boards starting at 807925, four rotations each, six concurrent workers.
Both players' computation varied with host contention. The same boards
were reused across checkpoints. Treat these as screening results.

| Card clock | Deals trained | Board wins / ties / losses | Points gap [95% interval] | Δ Elo [95% interval] |
|---|---:|---:|---:|---:|
| 100 ms | 0 | 0 / 2 / 4 | −3.75 [−6.75, −1.50] | −226 [−446, −102] |
| 100 ms | 2,048 | 2 / 3 / 1 | −1.17 [−7.67, +3.33] | +50 [−102, +226] |
| 100 ms | 8,192 | 2 / 4 / 0 | +2.17 [0, +5.67] | +102 [0, +226] |
| 100 ms | 16,384 | 1 / 3 / 2 | −0.42 [−2.83, +2.17] | −50 [−226, +102] |
| 250 ms | 8,192 | 1 / 4 / 1 | −0.25 [−1.00, +0.25] | 0 [−159, +159] |

The untrained network lost points on five Abondance 12 games and the
other 19 rotations were redeals. At 2,048 deals two positive boards
contributed +20 each to the candidate pair, but one board cost 68 points,
including two open Miserie losses. This explains a positive Elo difference
with negative total points. At 8,192 the 100 ms result depended entirely
on two boards, one contributing 42 of the pair's 52 points. The longer
clock did not reproduce that advantage. No time to surpass live Rust A
can be inferred from this curve.

## What to fix before scaling up

The longer run generated 271,735 decisions. Of 16,384 auctions, 10,896
ended in redeals and 2,787 in compulsory contracts. Only 2,701 reached
voluntary contracts, including 1,714 solo Vraag and **zero joined Vraag**.
In the last 4,096 deals, 896 of the 1,071 voluntary contracts were solo
Vraag. A policy can reduce its training loss by repeatedly predicting
common actions while neglecting rare alternatives.

The joined route passed a dedicated Rust test from bidding through payout.
In another 128 self-play deals starting at seed 749500, the final network
had 42 legal opportunities to join. Mean prior probability was 0.00069%.
None received a positive target after removing the initial probe. This
supports a feedback loop where a low prior prevents a second look, and
the network then learns from a zero target. It does not show whether any
specific hand should have joined.

The next controlled experiment should vary exploration during training
only. Try perturbing root priors and measure positive target coverage
by action. Keep the current evaluation search unchanged. Check new
independent boards at longer clocks with all seats under the same time
limits before promoting a model. Keep real seat points alongside Elo.

## Throughput and budget

- The short run took 19.06 s for 2,048 deals using five Rust workers.
  The longer run used four workers alongside benchmarks and tests and took
  374.21 s for 16,384 deals. This includes PyTorch updates and checkpoint
  writes. About 239 s went to generation and transferring examples.
  Rates ranged from 44 to 107 deals/s on this Intel Mac. A changing
  contract mix, especially redeals, strongly affects that number.
- A one-worker comparison padded the 8,192-deal network with inactive
  weights to isolate inference cost. All nine 32-deal batches returned
  identical 672-example targets. Across three rotated measurement orders
  under load, median times were 2.41 s at 71,060 parameters, 2.78 s at
  142,036 and 4.94 s at 283,988. This measures overhead only. Start small
  and test width 128 before spending on larger models.
- [DigitalOcean CPU-Optimized pricing](https://www.digitalocean.com/pricing/droplets)
  lists a regular 8-vCPU, 16 GiB instance at $0.25/hour. If a cloud pilot
  sustains 44–107 deals/s, 100,000 deals take roughly 16–38 minutes and
  one million about 2.6–6.3 hours ($0.65–$1.58). Five dollars buys 20
  compute hours or about 3.2–7.7 million deals at those assumed rates,
  before evaluation, setup, taxes and storage. Measure the actual instance.
  GPU training accelerates only the update step in this prototype.
  The cost to reach any specific strength remains unknown. No cloud
  job was purchased.

## How much does search add to the same network?

On 120 new boards starting at seed 907611, two seats chose the highest
legal policy probability with a single network call. The other two used
the identical 16,384-deal checkpoint with 48 trials per play and 192 per
bid. Each seat assignment rotated four ways per board. Neither side trained.

The search side gained **0.72 points per seat per game** relative to direct
play (95% board bootstrap interval +0.33 to +1.17). It won 17 boards, tied
101 and lost two. On 64 boards all four rotations were redeals. The direct
side recorded zero tree trials. Across 480 games it lost 346 points in
total, including 284 in the 108 Vraag alone games. The logs do not isolate
whether bidding, defending or declaring caused this difference. This
comparison measures the benefit of extra work for one checkpoint. A
policy trained without any search could behave differently.
