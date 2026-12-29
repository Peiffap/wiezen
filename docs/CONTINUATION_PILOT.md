# Do later overcalls explain who joins Vraag?

**Keep Rust A and the existing opt-in historical bidder.** Rust A already
continues the real and simulated auction. When estimating the likelihood
of an earlier bid, the cheaper historical model prices Meegaan as a
standing partnership. Allowing later bids raised the simulated value
of joining and pushed the forecast further above the observed join rate.
We found no reliable reduction in forecast loss.

## Matched comparison

On each of 144 fresh synthetic deals, a Rust A teacher made decisions
at 192 sweeps with initial private effort four. Of 89 opening Vraag hands
we kept the first 64 and all 165 offers, including passes and overcalls.
The exact decision replay verified the original label and work. Three
independent teacher repeats per view provided a separate check.

Each of three forecast streams priced every legal action on 16 sampled
deals from the volunteer's pre-action information. After the ordinary
search finished on a deal, the test also resolved Meegaan immediately.
The two branches shared the actor, other action values, hidden deal,
play seed and public information. Every private responder saw only its
own hand and public observations. Weights came from Rust A's existing
auction evidence. The unit-weight control used the same outcomes.

| Equal weight per opening hand | Original choices | Fresh choices |
|---|---:|---:|
| Observed joins | 12 / 165 | 38 / 495 |
| Observed join rate | 8.85% | 8.77% |
| Predicted with immediate partnership | 10.94% | 10.94% |
| Predicted with later bids allowed | 11.87% | 11.87% |
| Change in join Brier loss | +0.00007 [−0.00478, +0.00401] | +0.00087 [−0.00172, +0.00341] |
| Change in binary log loss | +0.0052 [−0.0069, +0.0159] | +0.0063 [−0.0013, +0.0146] |
| Change in full-menu log loss | +0.0057 [−0.0065, +0.0166] | +0.0069 [−0.0007, +0.0153] |

Changes are continuing minus immediate. Lower loss is better. The primary
comparison used the original choices. Average each stream's losses within
offer, then offers within opener. For fresh choices use all nine pairings
within offer. Pointwise 95% intervals resample 64 whole opening hands
10,000 times. Removing one opener at a time gave Brier changes from
−0.000641 to +0.001575 originally and +0.000178 to +0.001572 on repeats.
With unit weights the corresponding mean changes were −0.0005 and −0.0003,
both with intervals spanning zero. Few positive labels limit precision.

The full A search improved full-menu log loss against the historical
proxy by 0.2645 [0.0588, 0.5029] originally. On fresh choices the
improvement was 0.1190 [−0.0062, 0.2531]. That contrast also changes
sampling and private play. Only the matched intervention isolates the
impact of later bids.

## Why the values moved

The predicted join probability was identical in 281 of 495 paired
forecast calls. Of 7,920 simulated offers, later bids displaced 394 partnerships.
The prospective joiner gained on 300 draws, lost on 91 and broke even
on three. The weighted displacement rate was 5.93% [4.96%, 6.98%].
Including unchanged draws at zero, the mean change in simulated return
for Meegaan was +0.312 seat points [0.224, 0.409]. These values describe
one hypothetical bid. They do not measure a gain in playing strength.

Three examples selected after scoring illustrate the range of outcomes.
Deal and turn indices start at zero.

- On deal 82, turn 2 the actor joined originally and in two repeats.
  Continuing lowered join Brier loss by 0.1601 originally and 0.0862
  on repeats.
- On deal 9, turn 1 the actor passed in all four searches. Continuing
  raised join loss by 0.0743 in both comparisons.
- On deal 14, turn 1 the actor passed originally and joined once on
  repeat. The original loss rose by 0.1134, the largest increase.

## Work and limits

The assessment used 25,614,528,824 of 36 billion visits. All 11 stages
reconciled. The A, unit and intervention searches used 955,989,840,
883,073,592 and 963,272,936 visits respectively. The last figure already
includes 7,283,096 visits for additional partnership play. The ordinary
A search used about 137 times the 6,997,024 visits of the 16×2 proxy.
This ratio includes other search differences. The study measured neither
wall time nor downstream settlement at a shared decision clock.

## Archived reproduction

Use independent clean checkouts and fresh synthetic outputs outside Git.
The test-only intervention, its cap, runners, reader and temporary
fixtures were retired together. The original executable SHA-256 was
`817e77bea01fb124e176609f39ed25f91714c0e6f1415b8f59d1f13d0c620648`.
Use new manifests for a different build. Keep all earlier inputs, sealed
outputs and pins separate.

1. At [ca7c848](https://github.com/Peiffap/wiezen/blob/ca7c848/docs/VOLUNTEER_POOLS.md#test-only-paired-driver),
   build the release Rust test probe and run the four synthetic controls.
   The [original design](https://github.com/Peiffap/wiezen/blob/2592eef/docs/VOLUNTEER_POOLS.md#continuing-auction-design)
   specifies stream offsets, hand selection and the primary contrast.
2. Follow the [cost pilot](https://github.com/Peiffap/wiezen/blob/2180a73/docs/CONTINUATION_PILOT.md)
   at 2180a73 on dcc0–dccf. The seven stages used 3,083,923,964
   visits on 16 deals, eight retained hands and 22 offers. No losses
   entered the size decision.
3. At [8b1d9d1](https://github.com/Peiffap/wiezen/blob/8b1d9d1/docs/CONTINUATION_PILOT.md#independent-assessment-after-the-cost-pilot),
   freeze, generate and audit dcd0–dcdf. All 337 earlier inputs plus
   seven pilot inputs and the 3,048 positions-001 seeds gave 27,828
   distinct keys, with no direct or companion-domain collisions.
4. Use the clean [84088af reader](https://github.com/Peiffap/wiezen/blob/84088af/docs/CONTINUATION_PILOT.md#score-only-the-completed-independent-assessment)
   with the generation checkout and verified seal. The reader rechecks
   the original stage files and digests before scoring.

| Artifact | Recorded SHA-256 |
|---|---|
| Pilot freeze | `0413826efd6f749f1520271ac4ab827129edae6866b3924ba5ee75df0d1d9e5a` |
| Pilot ledger | `7621d76cb6e5507a53571819a2eef15a1b3fc3e062f016fe65bc830008fe1d9e` |
| Assessment freeze | `bfc147f03d81a2f330f72c7deeaf5e91348c7dc821db38ced57e8d5740cc94bc` |
| Assessment ledger | `a8ac156ec23cccf365ac4851355a3148afdcdc734280b8a735f8290a6d0df709` |
| Completion seal | `82a45c42ed4d73e3b463e87453e68768c27e075bde57b9665028daa5585747b0` |
| Scored report | `cc481a9e007f27ae101bc54a9e21dae79ba34770ebe3de892d6073a6ef388674` |

## Follow-up on private replies

The matched intervention left the responders' beliefs unchanged.
In a [separate assessment](PRIVATE_RESPONDER.md), weighting the immediate
responder's private draws by earlier bids increased join disagreement
and worsened both estimates of the asker's strength. Keep ordinary replies.
