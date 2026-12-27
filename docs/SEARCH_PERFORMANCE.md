# Rust search performance

## Fixed-work checks before contraction

The reference was `84bee6f` in release mode on an Intel i9-9880H. Two
single-worker profiles of game 35 from seed 615029 sampled nine seconds each
of bidding and opening play. Rust tree trials accounted for 65% and 64%
of active top-of-stack samples. Advancing a position took another 9%.
The profiles did not suggest a large cost from copying Python values.

The 120 non-shared, non-compulsory rotations from seed 412803 were replayed
in original game order. At eight private draws, four repetitions visited
16,865,688 positions. 24.3% had one legal card and 95.3% inserted a new
edge. A test-only Rust harness compiled the variants in the same binary.
It used two repetitions per case, seeds `541720 + 100 × game + repetition`
with repetition starting at zero, no wall clock cutoff, the A ranking,
and the same outcome hash and visit count for every variant. Eight rounds
rotated measurement order. Concurrent calibration work and clock variation
make small differences uncertain.

| Cumulative changes | 8 private draws, 120 cases | 32 private draws, every fourth case |
|---|---:|---:|
| Original | 682 ms | 940 ms |
| Compact tree and backup path | 671 ms | — |
| Reuse tree allocation across turns | 632 ms | — |
| Skip unnecessary selection math | 612 ms | 837 ms |
| Compute normalized settlements together | 570 ms | 791 ms |
| Cache exploration bonuses | 565 ms | 769 ms |

The columns give median elapsed times. The final version completed identical
work faster in all eight rounds. Median paired throughput rose 18.5% and
22.0% respectively. Each run counted 8,540,212 or 8,724,052 visits. The
cache alone gave a paired −0.9% at eight draws and +3.3% at 32. Keep its
small table for deeper searches. These measurements cover card continuations
only. They cannot establish a full tournament speedup or playing strength.

- A tree edge shrank from 40 to 24 bytes. Each private tree has at most
  13 root actions times 32 draws. Revisit the 16-bit counters before
  increasing that limit or sharing trees across decisions.
- Clear the tree between actors. Reuse its capacity without carrying
  search evidence from one seat to the next.
- Forced choices retain their path statistics. Selection skips the bonus
  when there is only one possible card and skips the hash and modulo when
  adding the only remaining unexplored card.
- Compute all four normalized rewards from a single settlement. Test against
  individual scoring for every contract family and co-declarer count.
- Cache the exact UCT exploration term for availability and visit counts
  through 32 and use the same formula beyond the table.
