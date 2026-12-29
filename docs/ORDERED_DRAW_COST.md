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
