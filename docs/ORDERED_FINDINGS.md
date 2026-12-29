# What did the earlier bids buy?

> Run the archived `experiments.mechanism` commands from [c8109b6](https://github.com/Peiffap/wiezen/tree/c8109b655a5da4181d1bd7c56c48cbac41c7e41f6cc8a9c8d92650ce2edbf5d2/experiments).

**Keep Rust A as reference.** Bidder-relative ordered evidence improved
forecasts of suit length and high-card strength during play. It also
left fewer samples for choosing a card. Two decision groups failed
the [prespecified downside check](ORDERED_MECHANISM.md). The study
cannot rule out meaningful harm in either group.

## Seat points after charging for inference

These are changes from Rust A to `ordered_outer_v2` per evaluated
decision. Positive favors v2. Intervals use 10,000 paired bootstrap
resamples of the **16 observer hands**, keeping hidden redraws,
repetitions and policies together. Average views within hand first.
The lower bound is the one-sided fifth percentile. The research
margin was −0.10 seat points. It applies to individual decisions
and gives no bound on a full game.

| Private bidding | Stage | Views | Points [95% interval] | Lower bound | Visits v2/A | v2 sweeps | Pricing share |
|---|---|---:|---:|---:|---:|---:|---:|
| 192 sweeps | Later bid | 128 | +.020 [.000, +.059] | .000 | 1.002 | 95.8 | 9.1% |
| 192 | First voluntary play | 72 | +.051 [−.024, +.140] | −.014 | .999 | 70.4 | 14.5% |
| 192 | After a void | 70 | +.003 [−.180, +.289] | **−.163** | 1.010 | 49.3 | 20.1% |
| 12 sweeps | Later bid | 128 | −.016 [−.047, .000] | −.044 | 1.003 | 95.8 | 9.3% |
| 12 | First voluntary play | 101 | −.071 [−.274, +.080] | **−.238** | 1.007 | 68.7 | 17.0% |
| 12 | After a void | 91 | +.157 [−.050, +.451] | −.029 | 1.004 | 48.0 | 25.2% |

Work and historical pricing shares pool actual tree visits. Rust A
used 96 sweeps. An independent pilot set each v2 horizon. Restricting
to within 5% of the same visits leaves lower bounds of −.200 on 60
deeper-bid after-void views and −.209 on 92 shallow first plays.
The two stage labels can overlap. No clocks or Elo were measured.

A separate sensitivity check used two *other* legal holdings and two
16-sweep streams per holding. It selected views where the preferred
action changed with the holding and transferring that choice cost
points on the other stream. This identifies possible value in learning
the cards. A bid need not distinguish those holdings. On the 29 such
deeper-bid after-void views, v2 lost .155 [−.321, −.028] points.
Across all 70 views the mean ranges from −.120 to +.030 when omitting
one observer at a time. Treat subgroup intervals as exploratory.

## Did the observations reveal useful information?

Both private generators use Rust A with different effort. They can
share biases. On the deeper generator's first voluntary plays,
ranked probability loss fell by .041 [−.071, −.011] for original
turned-suit count and .214 [−.321, −.115] for original high-card
points. These changes score the three other seats. The turned suit
need not be the final trump suit. Effective sample size fell from 128
to 64. Owner log score changed by +.003 [−.004, +.010]. The change
was .0083 [.0003, .0200] better than with shallow bids on 68 commonly
eligible redraws. Eligible histories can still differ.

On later bids the owner log change was −.006 [−.011, −.003] with
deeper bidding, −.010 [−.017, −.005] with shallow bidding and −.015
[−.024, −.007] with uniformly legal bidding. No scored true owner
had zero raw support. Matching the exact auction among other
compatible redraws worsened relative-action prediction on 70
deeper-bid views by .558 [.182, 1.005] squared points. Matching
also leaves fewer donors. The aligned versus shuffled high-card
advantage for v2 was +.043 [−.019, +.124] on 78 deeper views and
+.171 [+.045, +.329] on 73 shallow views. Depth alone did not
establish more informative behavior.

- Uniformly legal bidding produced 116 Solo slim, 11 Solo and one
  open Misérie. Its contract distribution had no overlap with the
  deeper generator. It changed no choices between policies. On
  first plays 24 views lacked a valid cost ratio and v2 spent 1.818
  times the aggregate visits. This control cannot demonstrate parity
  against ordinary opponents.
- Deeper and shallow bidders produced 56 and 27 redeals, 25 and 20
  standing partnerships, and 16 forced opening leads apiece. The
  observer had zero and three voluntary opening leads respectively,
  versus 40 with public bidding. First voluntary play usually occurs
  after the lead. Only five unjoined decisions qualified, all shallow.
- The first-play sample had 12 deeper volunteer views from two hands
  and no deeper asker. The shallow sample had six volunteer views
  from four hands and one asker. This panel cannot assess the
  earlier diagnostic about an asker's view of their partner.

## Which changes deserve inspection?

Only six of 256 repeated later choices changed under deeper bidding.
All six belong to observer 270. After Vraag and Pass, switching from
Pass to joining cost 2.39 points on redraw 1 and gained 3.55 on
redraw 6. The same information can warrant the same choice across
different realized outcomes.

In a **post hoc** rerun, A retained ♦J at 96 and 90 sweeps on
`261-5-shallow-6` after two Piccolo calls. At 90 sweeps v2 chose
♣4 and ♠10, losing 9.69 and 5.94 points. Every group received
90 evaluations. Early cuts and fewer draws cannot explain this
loss. Conversely, on `257-3-strong-36` one v2 choice gained 10
points and A made the same change simply by going from 96 to 30
sweeps. Keep both examples and the separate
[scripted controls](ORDERED_CONTROLS.md) out of fresh validation.

## Reproduction and limits

Use the [launch sequence](ORDERED_SIGNAL.md) and
[native protocol](EVIDENCE_MECHANISM.md). The API 16 study used
Rust source `a7ccdbc`, test executable SHA-256
`1ddbda9280ad9dc7403c3d6fcd9e8ea73f7099d1eea6072c96ef82eb7585bf2d`,
batch harness `35c7ecd` and the dashboard merged at `6829881`.
The observer always bid third. Eight hidden redraws per hand crossed
with three generators yielded 384 trajectories and 823 eligible
views, including 248 repeats of observation keys. All 30 checks of
selection invariance to hidden redraws passed. Choices were sealed
before two independent 32-sweep full-menu evaluations on the actual
synthetic holding. Subsequent actors redraw from their own available
information. These are bounded continuations, unsuitable for grading
a human decision with hindsight.

To check support and cost shares without writing to the archive, run

```sh
uv run --no-sync python -m experiments.mechanism.exposure "$study"
```

Revisit the switch on fresh observer hands across bidding seats,
with enough independent asker and volunteer decisions. Compare price
variation to signal, keep the full loss tail, and repeat the independent
settlement check before drawing conclusions about playing strength.
