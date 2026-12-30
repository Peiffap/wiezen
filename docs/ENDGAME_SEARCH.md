# Which endgames can we solve?

An exact deal and an exact decision are different. With all hands visible and
two opposed sides, alpha-beta can find the best settlement. With hidden hands
the actor needs **one choice across the plausible deals**. A solver may plan
to finesse one way on one layout and the other way on another, even though
the player would have seen the same cards at that point. This is called
strategy fusion in [computer bridge](https://arxiv.org/abs/2101.12639).

## Short endings with hidden hands

We tested a Rust solver on three or four remaining tricks. It uses the native
legal moves, rank groups, settlement and score cutoffs. It caches exact
results only at trick boundaries. Multiple independent declarers can have
different incentives, so the two-sided solver rejects those positions.

We tried 512 synthetic deals, then added a 32-sweep private control and
checked a separate 3,584 deals. One position per deal at most. Retain the
1,185 fresh decisions with at least two distinct choices and include ties.
All methods share the first eight legal draws. Lock each move before
reviewing disagreements with 64 independent draws and private Rust
continuations. Positive numbers favor the first method. Intervals use
10,000 paired resamples of the 1,185 deals, including agreements.

| Comparison | Different moves | Mean seat points gained | 95% interval |
|---|---:|---:|---:|
| Double dummy 8 vs private 8 | 239 | −0.020 | −0.045 to +0.004 |
| Double dummy 32 vs private 8 | 276 | +0.006 | −0.019 to +0.031 |
| Private 32 vs private 8 | 261 | +0.045 | +0.027 to +0.065 |
| Double dummy 32 vs private 32 | 302 | −0.039 | −0.061 to −0.018 |

The largest loss at 32 draws was 4.22 points on an Abondance. The largest
gain was 2.63 on a Misérie. These are estimates under the private rollout
policy. The reviewer shares assumptions with private search. The study
does not measure wall-clock efficiency, human strength or full-game scores.
Only 29 of the fresh decisions were Abondance. Keep the private reference.

## Reproduce

From the repository root with the locked development environment, run
`uv run --no-sync cargo test --release --locked --manifest-path rust/Cargo.toml --features rl table::positions::double_dummy::paired_endings -- --exact --ignored --nocapture --test-threads=1`.
In a `dd` record the first five values identify the search key, contract,
remaining cards, declaring side flag and menu size. Then come private 8,
double dummy 8 and 32 action IDs, both point sums relative to private 8
(divide by 64), private visits, both solver node counts, private 32 action
ID, its relative point sum and visits. Node counts use different units.

## When can the reference guarantee a move?

The timed reference already proves some **payouts** using
[exact_cards](../rust/src/decision.rs). A stronger test for a **choice** is
possible. For each legal allocation separately, compare the lowest possible
payout of a card with the highest payout of each alternative, considering
every legal continuation. If the first is at least as large every time, the
card is safe under any weighting or future strategy. The guarantee allows
ties. A failed proof says nothing about which move is best.

We generated 2,048 additional synthetic deals with scripted Vraag and
compulsory contracts. We kept at most one position per deal with at least
two distinct choices. The solver enumerated the complete native feasible
set. We compared uniform weights with the existing experimental pairwise
bid and card likelihoods, excluding the observer's own actions as evidence.

| Tricks remaining | Decisions | Median layouts | Most layouts | Choice changed with weights | Uniform ties among changes |
|---|---:|---:|---:|---:|---:|
| 2 | 464 | 6 | 90 | 3 | 3 |
| 3 | 676 | 63.5 | 1,680 | 6 | 4 |

Only the two-trick cases ran the all-replies proof. In 304 of 464 there
was at least one certified move. Both moves tied in 182 of those cases.
In 122 just one card passed the test, including 104 where the payouts were
not all constant. The remaining 160 require another way to decide. These
are theoretical coverage counts before live time limits.

Of the nine changed recommendations, two reversed a strict preference.
Both occurred in three-trick Vraag alone endings. Scripted histories cannot
validate human likelihoods. Compare likelihoods against blind human
decisions before treating them as calibrated. A strong prior should shift
the odds of a feasible layout without eliminating it.

Run the same command with `all_layouts` instead of `paired_endings`.
The `all` rows contain seed, contract, remaining cards, legal allocation
count, effective count, three proof fields (read only for eight or fewer
remaining cards), uniform and weighted menu indices, uniform score sum
forgone, weighted mean advantage and solver nodes. The proof fields are
whether a card passed, how many passed, and whether every card had a
constant payout. No solver or new likelihood is enabled in the app.
