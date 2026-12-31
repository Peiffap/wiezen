# Does auction evidence help the opening leader?

> **Archived experiment.** Run the historical Python commands below in a separate
> worktree at [dd74364](https://github.com/Peiffap/wiezen/tree/dd74364300041bbde4e4c45fc378e99e5093fc2b93cb64401e5088032adfb521).
> Keep the original engine and data revisions specified for each run.

Use only synthetic Rust teacher records from the [ordered validation study](ORDERED_AUCTION_VALIDATION.md).
Keep the original sample of first voluntary plays intact. A first choice with
a card already on the table is a different decision from the opening lead.
The [one-sweep study](LEAD_ONE_SWEEP.md) separately tested what the next
seat could infer after observing the physical card. That estimate made
owner forecasts worse.

Run these from the root against the same completed snapshot. The first
command verifies its aggregates and the second prints the lead analysis.

```sh
uv run python -m experiments.ordered_report "$study"
uv run python -m experiments.ordered_leads "$study"
```

The analysis checks each recorded teacher build, input and output digest.
It reconciles zero-card roots with the native actor, turn and contract and
requires two or more distinct evaluation groups. Count forced Troel and
Troela leads, single-group openings, missing early views and redeals outside
the voluntary denominator. A separate row includes first voluntary turns
with 1–15 earlier cards after a forced lead. Split a prior overcalled Vraag
by the public record of a Vraag and a different final contract. This
descriptive slice does not classify every form of overcall.

- Keep natural (48 bid and 12 card sweeps) and deeper (192 and 48)
  teachers separate. Report the full contract mix and both denominators.
- Metric arrays give Rust A, legal proposals with unit weights, ordered,
  and ordered minus A. Higher true-owner log score and lower multiclass
  Brier loss are better. Support is mean ordered ESS divided by bank size.
  Report partner trump count errors for joined askers and volunteers
  separately, with actual support. A missing role has no estimate.
- Use only choices priced under both reviewers, including agreements.
  Report how often the representative changed and the difference in
  acting-seat points Q(ordered choice) − Q(A choice) under **each**
  independent reviewer. A reviewer can favor its own model. Average the
  two repeats inside each deal before resampling deals 10,000 times.
  The intervals cover deal sampling, conditional on the frozen models.
  A zero in a small set without flips says little about rare losses.

This exploratory slice was requested after generation began. Keep it
out of model selection. No bridge rules, saved hands or held-out deals
enter the analysis.

## Queued teacher mismatch check

Freeze fresh synthetic deals, a fixed roster of voluntary decision types,
two efforts and independent repeat streams before looking at outcomes.
For every sampled prefix replay **the same deal, actor, private hand,
public actions and legal groups** at 48/12 and 192/48. Pair seeds across
efforts. Keep agreements, contraction classes, declines, overcalls and
the first divergence. Compare action frequencies, within-effort repeat
disagreement, cross-effort disagreement and paired expected loss under
a third, independent exhaustive review. Measure how well the actor model
predicts each effort's actions on the same prefixes. Give the observer
only the resulting public evidence. Report post-action owner scores only
when a matched next decision exists, with missing paths counted. Avoid
conditioning the primary comparison on agreement. Once trajectories
diverge they answer a different question about state selection. The two
existing independent cohorts cannot isolate this effect. Reserve compute
separately after the main study.
