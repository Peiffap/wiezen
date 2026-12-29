# Less weight on long auctions weakened strength forecasts

**Decision · 29 December 2026 · Keep Rust A and the existing opt-in v2.**
Exponent one increased effective sample size. Its primary ownership
gain over v2 was uncertain and both strength forecasts got worse.
Close this comparison without a decision trial. We measured forecasts
and tree visits only. Neither seat points nor speed were tested.

## What changed

For each proposed deal, Rust replayed the auction from each bidder's
own view. The ordered model sums the log probabilities of the observed
actions, skipping the observer's own choices. For m scored events, v2
divides this sum by the square root of max(1, m). The alternative used
max(1, m). This reduces concentration when m exceeds one. Both calls
used the same legal deals, ordered menus, event keys, four-world prices,
nested width two, scale two, 5% uniform mixture and work.

A is the reference forecast on those deals. It discounts implausible
choices during bidding and uses unit weights in play. U uses unit weights
throughout. A and U therefore agree on the primary play comparison.

## First voluntary play after 192-sweep bidding

The registered primary measure was mean owner log loss per uncertain
card, in natural log units. Rust excluded known, played and forced owners.
For reporting we mixed 0.001 uniform mass over feasible seats into the
forecasts. The strength measures score the original hands of the other
three seats using ranked probability loss. Lower values are better.

| Measure | A and U | Ordered v2 | Exponent one | One minus v2 [95% interval] |
|---|---:|---:|---:|---:|
| Owner log loss | 1.100550 | 1.096173 | 1.094821 | −0.001353 [−0.005443, +0.002232] |
| Turned-suit length | 0.812717 | 0.773918 | 0.787858 | +0.013940 [+0.003096, +0.025200] |
| High-card points | 2.185988 | 1.983412 | 2.062873 | +0.079461 [+0.042304, +0.119017] |

Against A the owner loss change was −0.005729 [−0.008707, −0.002894].
Exponent one kept 64.1% of v2's improvement over A for suit length
and 60.8% for high-card points. Its median effective sample fraction
rose from 0.742 to 0.871. The fifth percentile rose from 0.214 to
0.527. More evenly distributed weights did not preserve all the
information about strength.

Of 96 independent observer hands, 67 contributed 104 eligible views.
Both redraws qualified for 37 hands. Average cards within bank, then
the two regular banks per view and the qualifying redraws within hand.
Each hand gets one vote. The intervals use 10,000 paired whole-hand
resamples within opening position. Of the 67 hands, 35 worsened and
32 improved. The four positions contributed 17, 19, 16 and 15 hands.
Weighting positions equally gave −0.001084. At mixtures 0.0001 and
0.01 the changes were −0.001364 and −0.001238, both intervals spanning
zero. No true owner had zero raw support on these views.

## Where the averages differ

These comparisons are descriptive. A uniform bidder chooses from the
legal menu independently of hand strength. Its auctions can lead to
very different contracts and public information. Compare arms within
a row before drawing conclusions across populations.

| Bidding policy | Later bid owner loss A | U | v2 | Exponent one | Hands / views |
|---|---:|---:|---:|---:|---:|
| Rust A, 192 sweeps | 1.103258 | 1.102325 | 1.106447 | 1.103581 | 79 / 154 |
| Rust A, 12 sweeps | 1.103944 | 1.101915 | 1.112967 | 1.105269 | 84 / 163 |
| Uniform legal | 1.108003 | 1.104742 | 1.116762 | 1.110003 | 78 / 120 |

On later bids all three weighted forecasts had higher mean owner loss
than U. Under 192-sweep bidding A still improved high-card loss from
2.047860 to 1.991703. An auction can reveal broad strength while
leaving the owner of any one card uncertain. A gain over v2 here is
insufficient evidence that the forecast used bids more accurately.

The largest increase against v2 was +0.189771 on shallow Piccolo
after a void (hand 41, redraw 0, turn 54). The largest strong first-play
increase was +0.030887 on Piccolo (hand 13, redraw 0, turn 8). Indices
start at zero. Keep adverse views and empty groups in the sealed report.

## Coverage and cost

Each hand had two independent legal redraws of the remaining cards,
shared by all three generators. All used Rust A for play. The 576
trajectories included 123 redeals. Overlapping stages used one view.
Each of the 1,149 views had two independent 128-proposal banks.
For 24 preassigned hands we also changed only the pricing seeds on
the first bank. These three extra repeats on 280 views count toward
cost and noise diagnostics only.

| Component | Visits |
|---|---:|
| Teacher trajectories | 17,714,394,364 |
| A pricing, including the duplicate control | 2,658,169,880 |
| Ordered pricing across both exponents | 6,310,675,224 |
| **Total against 36 billion** | **26,683,239,468** |

The 3,138 paired calls covered 803,328 proposals counting both arms.
All 2,939,648 event rows had matching key rows. Event costs reconciled
to ordered work on each proposal. The separate replay performed no
search. The coordinator checked the raw owner scores and the engine
review independently reproduced the primary and strength intervals
from the sealed bank records.

## Archived reproduction

The temporary relative seats, trace fields, visit cap, Python workflows
and dedicated fixtures retired together. The [shared bank](ORDERED_PROBE.md)
and existing Rust pricing remain available. Preserve the original seals
and inputs. Use independent clean checkouts and fresh external directories.
A different executable or freeze requires its own verification.

1. Read the [registered contrast](https://github.com/Peiffap/wiezen/blob/ab67302/docs/AUCTION_LENGTH.md).
   Follow the [4ad6fec Rust controls](https://github.com/Peiffap/wiezen/blob/4ad6fec/docs/ORDERED_PROBE.md#paired-auction-length-checks)
   with the locked release test binary, feature `rl`, one worker, exact
   and one-short limits and the 28-file control pack.
2. Follow [e1868f6](https://github.com/Peiffap/wiezen/blob/e1868f6/docs/AUCTION_LENGTH.md#reproduction-and-verification)
   for the separate 16-hand dd40 pilot. It spent 2,300,166,408 of four
   billion visits. No pilot labels or scores informed the decision.
3. Use [113d1b0](https://github.com/Peiffap/wiezen/blob/113d1b0/docs/AUCTION_LENGTH.md#assessment-commands-and-gates)
   for the dd50 assessment. Check 740 prior request hashes and the
   325,296 reserved pilot keys. Preserve all 3,903,456 assessment keys,
   including skipped slots. Verify all six stages and 30 hashes.
4. Use [8840d95](https://github.com/Peiffap/wiezen/blob/8840d95/docs/AUCTION_LENGTH.md#separate-replay-and-scoring-gates)
   for the independent replay and scoring steps. Require the approved
   completion digest before replay and the verified label digest before
   scoring. Keep all dd40–dd5f domains and derived keys excluded.

| Record | SHA-256 |
|---|---|
| Rust executable | `d6da40139892fbb864313a8855836923b181dfee48b7db2e084b4d1e7c3d6a69` |
| Control manifest | `d45eb7f1f112c057873060deadccee986d2eb61576311a0df754adf31332da54` |
| Pilot freeze | `1f36fba87a48083a9b1e179bc54fb33fd465b458c2ea1ab8d7115280ce618c2a` |
| Pilot ledger | `3f736a7b174c51c285f1b8fb84b3eae2da1243fe34096279800e11270c01c4ca` |
| Pilot completion | `fb7dc86f0fa5a3652e771a29de8d29c03561a7479e4dc7ed31d9c3453c2dd2d2` |
| Assessment inventory | `8eb44e792a29494c36c6bd204092d8181bf184c2499c84a1c27cfd9c61282ca4` |
| Assessment freeze | `2de214e61ff14689f7b335252f60687170fde2eba899dae15b946235e15b14a8` |
| Assessment ledger | `963dfec52ba19a3410f90979eca34f4eb50d75f6c9e69e3fd6556554039be573` |
| Assessment completion | `4f0f853510b2c36dba3a546525c22ce30770fed65dcd9f4a2f8a75fa0c8d9ac9` |
| Label seal | `c30e7234fa93bd998e021f57edd0932023515f476b9e17ba9d526005f5dc7efe` |
| Report seal | `17c15fd2e72ef053f6945f0376bc3e943b84413b7e7c6692fbe18a65cc6972ae` |
