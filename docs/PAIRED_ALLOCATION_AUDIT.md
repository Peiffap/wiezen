# Paired search allocation, 28 December 2026 UTC

**The capped search picked the same bid as the original shortlist on all
96 comparisons across 24 new synthetic hands.** At 256 sweeps it used
13–34% fewer tree visits across the three groups. At 96 sweeps the
reduction was 2–9%. This checks fixed work and decision consistency.
The pilot cannot establish a speedup, equal-clock playing strength or
safety for rare contracts. Keep every hand here outside promotion.

## Where the work went

Each sweep evaluates every remaining option on one hidden deal. At
halfway, the original policy confirms Pass and the three highest priced
other bids. [Paired screening](EXPERIMENTS.md#capped-confirmation-and-paired-precision)
can stop testing a bid earlier. The capped version rechecks Pass and up
to three surviving alternatives on fresh deals, with twice the private
effort. A sole survivor still receives a fresh estimate. Fixed sweeps
leave no extra draws to redistribute among finalists.

| Development hands | Sweeps | Root evaluations | Tree visits [95%] |
|---|---:|---:|---:|
| Ordinary, 6 | 96 | −16.8% | −3.0% [−7.1, −1.4] |
| Structured, 6 | 96 | −27.4% | −8.9% [−20.7, −3.0] |
| Enriched, 12 | 96 | −16.6% | −1.9% [−2.7, −1.2] |
| Ordinary, 6 | 256 | −50.5% | −23.1% [−31.9, −14.8] |
| Structured, 6 | 256 | −59.7% | −34.1% [−39.2, −28.8] |
| Enriched, 12 | 256 | −44.2% | −13.1% [−16.5, −9.6] |

Changes are ratios of capped to original totals minus one. A root
evaluation charges one bid once on a completed deal. Visits include
nested play. A bid can be cheap after a quick settlement or reuse
another bid's continuation. Resample whole hands within group, keeping
both repeats and arms together. Limits use 10,000 percentile replicates
with NumPy default_rng reinitialized at 20261229 per cell. They describe
sensitivity to this small collection of hands.

## Did a good bid disappear?

Use two independent all-action private reviews, each with 256 deals and
eight private draws. A shortlist covers a review if it retains at least
one tied maximum. For exclusion loss select the best legal and best
retained actions on one review, price their difference on the other,
then reverse roles and average. For decision loss compare the full-menu
leader with the actual decision in the same way. Keep negative estimates.
The difference in decision loss between policies reduces to pricing the
two actual choices on both independent reviews. Use actor settlement
points across all outcomes, including displacement.

- No early gap cut removed all favorites of either review. The cap and
  original shortlist each missed one review's favorite on three of four
  trials of **one** two-suit hand, 20023. Abondance 11 ♣ led 10 ♠ by
  only 0.12 points (paired SE 1.13) on one review. The other favored
  10 ♠ by 3.79 (SE 1.34). This remains unresolved.
- The capped and original lists differed on 8 of 48 trials at 96 sweeps
  and 27 of 48 at 256. Identical final decisions give zero difference
  in measured decision loss. They can still be wrong together.
- Confirming **all** survivors changed two decisions per budget compared
  with the cap, all on two-suit hands. Across the 12 enriched hands,
  estimated additional loss for the uncapped policy was 0.03 points
  [0.00, 0.08] at 96 and 0.20 [0.00, 0.49] at 256. At 256 on hand
  20022 the wider list selected Abondance 10 ♠ over Vraag. The two
  reviewers favored Vraag by 1.92 and 4.02 points. These estimates
  depend on the simulated replies and only a few changed cases.

### Uncertainty after selection

A comparison can remain unresolved even if the option got no fresh
draws. At 96 sweeps, 387 of 421 rank exclusions still had
`contender=true` against the final winner. At 256 it was 24 of 45.
This also happened for 35 of 553 and 79 of 960 early gap cuts,
respectively. In all 114 such cuts the screening comparator differed
from the final winner. These are counts of option rows. The contender
flag gives no calibrated probability of a mistake.

For cards, replayed exhaustive prefixes matched the reported gaps and
standard errors of 56 representatives across 32 late hands, with 21
aliases charged no additional samples. Five hands had a cut. In four,
subtracting the displayed final EVs gave a different answer. On position
745, action 44 stopped after 100 draws while the winner reached 256.
Differencing successive cumulative point totals for the first 100
unweighted draws yielded a mean paired loss of 1.70 and a standard
error of 0.377525. Always price both actions on their common prefix.

### Why test private depth?

An earlier diagnostic included [historical stress hands](EXPERIMENTS.md#can-the-shortlist-drop-a-competitive-rare-bid).
On Solo 3 the uncapped 96-sweep change from Abondance 10 ♥ to 11 ♦
was worth −1.73 points at four private draws but +3.05 at eight,
averaging two 256-deal reviews using the same outer streams across
depths. On Solo 4, Solo without trump beat 11 ♠ in fresh confirmation
but trailed by 9.50 and 9.27 on the two deeper reviews. Smaller sampling
errors cannot correct systematic changes in the private policy.

## Reproduction

Use one worker and the hashes below. Policy names refer to these pinned
builds. Later releases can change what `rust_a` means.

| Source | Native SHA-256 prefix | Use |
|---|---|---|
| 991366e | b7bcb0df3248 | Uncapped adaptive_auction |
| a01cf8b | 50865de3c42d | Original rust_a and capped adaptive_auction |
| 03b9170 | acb6b804691b | [Test probe](ORDERED_PROBE.md#fixed-work-decisions), A review |
| 67368cb | 47efeb402fd5 | Separate reference-switch check on eight bids and 32 late plays |

Construct synthetic IDs 20000 through 20023 in order. Seed expressions
use zero-based indices. No forecast, outcome or pilot price selected
these hands.

1. For indices 0–11 call `position_case` with the following scenarios
   in order. Use ordinary_bid six times, then join, reopened, overcall,
   suit_raise, simultaneous, declaration. Start each at
   `(0xd951 << 48) + (index << 24)`, advancing to the first distinct
   bid observation with more than four legal actions. Only suit_raise
   needed retries, advancing by two.
2. For indices 12–23 use an empty prefix and add these hexadecimal offsets
   to `0xd950 << 48`. These are undeclared openers selected by the
   actor's hand. First four per group, two-suit filter first on overlap.

| Opener | Offsets |
|---|---|
| Two aces, six or more in one suit headed AKQ | e, 1fb, 223, 231 |
| No card above ten, at least three twos | 8d5, cf6, e68, ee3 |
| Two suits, both headed AK, at least one queen | 6ae16, 1bee4e, 254a32, 25c702 |

Replay each observation with `position_search` and a fresh SearchProfile,
`trace_bids=True`, and on a01cf8b `comparisons=True`. The search seed
is `(tag << 48) + id`. For tags 0xd953 through 0xd956 use 96, 256,
96 and 256 fixed sweeps respectively. Sum screen and confirmation
counts by legal ID and check against `full`. Check shared-stage prices
on equal counts, the cap against the surviving screen ranks and each
trace against the stage boundaries. For review use tags 0xd957 and
0xd958, each with the following probe fields after deal seed and prefix.

```text
sweep 256 search_seed unused_seed 2 1 2 0.05 0.5 A review 8 0 0
```

Set `unused_seed` to `search_seed ^ (1 << 56)`. For the earlier depth
diagnostic use empty prefixes and deal seeds 16938319673528428889
(Solo 3, ID 10027) and 16938319673530296036 (Solo 4, ID 10028).
Use search tags 0xd930 and 0xd932 respectively at 96 sweeps, and
review tags 0xd940 and 0xd941 at both efforts.

For the card check use the following multi-action development plays
from positions-001 with at least 40 cards played. Use tag 0xd95a, 256
sweeps and an exhaustive replay at each unique overlapping count.

```text
607 613 628 678 710 713 737 745 756 778 787 789 790 797 829 834
844 856 867 887 899 918 938 944 949 959 965 968 974 980 993 997
```
