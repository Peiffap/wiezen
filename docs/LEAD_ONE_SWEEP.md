# A single sweep made opening-lead forecasts worse

**Decision · 29 December 2026 · Reject the one-sweep estimator.** Keep Rust A
and the existing opt-in ordered auction model. Do not advance this estimator
to a seat-value trial. It made ownership predictions worse on both strategic
and uniformly random leads, while costing about ten times as many visits
per voluntary teacher bank. Whether another estimator could learn useful
information from a lead remains open.

## What the next player could infer

A Rust A teacher played 144 fresh synthetic auctions at 192 sweeps.
There were 72 finished deals, 72 openings and three exchange steps.
On each playable deal we observed two possible first cards from the same
hand. The teacher used 12 sweeps and the usual random choice within an
equivalent group. The control picked uniformly among legal physical cards.
Both branches revealed the played card's owner. Only the teacher could
also convey a preference.

For each branch we sampled two independent banks of 64 legal hands from
the next player's view. Each forecast in a bank used the same proposals
and ordered bid weights. In each proposal the hypothetical leader saw
only its own hand and the public record before leading. We replayed any
exchange and respected the original disclosure timing.

The raw estimate gave the observed card probability 1/m if one sweep
selected its group of m cards, and zero otherwise. The primary estimate
averaged that probability with 1/L for L physical legal cards. A single
group required no search. A wholly unsupported raw bank fell back to
the bid weights. Smoothing also left those banks unchanged.

All 288 banks completed. The 29 compulsory openings gave exact identity
controls. Of 43 voluntary openings, two had coincident physical cards
and 41 differed. We kept both repeats and both branches of every deal.
No voluntary deal had an empty score set or a single actual group.

## Owner log loss

The primary result is the change from bids alone to the smoothed estimate
on voluntary teacher leads. Positive means worse. Exclude the played card,
known cards and mechanically forced owners using Rust feasibility. For
reporting, mix 0.001 uniform mass over feasible seats into each forecast.
Average negative log probabilities over cards, then repeats, then deals.
Intervals are descriptive 95% paired bootstrap intervals from 10,000
whole-deal resamples. Loss is in natural log units per card.

| Population | Bids alone | With lead | Change [95% interval] |
|---|---:|---:|---:|
| Teacher, all eligible cards | 1.135596 | 1.193134 | +0.057538 [+0.033072, +0.084060] |
| Uniform, all eligible cards | 1.130929 | 1.164092 | +0.033163 [+0.016497, +0.051458] |
| Teacher, common cards | 1.135748 | 1.192427 | +0.056679 [+0.032537, +0.083084] |
| Uniform, common cards | 1.129557 | 1.161479 | +0.031922 [+0.015077, +0.050320] |

On cards eligible under both leads, the teacher change minus the uniform
change was **+0.024757 [−0.000610, +0.051491]**. That interval includes
zero. Both comparisons show harm, but the difference between them remains
uncertain. We cannot attribute the extra loss to strategic behavior.

The teacher forecast worsened on 32 deals, improved on five and tied on
six. Omitting one deal at a time gave +0.050374 to +0.060535. At evaluation
mixtures 0.0001 and 0.01 the changes were +0.057670 and +0.056245.
The largest loss was **Piccolo, deal 12** (zero-based), +0.358441.
Only three and seven of the 64 proposals in the respective repeats
matched the observed group. Effective sample sizes fell from 18.61 and
13.21 to 3.06 and 4.02. Both repeats lost ground.

| Across 86 banks per voluntary branch | Teacher | Uniform |
|---|---:|---:|
| Banks without any matching votes | 13 | 25 |
| Mean bid weight on misses | 79.44% | 87.70% |
| True-owner zeros before the evaluation mixture, raw estimate | 460 | 291 |
| Mean effective sample size, bids → smoothed | 29.49 → 18.96 | 29.90 → 19.53 |
| Mean visits per bank, bids → smoothed | 690,512 → 7,128,809 | 690,945 → 7,176,648 |

Raw zeros count card observations across both repeats. The bids-only
and smoothed estimates had none. The raw diagnostic reused the same
searches as the smoothed estimate. The ledger charged each search once.

| Assessment stage | Tree visits |
|---|---:|
| Auctions | 10,077,543,692 |
| Paired physical openings | 56,119,660 |
| Bid evidence in all banks | 127,894,196 |
| Hypothetical leads in all banks | 1,111,464,032 |
| **Total against the 18 billion ceiling** | **11,373,021,580** |

The separate truth export used zero visits. The comparison measures
forecast accuracy and search work. It gives no elapsed time, game
strength or settlement estimate.

## Archived reproduction

The engine and benchmark reviewers checked the records independently.
The coordinator confirmed both branch estimates at all three evaluation
mixtures and the paired interval from the native rows before retirement.

The study-specific Rust driver, cap and instrumentation, Python runners,
reader and their fixtures were removed together. Preserve the sealed
records. Use separate clean checkouts and fresh directories for any
reproduction. The historical reader verifies a specific freeze and
binary. A rebuild requires independent verification and its own pins.

1. Read the [registered design](https://github.com/Peiffap/wiezen/blob/b624207/docs/LEAD_ONE_SWEEP.md).
   Follow the [3fc19fb Rust preflight](https://github.com/Peiffap/wiezen/blob/3fc19fb/docs/LEAD_ONE_SWEEP.md#synthetic-rust-preflight)
   with the locked release test build, feature `rl`, one thread and the
   synthetic capped, uncapped and short-cap controls.
2. Follow [d48897d](https://github.com/Peiffap/wiezen/blob/d48897d/docs/LEAD_COSTS.md)
   for the separate 16-deal dd20 cost pilot. It spent 1,347,631,016 visits.
   Eight voluntary deals completed both repeats and seven had different
   leads. No pilot labels or scores entered the decision. Preserve all
   18,929 pilot keys and the 410,097 [earlier reservations](OPENING_LEAD_EVIDENCE.md).
3. Use [af6271f](https://github.com/Peiffap/wiezen/blob/af6271f/docs/LEAD_COSTS.md)
   for the disjoint dd30 collection. Check the 440 input hashes, 35,123
   historical keys, 883 sampler streams and 170,353 reserved keys.
   Verify all 290 stages, 1,450 file hashes and the completion seal.
4. Use [37494d4](https://github.com/Peiffap/wiezen/blob/37494d4/docs/LEAD_COSTS.md#reader-checkpoint)
   for the separate export and scoring steps. Check the five export files
   and all 144 physical requests against both repeats before scoring.
   Each pair must reconstruct the same complete hands. Keep all used,
   unused and derived keys from dd00 through dd3f out of later panels.

| Record | SHA-256 |
|---|---|
| Rust executable | `6150049e66a8ccb0c83b9336e71e1e451fe1b7a841f08907d46f28b008302709` |
| Pilot freeze | `98579b1e39e84725cdbedefa77cdb6f72a175fc69992d01f38223b7e03bb5a6c` |
| Pilot ledger | `1a20f40ffb334af39ff5f49cfc9fa205c0f37722a55e55aba7f2e494fc1f5398` |
| Pilot completion | `cdbd070e782c3bc8e5ec560465d559f417e63de7d06107e7685929c0c6a996b1` |
| Assessment exclusions | `137c0aaff14894405c6e4014d6525f7141a2d6ec04b45a0d239bac9756362182` |
| Assessment freeze | `cc6523e864a17d0d33bddff7bd5f688b557cd5c5513d7d19f770f150fb702ce7` |
| Assessment ledger | `93ecd66c91c82e560c67c241ccaf4535c5bb112da275d0f496cb9a2acdbec46e` |
| Assessment completion | `f0232644db56769bffe4d78e05e622d9711a33e5e6f969508da3954febbad183` |
| Truth seal | `351dee7e099a486ecb001e8a61fbd44c60c79a16c0af4f5d9d316fd632c25458` |
| Report manifest | `181efcd708e60321dcfcab75c56f4881076adda18d031f3d15e45c44c80aecbb` |
