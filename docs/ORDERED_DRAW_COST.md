# Where did the change in play come from?

This is a post hoc diagnosis on the [matched assessment](ORDERED_SIGNAL.md).
The two strata were selected after reading their estimates. No independent
confirmation or promotion claim. Keep all 70 strong after-void views and
all 101 shallow first voluntary plays. Include 261-5-shallow-6 and all
agreements, zero-visit controls and sensitive and insensitive decisions.

Reuse the sealed selected actions A96 and v2, both selection seeds and
both independent 32-sweep continuations. For every view and seed add
exactly one native Rust A search at that view's v2 sweep count N. Keep
the original legal menu and physical holding. Never feed hidden labels
to a policy search. Compare the three selections on identical saved
continuations. The point change decomposes exactly into two terms.

- A(N) minus A(96) measures the search budget effect on A, including
  different candidate pruning at the new horizon.
- v2(N) minus A(N) measures changed evidence and downstream allocation
  on equal sweeps, including any interaction between weighting and
  pruning. It does not isolate a pure posterior effect.

For this fixed card path in a7ccdbc, budget::batch derives the proposal
and continuation streams from search seed and attempted sample index.
Stratification is off. A smaller N truncates the outer stream and a
larger N extends it. Continuing action sets and realized private trees
can still differ. The archived selection wire does not expose a digest
of every sampled hand. Audit prefix reuse by the implementation and
check identical A results whenever N is 96. Retain the two original
action evaluation counts by candidate, any eliminations and visits.
Separate identical observation keys from different histories. Average
both repeats, then eligible draws within observer, then observers
equally. Use paired whole-observer resampling for both components and
the sum. Report the same decomposition on the frozen sensitive subset.

**Archived diagnostic.** Run the command below from a clean checkout of
[d8616b0](https://github.com/Peiffap/wiezen/tree/d8616b01109fdfe9bd0dc93663cfc7eea0f4e8d3bf0fd022af0faf32735f179d).
Use the original assessment folder and a fresh destination outside
the checkout. Verify the copied probe matches the frozen digest.

```sh
RAYON_NUM_THREADS=1 nice -n 15 uv run --no-sync python -m experiments.mechanism.draw_cost "$study" "$destination"
```

The reader verifies the original manifests and every sealed case
before running. The destination contains all 342 new searches, the
paired action counts and per-seed point changes in `cases.jsonl`
and an observer-cluster summary in `effects.json`. Both original
estimates must reproduce exactly.

## Observations

Harness `d8616b0` ran all 342 new searches against the frozen
`1ddbda9280ad` probe. All original point estimates reproduced.
Cells give mean personal point change and a central 95% interval
from 10,000 paired whole-observer resamples. The original, separately
defined sensitivity indicator is retained, including all agreements.

| Population | Views | Count on A | Evidence at equal count | Total |
|---|---:|---:|---:|---:|
| Strong after void | 70 | +.060 [−.119, +.327] | −.058 [−.139, +.020] | +.003 [−.180, +.289] |
| Sensitive subset | 29 | −.067 [−.157, +.014] | −.087 [−.271, +.051] | −.155 [−.321, −.028] |
| Shallow first play | 101 | −.039 [−.124, +.051] | −.032 [−.239, +.105] | −.071 [−.274, +.080] |
| Sensitive subset | 44 | −.005 [−.153, +.166] | −.421 [−1.488, +.212] | −.426 [−1.466, +.180] |

Strong after void contains 70 distinct observation fingerprints.
One view kept 96 sweeps with both repeats reproducing the full A
records. The remaining 69 used fewer. A averaged 49.3 sweeps at
the new count. Under shallow bidding there were 100 fingerprints
among 101 first plays. All used fewer sweeps, averaging 68.7.
Pooled visits in millions under A96, A(N) and v2(N) were
317.7, 256.3 and 320.8 after a void and 845.4, 702.0 and 851.4
on shallow first plays. The middle arm is a diagnostic control
which spends less total work.

At equal sweeps the two policies gave every representative the same
evaluation count in all 140 strong after-void searches and 195 of
202 shallow first plays. This does not verify each draw byte for
byte. The count-only effect can include changed stopping decisions.

- On `261-5-shallow-6` after two Piccolo calls, A retained ♦J
  on both repeats at 96 and 90 sweeps. V2 chose ♣4 and ♠10 at
  90, losing 9.69 and 5.94 points relative to ♦J. Each of the
  nine groups received all 90 evaluations in both arms. Fewer
  draws and early elimination cannot account for this case.
- On `269-0-strong-27`, A retained ♠10 at 96 and 23 sweeps.
  V2 changed one repeat to ♠5, costing 3.44 points.
- On `257-3-strong-36`, moving from 96 to 30 sweeps switched one
  A choice from ♣2 to ♣10, gaining 10 points. V2 also chose ♣10.
  Crediting that improvement to the likelihood model would be wrong.

The large effects go both ways. Removing one observer at a time
moves the strong after-void count effect from −.052 to +.102 and
the shallow first-play evidence effect from −.052 to +.058.
Each component interval includes zero. This comparison diagnoses
the inspected sample only. It leaves the reference decision intact.
