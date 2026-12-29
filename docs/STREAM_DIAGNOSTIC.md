# Historical check of shared bid pricing

Retain the shared pricing stream for each observed bid. Rust still
draws different proposed deals and fresh confirmation deals. The
historical bidder uses the same event seed across those proposals.
Independent repetitions can vary the likelihood seed.

On 29 December 2026 the alternative of drawing a different pricing
stream per proposal reduced repeat disagreement from 12.0% to 7.3%.
It changed 22 of 192 paired choices at comparable visits. Mean seat
value fell by 0.048 points per decision (95% interval −0.087 to −0.008).
The comparison reused 32 views from only four observer hands. One first
play accounted for much of the loss. A separate, previously inspected
Misérie change cost 12.15 points and was excluded from that mean.

This exploratory result gave no reason to switch. It cannot establish
non-regression or game strength. The original [matched-hand assessment](ORDERED_FINDINGS.md)
and [asker diagnostic](ORDERED_PROBE.md#matched-askers-and-volunteers)
remain separate.

## Frozen reproduction

Use detached worktrees for the two pinned revisions. The retired Rust
selector, launcher, report and audit tests live in those revisions.

- [Native controls and build instructions at 22a2bf0](https://github.com/Peiffap/wiezen/blob/22a2bf0ee6a43a14b68db8d8f46e0f12615d357092bc3f1969516a611de657af/docs/ORDERED_STREAMS.md)
  cover both exact test names. The verified common executable has SHA-256
  `bbcda2c6bf395b665cf023521f0ecd0b2897712f9d222d2b1cd5870a896ff713`.
- [Protocol, selection list, launch and audit at a8d1eb6](https://github.com/Peiffap/wiezen/blob/a8d1eb65e07873385ba06915d00bfa18af80e2950f4f7471c80720192cd63d6e/docs/STREAM_DIAGNOSTIC.md)
  include the exact filters, stage results, coverage and uncertainty.
  Use that revision for the analysis and its tests. The launcher reads
  the frozen list from its own checkout. Preserve the sealed development
  inputs and use fresh output directories.
