# Does the invitation change hold up with longer searches?

This separate research branch checks the deployed selective_vraag_v2
against the previous invitation rule frozen at fe13311. The earlier
comparison gave the bidder 250 ms. Here the primary check is 10 seconds,
with 1 and 30 seconds for sensitivity. This is a small check for large
reversals or failure to use the clock. It cannot resolve a small gain
as precisely as the [16,384-deal comparison](https://github.com/Peiffap/wiezen/blob/8537e1c/docs/ASK_TRANSFER.md).

Use 96 new deals from 0xec27000000000000. Assign one focal seat per deal,
rotating through the four opening positions. Keep all 96, including zero
for no opportunity. Rotate clock order. For each reached opportunity run
one full timed reference search. The policies differ only in their final
choice probability on this identical menu. A second computation of the
private hand feature for the old formula is outside the choice timer.
Keep misses and overshoots visible. Any incomplete comparison stops the
panel. Use one worker and 90 minutes maximum. Require AC power, app health,
no thermal or scheduler warnings and CPU speed limit at least 90%. Treat
results as descriptive if more than 5% of external load samples exceed
25% for one process or 60% total.

Replay Vraag and the strongest non-Vraag alternative to settlement on the
same board using the new reference at every other decision, 32 sweeps
for bids and eight for cards. Earlier bids use that same fixed work. The
timed change is isolated to the focal choice. Average the change in
invitation probability times the difference in seat settlements. Report
points per assigned deal with 20,000 paired, opening-position-stratified
resamples and show next-seat effects, standing partnerships, successes,
failures, clock usage and influential deals. This tests bids under real
continuations against bots. The paired hidden-hand metric is for card
decisions. Do not infer human compatibility from this panel.

Run on the research branch with a fresh output directory and no other
timed jobs. Keep the historical control out of the application.

```sh
out=$(mktemp -d)
RAYON_NUM_THREADS=1 uv run --no-sync cargo test --release --locked \
  --manifest-path rust/Cargo.toml --features rl \
  table::tournament::crossplay::long_clock::longer_clocks -- \
  --ignored --exact --nocapture --test-threads=1 > "$out/rows.txt"
uv run --no-sync python -m experiments.invitation_clock "$out/rows.txt"
```
