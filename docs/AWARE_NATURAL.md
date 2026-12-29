# Frozen generations on fresh synthetic auctions

This development check follows the [scripted diagnostic](AWARE_REPORT.md).
Pin these decisions before opening any output. Protect the reference,
frozen results and unrelated app work. Recover only at completed stage
boundaries. Use a fresh directory after any engine change.

## Cohorts and streams

Use the first eight consecutive deals in each disjoint range, retaining
every legal auction including forced turns and redeals. No filtering by
hand, contract, search value or disagreement. All seats receive eight
full-menu sweeps per eligible bid with private effort two. The Rust
teacher runs through any exchange and the first lead with common Rust A
play. This isolates changes in the auction from the card policy.
Compare contraction groups when counting voluntary leads.

- Generate fit histories under G0 on da10 and G1 on da11. Freeze one
  independent native choice for every voluntary auction or alone step
  on the corresponding teacher histories. Freeze the entire table before
  generating the next set. Use da12 and da13 for teacher and separate
  label streams, da14 and da15 for proxy streams. The donor pool contains
  correlated actions from the same deal. Report how many deals contributed.
- Evaluate on da16. Use pure A, V2, G0, G1 and G2 tables. Pair G1 with G0
  and G2 with G1 in seats 0 and 1, then swap pairs. Two fresh repeats on
  each deal and the same search streams across these nine layouts. Use
  da17 for teacher and separate matched-label streams, da18 for independent
  forecasts, da19 for independent reviews. Reserve 256 consecutive seeds
  per trajectory, two disjoint repeat blocks, and an offset of 2^40 for
  separate frozen labels. All seed domains occupy the high 16 bits.
- Use the first voluntary later bid on each pure table trajectory as
  a matched position. Deduplicate identical deal and prefix. Retain all
  unjoined choices too. Reprice the same actor hand and public prefix
  under all five policies, two independent selection and forecast streams
  per view. Reuse no observed label as its own predictor. Price these
  choices on two new common 128-sweep, effort-four A and V2 reviewers.
  Include agreements. No access to other hands in any policy or reviewer.
- Report deal-level uncertainty by resampling whole synthetic deals 10,000
  times. Keep outcomes, join opportunities, voluntary acceptance, forced
  leads and redeals separate. Distinguish forecast changes, choice changes,
  review regret and returns to a prior choice from their repeat noise.
  Separate responses to scripted histories from natural prevalence.
  A fit improving only its own labels fails to show transfer. Eight deals
  provide evidence about feasibility and failure modes only.

No follow-up scale or setting changes based on measured winners. Use
availability, work and effective coverage to decide if a fresh block is
feasible. New calibration, selection and confirmation require disjoint
samples and serious clocks in separately booked windows.

## Reproduction

Use the [native mixed teacher](AWARE_AUCTION.md) and its release
test executable with feature rl. Set PROBE to that file, SHA to
its verified SHA-256 and REVISION to its Git source. Set ROOT to
a fresh output location. Use one worker at a time in a coordinated
slot. Each stage checks all previously sealed files. A pause file
under ROOT prevents the next native command. Keep any incomplete
stage separate and use fresh output for a retry.

```sh
export RAYON_NUM_THREADS=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
uv run --no-sync python -m experiments.aware_study.run "$ROOT" init \
  --probe "$PROBE" --sha "$SHA" --revision "$REVISION"
for stage in fit0 fit1 tables choices review
do
  nice -n 15 uv run --no-sync python -m experiments.aware_study.run "$ROOT" "$stage" || break
done
```

The cooperative visit ceilings per invocation are 1.5 billion for a
teacher table, fit or selection file, and 6 billion for each deep review
file. Check actual fit costs and available resources before continuing.
Any missing completion, failed native command or budget exhaustion
blocks dependent stages. Unfinished runs supply no policy estimate.

After all five stages complete, run the summary once on the same
verified output.

```sh
uv run --no-sync python -m experiments.aware_study.summary "$ROOT"
```

The cross-policy table evaluates each probability vector against
an independently sampled choice for the acting player. Compare mean
log score and Brier loss with the original v2 forecast, for world
counts four and one separately. Count frequency of fallback and
changes in the vector across repeats. Standalone diagnostics are
charged separately from evaluation inside the search. For decision
quality compare each policy's choice against v2 on the same two
independent reviewer streams, with agreement worth zero. Use the
paired gain fields. The difference from the reviewer's own maximum
is descriptive only and can be optimistic because of selection.
