# Who takes the tricks after a joined Vraag?

**Historical bots averaged 2.52 tricks for the asker and 6.25 for the
volunteer.** The human description of roughly five and three goes in the
opposite direction. These selected bot partnerships cannot tell us how
people play. The rules require [eight combined](RULES.md), with no
individual quota. The comparison is descriptive only. Never use five
and three as a target, training label, prior, threshold, success test or
promotion criterion. Keep settlement and play unchanged.

See the [human validation design](HUMAN_VRAAG_VALIDATION.md) for
independent choices, actual invitations and paired seat settlements.

## Measure the same outcome at different moments

For the [ordered validation study](ORDERED_AUCTION_VALIDATION.md) use
natural, independently generated auctions and complete games, including
losses. At each moment report predicted final tricks for both seats and
each prediction minus the corresponding realized count. Label the
observer separately from the seat being predicted. Freeze forecasts before
joining outcomes. Never give either player the other's hand, future cards
or the actual identity of a yet unknown partner.

| Moment | Condition and information |
|---|---|
| Before Vraag | Price this invitation from the asker's hand. Condition on this Vraag standing **and** being joined. Average over all possible volunteers with their simulated mass. |
| Before Meegaan | Price this acceptance from the volunteer's hand and public prefix. Condition on this particular partnership surviving to play. |
| Immediately after Meegaan | The pair is now public. Some seats may still raise. From each available private view condition on this pair standing through the remaining auction. |
| Before play | After the auction closes, use the public contract and no played cards. Report the leader's private view for the recorded lead separately from any other available views. |
| First turn of each partner | Price that player's recorded card with the cards already played at that turn. Stratify by offset in trick one. An opening lead belongs to both descriptions. Never count it twice in a pooled estimate. |

A nonacting seat's forecast is unavailable unless its own private view
was explicitly evaluated. Preserve that missingness. Keep predictions
from later defenders separate. Neither an unjoined acceptance nor a
different contract after an overcall belongs to this conditional branch.
Count unjoined plays, declines, displaced requests, displaced partnerships,
other redeals and scripted fixtures separately.

For one probe case, representative and stage, use only the standing joined
rows for the relevant bid (53 or 54). With weight sum W, squared-weight
sum W2 and weighted trick totals T by absolute seat, accumulate T for
the asker and volunteer **by role within each row** before dividing by
total W. Sum W2 across disjoint rows. Check ΣT = 13W. Report raw counts,
mass relative to all draws of that action, ESS = W²/W2 and between-stream
variation. Zero support is unavailable. Keep screening and confirmation
separate. Count each card representative once. The helper
`bid_forecast` in [vraag_tricks.py](../experiments/vraag_tricks.py)
handles one case from the offline joined probe. Conditional success and
positive settlement must still use their own denominators.

Compare forecasts to the matching synthetic settlement only if the
partnership actually stands. Report missing forecasts, paired bias and
absolute error separately by role, observer, stage, policy and workload.
Average repeated streams within observation and eligible rotations within
deal. Resample whole deals with roles and stages together. Report intervals
and support alongside means. Keep the chance of entering this branch
alongside its conditional predictions to expose selection effects.

## Archived diagnostic, 28 December 2026

The four completed non-neural reopening matchups contain 408 distinct
synthetic deals, four rotations each. Both sides used 15 seconds per bid
and 1 second per card. In 1,632 games there were 1,259 requests. Of those,
731 declined after no join, 85 played alone, 268 were displaced before a
join and nine after one. The remaining 166 naturally joined games on
53 deals include **41 losses**. These historical mixed policies predate
the generalized reference. Keep all of these deals outside fitting,
selection, independent tests and promotion.

| Matchup | Contributing deals | Joined games | Losses | Asker tricks [95%] | Volunteer tricks [95%] |
|---|---:|---:|---:|---:|---:|
| Incumbent v2 vs Rust A | 12 | 42 | 10 | 2.49 [1.94, 3.05] | 6.18 [5.74, 6.59] |
| Strict rank grouping vs Rust A | 13 | 40 | 11 | 2.19 [1.60, 2.94] | 6.20 [5.85, 6.60] |
| Inference vs uniform | 12 | 35 | 5 | 3.07 [2.01, 4.17] | 6.49 [5.82, 7.15] |
| Inference vs Rust A | 16 | 49 | 15 | 2.41 [1.76, 3.13] | 6.17 [5.60, 6.75] |
| Historical mix | 53 | 166 | 41 | 2.52 [2.14, 2.93] | 6.25 [5.98, 6.52] |

Each contributing deal gets equal weight after averaging its joined
rotations. That gives a 77.0% make rate [68.6%, 85.1%]. Counting games
directly gives 125/166. The intervals use 10,000 resamples of contributing
deals with NumPy default_rng seed 20261228 and percentile limits.
Pooling describes only this historical mix.

### What each seat could predict at its first card

A separate fixed-work replay on `ab63a23` priced each **recorded first
card** through its lowest representative from the acting seat's private
view. Each of the 332 decisions had 256 equally weighted draws (ESS 256)
at private effort four. All 84,992 continuations played 13 tricks.
This compares a later policy's estimates with historical play. There is
one simulation stream per decision, so intervals capture between-deal
variation without separately estimating repeat noise.

| Observer | Predicted asker | Predicted volunteer | Asker error [95%] | Volunteer error [95%] | Predicted make |
|---|---:|---:|---:|---:|---:|
| Asker | 2.50 | 3.70 | −0.02 [−0.28, +0.23] | −2.55 [−2.82, −2.30] | 27.3% |
| Volunteer | 2.41 | 6.04 | −0.11 [−0.49, +0.24] | −0.21 [−0.44, +0.01] | 73.5% |

**Before the opening lead**, askers led in 159 games on 51 deals.
They predicted 2.43 tricks for themselves and 3.71 for their partners.
Actual means on those same games were 2.47 and 6.23. The paired volunteer
error was −2.52 [−2.77, −2.27]. Just one volunteer led, predicting
2.34 and 5.74 against two and eight realized. That single case gives no
population estimate. Defenders led the other six games. The logs contain
no individual trick predictions from before the bids or immediately after
the join. Those comparisons await fresh instrumentation and natural deals.

The original logs separately estimated **seat points** at each partner's
first card. For askers, mean predicted points were −4.84 against +1.13
realized on all 166 games. Volunteers had 137 forecasts on 49 deals,
+0.78 against +1.39 realized on the matched games. Missing estimates
were excluded from both sides of that comparison. These point estimates
cannot recover how many tricks either player expected to take.

### Selection hypotheses to check independently

Being able to decline an unjoined request may let weak hands ask cheaply.
A volunteer who treats the asker as a typical compatible hand may require
an unusually strong hand to join. Conversely the asker may underestimate
how selective a partner was. Differences in policy, information at the
turn and actual card play could also matter. The observed splits cannot
identify a cause. On fresh natural deals measure joining and displacement
rates at each opportunity, conditional hand predictions and subsequent
tricks separately. Compare the ordered and unit-weight arms on the same
prefixes. Keep the descriptive split out of every optimization objective.

## Reproduction

From the repository root, with the frozen anonymous archives available,
run the following read-only analysis. Omit the last option for realized
splits only.

```sh
uv run --no-sync python -m experiments.vraag_tricks tournament_results/reopen-league --forecasts "$ROLE_OUTPUT"
```

The reader pins each games.jsonl digest and checks complete rotations.
Actions 53 and 54 identify roles. These logs omit trump. For each suit
check the first twelve winners against subsequent leaders and the final
settlement against all four payouts. The same suit must be possible in
each joined rotation of a deal. Require an unambiguous role split. Every
one of the 166 pairs agreed with a separate native Game replay.

The archived first-turn file has SHA-256
`f701730f53359be768b682b620da3c4c1a48019059d8dc432bead51379d3eaba`.
It records seed, rotation, observer (0 asker or 1 volunteer), summed
asker tricks, summed volunteer tricks and makes. The offline Rust probe
was appended to `rust/src/table/positions.rs` at `ab63a23` and run in
release mode with feature rl and one Rayon thread. Enumerate joined games
in lexicographic block directory order then log order. For zero-based
joined-game index i and absolute acting seat p, use stream
`(0xef03 << 48) + 4*i + p`. Replay up to that actor's first card,
sample compatible hands from public facts and that hand, and play the
recorded representative through ordinary private continuations. Keep
these post hoc results separate from the original match estimates.
