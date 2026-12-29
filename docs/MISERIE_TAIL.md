# Tail diagnostic · set aside from the primary study

Use the single already-identified synthetic d981000000000013 case after Vraag, Piccolo (IDs 53,55). This was selected because it was costly. Do not count this as an independent test, promotion evidence, or incidence estimate. Reuse the pinned 775b6f9 with inert pilot hook for both A and v2. First audit the exact screening/confirmation raw records of both original repeats, including paired uncertainty, survivors, ESS and menus, on d9a1. Price under the already frozen 512-sweep A and earlier B reviews and disclose that mismatch.

Next on 32 disjoint dc20 selection streams, paired A and v2 at the same frozen work allocation (A 100, v2 96). Interleave orders. On the first eight repeat at 400 and 384. Predeclare two additional independent 512-sweep all-action v2 review streams dc21. Summarize selected IDs, whether Pass survived, how often Misérie survived, estimated relative points on the fresh reviews, repeat error and changes in effective samples. Include every repeat even if the original mistake never recurs. This is a fixed-work diagnostic conditional on a single hand, so uncertainty across seeds addresses Monte Carlo noise only.

**Archived diagnostic.** Run the command below from a clean checkout of
[09ba8b2](https://github.com/Peiffap/wiezen/tree/09ba8b253f0a1a119f34dde4d905c68f7033244c0b2c05b8774c05818ff426a7).
Use the panel and control folders from the
[existing-data comparison](ORDERED_MECHANISM.md). Run at the same
verified probe identity in a fresh directory, during an agreed slot.

```sh
RAYON_NUM_THREADS=1 nice -n 15 uv run --no-sync python -m experiments.ordered_study.tail \
  "$NEW_OUTPUT" "$DEPTH/natural-003" "$ROOT/natural-003"
```

The two effort levels share selection streams for the replicated subset.
A loss is Pass value minus the selected action's value, averaged across
both independent reviews. Negative values favor the selected action.
The calculations use the original menu and include all agreements.

## The original decision

Both Pass and Misérie reached the fresh confirmation stage of the
costly v2 selection. Misérie moved from −15.01 in screening to +7.31
in confirmation, while Pass moved from +1.00 to +3.25. Only 8.15
effective samples remained out of 48 fresh draws. The estimated
advantage of 4.05 points had paired standard error 6.35. The second
v2 stream priced Misérie at −8.19 and Pass at +0.62 on 8.16 effective
fresh draws. Rust A chose Pass twice.

The original independent A and absolute-seat ordered reviewers
estimated costs of 13.33 and 11.00 points for that overcall. The
choice changed on fresh evidence with both alternatives still
available. Discarding Pass in screening cannot explain this example.

## Independent repeat checks

The new 512-sweep v2 reviews valued Pass at +3.03 and +3.20,
Piccolo at −0.27 and −0.96, and Misérie at −9.58 and −8.49.
Mean costs relative to Pass are 3.73 points for Piccolo and 12.15
for Misérie. Both reviews use the same model with independent seeds.
The original frozen probe SHA-256 starts with `ff86f17de150`.
The harness was `09ba8b2`.

| Policy | Sweeps | Seeds | Pass | Piccolo | Misérie | Misérie confirmed | Mean fresh ESS on Pass | Mean cost vs Pass | Mean visits |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 100 | 32 | 20 | 12 | 0 | 31 | 20.97 | 1.40 | 8.50M |
| v2 | 96 | 32 | 17 | 15 | 0 | 27 | 9.66 | 1.75 | 8.18M |
| A | 400 | 8 | 7 | 1 | 0 | 7 | 79.56 | 0.47 | 28.49M |
| v2 | 384 | 8 | 5 | 3 | 0 | 8 | 35.07 | 1.40 | 32.06M |

Pass always reached confirmation. On this hand the original large
reversal did not recur, although the more frequent Piccolo choice
still carried a cost under both longer v2 reviews. Even zero Misérie
choices in 32 new independent repeats gives a one-sided 95% binomial
upper bound of 8.94% for this hand at this effort
(`1 - 0.05 ** (1 / 32)`). The eight higher-effort repeats reuse seeds.
They cannot be counted as eight additional independent trials.
The observed swing is consistent with noisy confirmation at low
effective sample size. It cannot identify a systematic bias or
establish safety. All original losses remain in the earlier report.
