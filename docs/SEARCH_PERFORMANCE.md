# Rust search performance

> Historical experiment. Use the [current evaluation guide](EVALUATION.md) for new runs.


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

## Consecutive ranks at equal clocks

At `dd58b3e`, A uses the speedups above and the shared live ranking.
The old timing tie-break is retired. B applies one change. Within each
suit, search the lowest card of each strictly consecutive run in a seat's
private holding. Keep public cards separate. Apply the same rule to table
decisions, simulated turns and private trees, including during bidding.
All 8,191 nonempty suit holdings were checked for identical trick strength
against outside cards within each group. This cannot guarantee identical
information conveyed by choices or identical search behavior.

Historical rank grouping run, seed 971026, using the earlier duplicate driver.

All 48 rotations completed, including 17 declined solo redeals. Each
agent used one Rust thread. Bids had 25 times the card clock. Some
verification work ran concurrently. Absolute throughput can change with
system load. Visits count repeated positions and incomplete comparisons.

| Player | Points | Declaring | Defending | Visits per bid | Visits per card search | Grouped / legal cards |
|---|---:|---:|---:|---:|---:|---:|
| A 100 ms | +35 | +87 | −52 | 31.82M | 1.15M | 0 / 1,421 |
| A 250 ms | −11 | +42 | −53 | 79.43M | 3.07M | 0 / 1,350 |
| B 100 ms | −23 | +45 | −68 | 31.76M | 1.09M | 257 / 1,384 |
| B 250 ms | −1 | +58 | −59 | 80.67M | 2.87M | 262 / 1,453 |

B grouped 519 of 2,837 searched legal options (18.3%). In 34 decisions
only one representative remained. Those searches stop after one successful
batch. The estimates there have very few samples.

### Matched work

The analysis matched the same clock, hand, seat, board
and public history. After choices diverge there may be no more matches.
Exclude unjoined decisions and forced moves. For bids take maximum
evaluated samples across actions including rechecks. For cards take
maximum completed samples across candidates. A single deal can be used
for multiple candidate evaluations.

| Decision | Matched | A deals | B deals | Change | A visits | B visits | Different choices |
|---|---:|---:|---:|---:|---:|---:|---:|
| Bid 100 ms | 45 | 97.1 | 108.5 | +11.7% | 31.25M | 31.19M | 7 |
| Bid 250 ms | 43 | 202.7 | 217.1 | +7.1% | 77.80M | 78.03M | 2 |
| Card 100 ms | 6 | 19.0 | 20.2 | +6.1% | 1.37M | 1.39M | 2 |
| Card 250 ms | 7 | 32.1 | 39.7 | +23.6% | 3.65M | 3.80M | 3 |

Across matched decisions the ratios of means give 8.6% more sampled deals
in bidding and 17.7% more completed deals in play. Counting interrupted
card attempts gives 17.4%. Visits rose only 0.1% and 3.5%. None of the
five different card choices involved switching within a single run.
Thirteen matched card searches are too few to estimate the general gain.

### Interpreting the score

B minus A in points per seat per game was −1.21 [−4.33, +1.21] at 100 ms
and +0.21 [−1.83, +2.42] at 250 ms. Pooling clocks gave −0.50 [−1.17,
0.00]. The intervals resample complete shuffles. Only boards 4, 8 and 9
gave unequal totals between the two versions pooled across clocks.

On board 9 the same seat played Miserie three times. B 100 lost 21
points in game 35 when its last club, the ten, was forced to win trick
four. In game 36 A 100 also played the five on trick one and the ten on
the next club lead, but an opponent still had the king and won that
trick. B 250 also won the contract in game 33. Attributing the loss to
rank grouping or a clock would overlook the changed defensive play.
B 100 attempted four Miseries and made two. A 100 made both of its two.
The two longer clocks disagreed on only two matched bids, both cases
where A chose Miserie and B passed.

Keep A live. Confirm any strength claim with independent shuffles,
longer clocks and more matched play positions. See the [forecast
audit](FORECAST_AUDIT.md) for a separate check on the effect of time.

## Standing price lifetime check

At each historical bid the scorer visits one menu, with distinct
standing contracts. A nested invitation or unjoined decision also has
no second use for its price. In contrast, the same private responder
can price a contract for several root candidates. Keep both exact and
resumable prices for that bidder within the sweep. Changing its evidence
still clears both.

Use the [instrumented revision](https://github.com/Peiffap/wiezen/commit/93849addbbdfbf93403b581ec61d943e6e5628097da845afb8420d80f69023db)
for the following fixed-work check. The
test runs one pricing implementation with and without storage for
single-use bidders. It records exact hits, rejections from a stored bound,
resumes, writes, initial vector allocations, capacity growths and boxed
partial prices. It compares all root sample points, weights, standing and
joined outcomes, action values, paired gaps, work and sampler ticket digests.
It counts vector requests at capacity and boxes on insertion. It does
not measure allocator overhead, peak memory or elapsed time.

```sh
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=1 RUST_TEST_THREADS=1
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml \
    --release --features rl --lib one_menu_cache_lifetime -- --nocapture
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml \
    --release --features rl --lib auction::tests
```

For the recorded [volunteer study](VOLUNTEER_SCALE.md), point ROOT at
its sealed directory and PROBE at the instrumented release test executable.
Use a fresh destination. Replay the scale-two actor requests only.

```sh
D=$(mktemp -d)
for k in 0 1 2
do
    src="$ROOT/prices-2-$k"
    WIEZEN_ORDERED_INPUT="$src/bank.in" WIEZEN_ORDERED_OUTPUT="$D/out-$k" \
        WIEZEN_PRICES_OUTPUT="$D/prices-$k" WIEZEN_PRICE_CUT=0 \
        "$PROBE" --exact table::ordered_probe::ordered_bank --ignored --test-threads=1 || exit 1
    cmp "$D/out-$k" "$src/bank.out" || exit 1
    cmp "$D/prices-$k" "$src/prices" || exit 1
done
```

### Results on 29 December 2026

The test binary SHA-256 was
`474c54a152b6a2452a9ced48169e990b598a461a765ca5c37d856c34f9f3548c`.
Each policy saw the same five synthetic views on seed 0, including an
opening, a live and a reopened invitation, unjoined Vraag and a displaced
Misérie followed by play. The live invitation used 16 sweeps including
confirmation. The others used three. These are parity cases on one deal.

| Policy | Visits per side | Unused writes | Initial allocations | Growths | Paused boxes |
|---|---:|---:|---:|---:|---:|
| Rust A | 1,490,376 | 2,159 | 1,309 | 102 | 0 |
| Bounded replies | 1,414,520 | 1,940 | 1,090 | 102 | 854 |
| Ordered outer v2 | 1,513,336 | 2,478 | 1,445 | 129 | 0 |

None of the 6,577 writes to single-use bidders yielded a hit or resume.
Removing them preserved all 1,320 root outcomes and 4,418,232 visits per
side. Reusable bidders kept 27,526 exact hits, 13,342 bound rejections and
220 resumes. All 498 volunteer menus and their meters matched b94b789
byte for byte. Keep the reusable cache and remove the temporary counters.
No clock or playing-strength comparison was made.

## Measuring storage for private contract trials

**Plan only, after #191 and a separate slot.** The preceding check
concerned cached prices. Inside one price, [`Trials::points`](../rust/src/auction.rs)
keeps a vector of trees keyed by resolved `ContractSpec` and the four
exposed hand masks for open Misérie (empty otherwise). Even one key can
allocate. Would keeping the first entry inline with a vector for later
keys save enough to justify larger local variables and larger paused
prices? Keep menu reservation separate.

### Measure the existing path first

Pin the reviewed source, compiler, target, features, fixtures and streams.
Use the [56 development decisions](REPLY_MEMORY.md) in order at 96 fixed
sweeps. Reuse the five synthetic views above, the 498 ordered menus and
[case 210](EXPERIMENTS.md#exact-bounds-on-private-auction-replies) for
resume coverage. Separate Rust A, bounded replies and ordered outer v2.
Compare each policy only with itself. Keep stress cases separate.

- Count logical `Trials` lifetimes with zero, one and multiple distinct
  keys. Give counts, fractions, key and call histograms, first allocations,
  growths, final and maximum length and capacity. Break down by phase,
  effort, bid family and originating caller (A evidence, ordered prices
  or reusable replies). Within each, separate standing prices, the local
  `vraag_value` accumulator, nested join/pass and solo acceptance.
  Attribute each allocation once, including nested work. Report the
  peak simultaneous key count per reset interval as well as distinct
  keys over the whole lifetime.
- Separate a missing primary, exact hit, cached rejection and empty
  temporary replaced on resume from a real zero-key accumulator such
  as all invitations and solo play declined. Follow a prefix through
  moves, pauses, resumes and disposal as one lifetime. Count box requests
  each time it is parked. Record cancellations and errors separately.
- Measure actual byte sizes and alignments on the target with Rust
  `size_of`, `align_of` and `size_of_val`. Compare the current layout
  with a layout-only first-entry model. Include the entry tuple,
  `Option<Entry>`, vector header, `Trials`, inline `Prefix`,
  `Box<Prefix>` handle and allocated pointee, `Price` and
  `(Standing, Price)`. Separate release layouts from the extra test
  counter. Report maximum simultaneous local and parked prefixes, vector
  payload and independent edge and tail capacities. Local type sizes
  alone cannot establish stack usage.

### Checks before considering a storage change

1. Preserve insertion order and repeated access to the first and later
   keys. Exercise A–B–A lookups, different partners in anonymous Troel
   and Troela, compulsory leads, distinct exposed open Misérie hands,
   multiple possible joiners and all-decline worlds. Check resolved
   specs, exposure, rank barriers, forced opening and legal masks.
2. In `price_until`, the first eligible cutoff after a completed world
   takes the ceiling from `prefix.trials.0[0].0`. Keep that first key
   across overflow and resume. Never bound Troel or Troela this way.
   Match the remaining weighted sum in order, upper bound bits and tie
   cutoff. Exercise an exact hit, another rejection, a weaker incumbent,
   a resumed exact observed price and invalidation on reconditioning.
3. Trace tree creation and drop order by key, including pauses,
   cancellation, error exits and test-only resets before calls 33 and
   65. Compare with the pinned vector trace. [`Tree::new`](../rust/src/tree.rs)
   takes both thread-local spare buffers. Drop skips zero edge capacity,
   otherwise clears the tree and keeps the larger capacity independently
   for edges and tails. Check ties, the next tree's incoming capacities,
   and no stale state after a failed or cancelled call.
4. Require identical ticket order, sampled hands, private paths, per-draw
   outcomes, weights, menus, bitwise prices and paired gaps, selections,
   stage counts and visits. Stop on any drift.

Keep counted traces separate from a calibrated heap run. Measure calls,
gross requested bytes including successful resizes, peak live bytes above
baseline and including incoming spare, retained spare and unexplained
residual. Separate cold and warm decisions. Show paired totals, medians,
95th percentiles and worst cases by phase. Parked trees are already in
the live total. Only propose implementation after reviewing potential
net savings including overflow and boxing costs. Require matched parity
and actual allocation and peak evidence before adoption. Any throughput
claim needs a separate uninstrumented comparison.
