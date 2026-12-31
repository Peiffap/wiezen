# Does the longer fit work at the reference table?

In the 4,096 new opportunities on research revision `5a35c32`, the
bidder alone gained 0.0149 points per opportunity. Its ordinary paired
95% interval was +0.0016 to +0.0279. Allowing for the three comparisons
widened that to −0.0015 to +0.0305. Gains by simulated next seat ranged
from +0.0071 to +0.0193. Vraag frequency rose from 10.9% to 13.6%.

The solver changed the longer fit's score by −0.0016 (ordinary 95%
interval −0.0097 to +0.0052). Both changes together gained 0.0133
(−0.0016 to +0.0278), with next seat +0.0006 (−0.0161 to +0.0181).
The solver cost 8.77 points on 110453 and gained 5.41 on 106739.
Removing just the two worst losses reverses its average sign. Keep all
deals. It accepted 6,732 of 17,970 eligible calls. Late card time
averaged 50.9 versus 83.7 ms. No deadline misses, with external load
over the quiet thresholds in 66 of 1,142 samples. The previous 1,024
opportunities were separate and inconclusive.

## One change to test

The timed study compared both fits using a common research search and
four simulated next players. Now test only the bidding change using the
actual reference code at `dd74364` for every seat, including prior
passes, response prices and future decisions. Freeze both fits. The
candidate retains the 5.5 centre, doubles the influence of the estimated
point advantage and removes the separate penalty per pass. Public passes
still change the sampled hand distribution.

Use 16,384 fresh deals starting at `0xebf2000000000000`, 32 bidding
sweeps and 8 card sweeps. This measures fixed work. It cannot establish
human compatibility or speed. The reference plays every deal. At each
reached Vraag opportunity fork once to the other choice on the same
deal. Replay the prefix with the identical decision keys. All following
actions, including later invitations, use the reference. Score both
branches using actual seat settlements. Weight their difference by the
change in invitation probability. This integrates the bidder's own coin
without assuming a partner joins. Earlier seats never depend on that
coin. Only one seat changes at a time.

The sole primary outcome is the mean change in points for a uniformly
chosen seat per original deal. Sum its four possible seat effects and
divide by four, assigning zero to unreached seats. Report a paired 95%
interval from 20,000 whole-deal resamples with NumPy default_rng seed
202612313 and linear percentiles. Also show the next seat, results by
prior passes, invitation rate, partnerships that stood, makes, failures
and adverse deals. Keep all redeals, overcalls and zero effects. No
interim claims. A positive lower bound warrants a timed reference check.
If unresolved, inspect the sources of uncertainty before scaling up.

## Reproduce on this research branch

Run from the root with a fresh destination and no competing timed jobs.

```sh
out=$(mktemp -d)
RAYON_NUM_THREADS=12 nice -n 12 uv run --no-sync cargo test --locked \
  --release --manifest-path rust/Cargo.toml --features rl \
  table::tournament::crossplay::transfer::natural_tables -- \
  --exact --ignored --nocapture --test-threads=1 >"$out/output.txt"
```

Each offer records seed, preceding passes, acting seat, sampled action,
best alternative, both invitation probabilities, price gap, acting seat
points after asking and after the alternative, the same two points for
the next seat, joining seat (4 if none), standing partnership flag and
both weighted point changes. Each board ends with its seed, number of
offers and visits. Require every board in order and a passing test.
The benchmark stays on this branch for reproduction. No live switch.
