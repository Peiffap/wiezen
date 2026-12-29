# Four private draws did not give steadier Vraag forecasts

**Keep Rust A unchanged and ordered v2 opt-in.** Balancing the private
draws missed both [registered variance targets](VRAAG_ASSESSMENT.md)
at comparable work. Close this intervention without a seat-value trial.
The test measured how much simulated forecasts change when the same
proposed hands are priced again. It cannot establish how people interpret
Vraag, whether a partnership wins or what either seat earns.

## Decision

Under strong bidding, 86 of 96 independent observer hands supplied
161 qualifying views. Of these, 76 views on 48 hands contained a public
opportunity for the intervention and at least one unequal orientation.
All 85 unchanged views stayed in the comparison. Each set of 128 proposals
was priced four times. For each uncertain card we averaged half the
squared distance between the owner probability vectors across the six
repeat pairs. We then averaged cards, eligible redraws and hands. A lower value means a steadier forecast.

| Pricing method | Variance | Visits relative to ordinary A |
|---|---:|---:|
| Ordinary A | 0.001574612 | 1 |
| Independent orientation I | 0.001584507 | 0.999961 |
| Balanced orientation C | 0.001590377 | 1.000122 |

Both visit ratios were within 5%. Each variance comparison required the
mean and upper 95% endpoint of C minus 90% of the control to fall below
zero. Both intervals lie above zero. The public target accounted for
34.62% of ordinary variance and 35.03% of independent variance under the
original hand weights.

| Paired margin | Mean | 95% interval |
|---|---:|---:|
| C minus 90% of A | +0.00017323 | +0.00011751 to +0.00023776 |
| C minus 90% of I | +0.00016432 | +0.00010872 to +0.00022846 |

Against A directly, the estimated change was +0.00001577, with a 95%
interval of −0.00000438 to +0.00004166. The data rule against the targeted
reduction while leaving the direction of a small change uncertain.
The intervals use 10,000 paired resamples of whole hands within opening
position. Positions contributed 14, 24, 24 and 24 hands.

## Coverage and adverse cases

Positive differences in true-owner log loss indicate worse forecasts.
The main comparison uses a 0.001 mixture with uniform mass over feasible
owners. The archive retains the other mixtures, raw zeros, Brier loss,
strength, support, calibration denominators and signed differences.

| Bidding | Hands with 0 / 1 / 2 views | Exposed / all views | C minus A log loss | 95% interval |
|---|---:|---:|---:|---:|
| Strong A | 10 / 11 / 75 | 76 / 161 | +0.000083 | −0.000251 to +0.000443 |
| Shallow A | 5 / 12 / 79 | 73 / 170 | +0.000281 | −0.000125 to +0.000694 |
| Uniform legal | 18 / 35 / 43 | 4 / 121 | −0.000014 | −0.000043 to 0 |

All three generators shared 107 hand and redraw combinations. Only
four uniform views were exposed. The uniform result offers little
evidence about exposed responses.

- In `2-0-strong-2`, Miserie displaced Vraag and the observer passed.
  This view had the largest strong increases in variance (+0.001668),
  log loss (+0.01535) and Brier loss (+0.00948). Strong log loss rose
  on 39 of 161 views.
- In `63-0-shallow-3`, Piccolo displaced Vraag, followed by a pass.
  The observer passed. Log loss rose 0.01513 and Brier loss 0.00996.
- Different views produced the largest strong count-loss increases.
  Turned length worsened by 0.04719 on `63-0-strong-3` and high-card
  points by 0.07910 on `36-0-strong-4`.

These are descriptive tails. No action was selected to optimize a
forecast score.

## Evidence and reproduction

All 576 trajectories were retained, including 121 redeals and eight
exchanges. The 16,237 teacher steps cost 16,961,742,108 visits. The
1,808 banks contained 231,424 proposals across repeats and 925,696
charged pricing calls. A, I, C and v2 cost 1,600,907,404, 1,600,867,752,
1,600,985,044 and 1,600,040,392 visits respectively. Equal weights
cost no extra search. Total spending reached 23,364,542,700 of
36,000,000,000 visits. These are counts of work. No speed comparison
was made.

The temporary probes, registration, reporting modules and their
dedicated tests were retired together. Keep the original three sibling
directories `study`, `truth` and `report` unchanged. The native manifests
include absolute paths. Use separate clean checkouts of the following
Git revisions for archival instructions.

| Purpose | Revision |
|---|---|
| Cost-only native probe | `f6054acc1d9cc12f4d98b39f191be3b75901452b4c3032afa5d54ea7f216ac9f` |
| [Pilot audit](VRAAG_COUPLING_COST.md#read-only-checks) | `82f3c518070903bc85cc94236c0eb607e3311e6a0854b282f11b08379ec7764b` |
| Forecast and replay native probe | `c75d564920ddf5c29000a7a3f59cebac1c52ea57c0c8c56c8baeb489196df747` |
| [Forecast audit](VRAAG_REGISTRATION.md) | `52e704a53ccbbcc816b7cd2acb717cc1bc01d79687d8e16a2e34c74d9caa4043` |
| [Separate replay and report](VRAAG_READOUT.md) | `b77da6337cd673491531ddba732581a16d9204f1986f5829c04f64bc972e5fb3` |

For read-only verification set `ROOT` to the original absolute study
directory. Use the registration audit with the freeze and completion
digests below. Verify the replay and report seals before comparing the
SHA-256 of every named file with its seal. The report seal binds both
preceding digests. Audit existing files without running collection,
export or scoring. The historical commands for generating fresh outputs
require separate authorization.

| Artifact | SHA-256 |
|---|---|
| Forecast executable | `2a9dfffdf7cc2d2727396bcc9826fee56704ff74c449aa2b8b8ca8a8e27bfbd6` |
| Inventory | `aa28ece8617d25b2943e1bf21093e5ca826baabebea1abbf98439728dae0ae83` |
| Freeze | `fc195d1a89ca7a90586d24d5dc9b606ea5bc2aa0c222965dacfdfa28779b945e` |
| Teacher requests | `ac12ec09b222e28e545adfeafcd2bdc845c9382e23303e6fa542a6a78b1310b3` |
| Ledger | `7a2384f707682bdfdfdb90a0e8087eee8017688ab32c777726c20ec979027b74` |
| Completion | `9e75903434eaaca1f544b840364fe34bdcff916a0c12f10416c17c84918ea489` |
| Replay seal | `d06fb14ec449f30a1ac2595ab7b621bfb34d730e3bf52a0cdbcc87a9e3314c17` |
| Report seal | `d0941e9600f81ff4252c12d3bcabb97f36b0199b039a4f16faf93636a89a7752` |
| Report text | `6a7ad333afe964034e808bd658983bbfd6261c332a0ff883d2c10ac761338bf8` |
