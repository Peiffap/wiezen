# Does an asker learn enough about the volunteer?

> Run the archived `experiments.mechanism` commands from [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).

In the [matched-world study](ORDERED_FINDINGS.md) the stronger
generator produced no first play by an asker in a standing pair.
Use fresh synthetic development hands only. Fix the opening observer
and prespecify entry by a single independent Rust A opening choice.
Never select on partner strength, a join, a forecast, a winning bid,
continuation results or a difference between the two systems.
Keep every exit and preserve the original matched study.

## Exposure pilot

Before comparing any models, screen the 32 consecutive dc70 base deals
starting at zero, with independent dc71 opening streams at stride 256.
Use Rust A at 192 bid sweeps and effort four. Take the first four
who initially choose Vraag, or all if fewer. Sample four compatible
hidden holdings apiece from dc72. Repeat the same opening with the
same hand and private information. Verify every opening field through
the action group count. Complete each game under Rust A with 12 card
sweeps and fresh dc73 play streams. The pilot repeats the entire
auction stream within opener. The main panel will use fresh reply
streams while fixing only the opening. Count all exits, opportunities,
standing joins, actual asker turns and cost. Never score or train on
these pilot hands.

Use the API 16 study executable at a7ccdbc with SHA-256
`1ddbda9280ad9dc7403c3d6fcd9e8ea73f7099d1eea6072c96ef82eb7585bf2d`.
Set PROBE to that immutable executable and OUT to a fresh destination.
Run one worker in a coordinated slot.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.askers "$PROBE" "$OUT"
```

## Held-apart measurements

Reserve dc74–dc8f. Freeze size based on support and cost only before
starting these deals. Use every eligible opportunity to join, including
passes, higher bids, earlier passes and a later displacement. Record the
opponent's ordered legal menu and earlier public prefix. For each menu
measure the frequency of joining and compare predicted probabilities
and the native margin over the best other bid to independent 192-sweep
decisions. Use fixed 4×2 evidence estimates with independent price
repeats. Include all opportunities in binary log and Brier scores.
For discrimination, compare a positive and negative from different
asker hands in the same ordered menu. Credit ties half. Report
unsupported menus, effective hand counts and stability across seeds.
A positive settlement, making a standing contract and choosing to join
are three different events.

Keep joined tricks conditional on a standing joined game, including
losses. Use the actual first asker card fixed across both estimates.
Separate a forced first turn from the first voluntary decision with
two or more distinct Rust action groups. Predict each partner's tricks
and the team's chance to make. Score errors against actual play by role,
including bias, absolute error, proper scores with native histograms
when available, effective samples and total cost. No human heuristic
enters the model or the criterion.

For first voluntary play use the sealed study's 96-sweep A comparator,
independent visit pilot, bidder-relative v2 pricing, two common
selection streams and two independent 32-sweep fixed-holding reviews.
Match visits including price computation. Report zero and mismatched
work, change rate, downside and worst losses including every agreement.
Separate the standing-join subset from other branches. Keep plays,
offers and redraws together by original asker hand. Give hands equal
weight within each supported estimand. Use 10,000 paired whole-hand
resamples and show counts and leave-one-hand-out sensitivity. Few
independent askers or joins imply limited precision. No clock,
promotion, full-game or human-play inference.

## Support result

On the frozen support screen at db08239, 25 of 32 opened Vraag. In 16
redraws there were 41 offers and five standing joins from three askers.
Each had a voluntary play. There were four redeals, four unjoined
games, two Piccolo games and one Misérie. Screening used 576,265,368
visits and play through settlement used 1,372,255,768 more including
the repeated opening. Only support and cost informed the next design.

## Assessment freeze

Screen 64 consecutive fresh dc74 deals starting at zero. Use the first
32 opening Vraag hands in order, or all if fewer. Run six compatible
redraws apiece, in batches of eight opening hands. No replacement,
extension, or early stop on results. Stop on invalid input or mismatched
replays. If interrupted, report incomplete coverage and resume only from
verified stages. The pilot implies about 19 billion teacher visits plus
decision and diagnostic work, roughly 14–20 minutes of serial compute
for scheduling under the observed load.

Keep the dc75 opening stream fixed. Assign fresh worlds dc76, later
auction dc77 and play dc78 by hand and redraw. Reserve at least
256 steps per trajectory. At every legal join opportunity use three
separate price replicates dc79–dc7b with dc7c request seeds. Compare
individual and averaged probabilities and native margins. Stratify by
exact previous auction and ordered menu. Pair only opportunities from
different asker clusters in the same stratum for rank discrimination.
Keep menus with no counterexamples in log and Brier estimates. Compare
the proxy with a smoothed leave-one-asker-out stratum frequency
(one half count per class), flagging prior-only cells.

Use dc80 plus the [original stage codes](ORDERED_SIGNAL.md) for
independent A and v2 cost, choices and fixed evaluation on **all**
available first voluntary asker plays. The action selected during
generation is separate from both. Use dc8b and dc8c for two 96-sweep
full-menu forecasts per arm of the recorded card on the first asker
turn of each standing partnership and again at the first voluntary
turn if different. Retain the raw seeds and visits. For each turn
average forecasts over both seeds before scoring. Report initial
forced cases separately. Keep standing and other contracts separate.
Keep model estimates and the actual hands separate until sealing
all selections and forecasts. Do not mix these results with the
original third-bidder panel or the pricing-stream experiment.

Use the matched asker probe from [the Rust protocol](ORDERED_PROBE.md)
with RELEASE and SHA set to the exact source revision and executable
digest. Set ROOT to a fresh directory. The generator verifies the
entire opening replay and runs on complete serial batches. Use
`--limit 1` for the first batch and omit that flag to continue.
A pause file in ROOT prevents launching the next stage.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.asker_panel "$ROOT" "$PROBE" "$RELEASE" "$SHA"
```

## Analysis

The frozen probe is b94b789bd4f1d817d4789f3cf3a6696bc6aee4baf79b8782d902a56bcd4abae0
with executable SHA-256
`889fb5088fd8ea199be360d89bc4f951a5d6d5c0dc35ef69bdd7d983d7f0f14b`.
All Rust searches use this executable. Use a matched API 16 project
environment to score completed synthetic trick totals. Keep the output
outside Git. Check all forecast seals before the separate settlement run.

```sh
nice -n 15 uv run --no-sync python -m experiments.mechanism.asker_checks "$ROOT"
nice -n 15 uv run --no-sync python -m experiments.mechanism.asker_report "$ROOT" "$ROOT-report"
```

Each matched-menu rank comparison contributes to its ordered pair of
asker hands. Average within pair first, then weight supported ordered
pairs equally. Resample whole hands, keeping copies of the same hand
out of cross-hand comparisons. Report the number of draws that still
have support. A larger join probability or margin assigned to the
actual join earns one, an inversion zero, a tie half. The empirical
frequency baseline is computed once for each omitted hand. Intervals
on its paired losses condition on those predictions. Summaries by
turn follow the same procedure. Counts and point diagnostics include
all outcomes in their designated group. A forced first turn can also
contribute a different, later decision to the voluntary sample.

## Observations on the fixed development sample

**Keep Rust A.** The current evidence identified likely volunteers,
yet it priced a join too often. Improved partner forecasts did not
translate reliably into improved card choices. Generation used
363cc9b. The independent reviews used 4332790, with the same pinned
probe throughout. The separate API 16 scoring extension at 1fecb90
had SHA-256 `2b0e827f2d4506a7c148555802673bbd57cec740eb70ba16f12fb3bbdaaafc85`.

Of 64 openers, 33 asked. All 32 retained opening hands completed six
redraws. Across 519 opportunities there were 23 join choices and 22
standing partnerships on 16 hands. Other exits were 118 redeals,
seven solo Vraag games, 29 Piccolo, ten Misérie and six Abondance 9.
Two of the 22 partnerships lost. Equal-hand estimates can differ
from pooled fractions because support varies across hands.

- The three-repeat probability ranked a join above a nonjoin in .929
  [.865, .980] of matched cross-hand comparisons, counting ties half.
  The native margin scored .941 [.882, .986]. Forecast join rate was
  .123 [.112, .134] against .044 [.027, .063] observed. A single
  four-world estimate had mean Brier loss .053. Averaging three gave
  .039 versus .042 for omitted-hand frequencies. Paired difference
  −.003 [−.014, +.007]. The single-estimate probability standard
  deviation within view averaged .101.
- At the same recorded first card, all 22 joined observations were
  voluntary. Actual asker and volunteer tricks averaged 2.24 and
  6.90. Volunteer forecast rose from 3.83 to 4.46. Mean absolute
  error fell by .631 [.546, .708] tricks, while effective samples
  fell from 96 to 55.6. Estimated success rose from .261 to .389
  against .958 realized on an equal-hand basis. Brier loss fell from
  .529 to .369. These are selected synthetic partnerships.
- On 22 joined decisions the paired change in estimated personal
  points was −.054 [−.243, +.123]. On the other 52 first plays
  from 24 hands it was −.344 [−.598, −.098]. Leave-one-hand-out
  means for those 52 ranged from −.394 to −.278. All 74 comparisons
  were within 5% of the same total visits. The most adverse single
  change was −3.281 on `3-0-6`. The best was +2.031 on `33-1-5`.
  These estimates concern one card and bounded continuations, with
  no transfer guarantee to humans, other seats or full games.

Treat the discrepancy as a reason to compare price noise with actual
repeat choices on fresh responder hands. Do not fit these examples.
