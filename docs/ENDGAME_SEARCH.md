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

## Do extra layouts buy better moves on the clock?

The optional `ending-clock` feature runs an offline Rust comparison in a
release extension. The ordinary app does not compile it. To reproduce, build
with `uvx maturin==1.17.2 build --release --locked --features ending-clock -m rust/Cargo.toml -i .venv/bin/python`,
install that wheel in a separate environment and run outside the checkout
with `RAYON_NUM_THREADS=1 python -c 'from wiezen_core import _wiezen_core as m; m.ending_clocks()'`.

Use fresh scripted deals with at least two distinct choices, one position
per deal. Alternate order within each clock. For each number of remaining
tricks, use 128 positions at 20 ms and the first 64 again at 250 ms. Both
use the usual deadline reserve. A completed solver sample covers all root
choices. Sample uniformly without replacement, stop on exhaustion and
discard partial comparisons. Rust A retains its usual draw schedule and
pruning. Count its distinct layouts off the clock by replaying the sample
keys up to the shortest nonzero candidate count and up to the last draw.
The fixed eight-draw control uses identical layouts with replacement.

Each `clock` row records search key, clock in ms (0 for fixed), remaining
cards, contract, solver-first flag, layout count, both elapsed times in
microseconds, reference draws, distinct layouts at the longest then shortest
sample counts, complete solver draws, both actions (99 if missing) and
solver minus reference points summed over 128 fresh private continuations.
Use zero for agreements and leave unscored pairs missing. Resample whole
positions within each depth 10,000 times, separately per clock. As above,
the private reviewer favors its own assumptions.

One local single-worker run switched from battery to AC. These are medians
at 250 ms, with 64 decisions per row. The last column counts positions
where the solver completed every possible layout.

| Tricks left | Rust distinct, shortest / longest | Solver distinct | Solver ms | All layouts |
|---|---:|---:|---:|---:|
| 3 | 40 / 50 | 50 | 0.27 | 64 |
| 4 | 211 / 306.5 | 1,050 | 21.50 | 49 |
| 5 | 181 / 259.5 | 1,020 | 235.01 | 8 |
| 6 | 124 / 144 | 69 | 235.01 | 0 |

All 256 completed. The 72 disagreements gave 24 gains, 42 losses and
six ties. Including agreements the difference was −0.055 seat points
(95% interval −0.095 to −0.020). The biggest loss was 2.34 on Piccolo
with 17 cards left. At 20 ms the solver missed 14 of 128 six-trick cases.
The other 498 decisions averaged −0.024 (−0.052 to +0.002). One private
call exceeded 20 ms. On the fixed eight layouts the ratio of summed Rust
to solver time was 3.36 at three tricks and 1.41 at four. The bigger
coverage gains also reflect sampling without replacement and Rust
spending more time on each private continuation as the clock allows.

## Can seeing all hands help price Vraag?

Run the release command above with `m.offer_clocks()`. The optional integer
argument skips that many positions if a session is interrupted. There are
96 fresh synthetic deals without a compulsory declaration. Script 64
opportunities to ask (16 at each opening position after zero to three
passes) and 32 responses to an assigned opening Vraag. These histories
test decisions under specified information. They cannot tell us how
frequently people would ask, join or overcall.

First, try exact alpha-beta from the opening lead on 48 joined contracts,
rotating the partner. Solving one deal includes overtricks. Separately,
test a cheap approximation. On a sampled layout both sides optimize one
trick at a time with all hands visible. Charge for using trumps and high
cards, replan each trick, then solve the last three tricks exactly.
This heuristic has no fitted contribution threshold or claim to optimal
13-trick play.

Give four methods 250 ms each on one thread, rotating order. All choose
one action from the whole legal menu across sampled deals. The two
experiments retain Rust A's original sampling, prior bids, signal and
private auction. Intervene only on a candidate Vraag, joining or passing
over a Vraag. Keep the original result whenever a higher bid displaces it.

* **Play only** keeps the simulated partner selection, solo and decline
  decisions. Replace card play for a surviving Vraag with the approximation.
* **Open invitation** also reconsiders later joins and solo acceptance.
  If nobody joins, the asker accepts only a positive solo payoff. Work
  backwards, comparing each responder's join payoff with that responder's
  actual alternative after passing. This solves the reduced choice for
  those estimated payoffs, conditional on no competing bid. It allows
  simulated players to avoid mistakes a real bidder cannot see.

Use the reference and the existing ordered inference player as controls.
Lock all four bids before a new 64-layout Rust A review of every legal bid
without pruning. Compare the review points for the chosen bids, retaining
agreements. Report descriptive 95% paired bootstrap intervals over 10,000
resamples by deal within ask and response groups. The reviewer shares the
reference policy. An independently played match and human choice data
would be stronger tests.

| Method | Asked / 64 | Joined / 32 | Median auction draws | Mean review gap vs Rust A (95% interval) |
|---|---:|---:|---:|---:|
| Rust A | 26 | 7 | 31 | baseline |
| Play only | 23 | 6 | 33 | −0.031 (−0.186 to +0.125) |
| Open invitation | 59 | 10 | 33 | −0.671 (−1.213 to −0.210) |
| Ordered | 42 | 4 | 34 | −0.055 (−0.298 to +0.200) |

The original solver finished 0/48 full deals. The approximation took a
median 34.5 microseconds on the same deals. All 384 timed decisions
completed. CPU speed limits interrupted the run after 32 then 95 complete
decisions. Resume at the unfinished position, excluding the partial output.
The second segment allowed CPU speed limits down to 90% after the first
stopped at 97%. Treat throughput as a local observation.

Of the 33 extra asks under open invitations, 20 graded below Pass. Across
all 64 ask opportunities the gap was −0.519 (−0.923 to −0.165).
The largest single loss in the full panel, 15.57 points, was a switch
from Pass to Piccolo over an offer. Different sample counts can affect
other bids. Knowing the layout lets responders decline bad partnerships
and the asker escape a bad solo. This can understate risk against real
players. Keep the reference. Revisit private bidding with faster card
play separately from any claim about human behavior.

A `full` row has nodes, elapsed microseconds, exact leader points (99 for
timeout), approximate microseconds and approximate leader points. A `bid`
row has seed, target action ID, prefix length, review effective sample
count, target and Pass review values, then four groups in table order.
Each gives choice, draws, microseconds, prediction and fresh review value.

## Faster exact search for joined Vraag

Adapt the ideas in [Haglund and Hein's DDS algorithm description](https://privat.bahnhof.se/wb758135/bridge/Alg-dds_28_x.pdf)
to the actual Wiezen teams and trump. At a trick boundary first ask if the
declarers can force eight tricks. Reuse lower and upper bounds to find the
exact trick count, stepping up after a yes and down after a no. This is
necessary because Wiezen pays for overtricks and penalizes each undertrick.
Try the previous cutoff move and likely winners early. Count only provable
quick winners. Key the cache by leader and relative ownership within each
suit. A hash collision can lose work but cannot cause a false match.

Run the same extension with `m.fast_tricks()`. On the original 48
joined openings, the first version answered 27 make-or-break questions
and finished two complete scores at 250 ms, compared with zero complete
scores for the original search. A timeout is unknown. The first solver
was never timed on a threshold-only query.

Before each opening, compare both solvers on the same board at four
shorter depths. All 192 scores matched. Ratios of total times including
initialization were 1.05×, 3.13×, 8.04× and 18.41× for three through six
tricks left. This measures a cold solve per deal at a trick boundary.
It does not measure a whole auction. The `parity` rows contain board,
depth, both times (microseconds), both node counts and future team
tricks. The `fast` rows give board, threshold result, elapsed time,
full trick count, cumulative time, nodes and table hits. Missing answers
use 99. Results describe one local run.

### What contraction saves

Both original searches already used the engine's rank contraction. On one
fixed deal, cards in a sequence can represent one another. Only ranks
removed on **completed** tricks bridge gaps. A second optimization borrows
the idea of [partition search](https://web.cecs.pdx.edu/~bart/cs510games-summer2002/papers/partition.pdf).
Back up which ranks mattered to the trick winners in a proof. If a losing
alternative uses a card below every necessary rank in its suit, the same
proof rules out other low cards in that suit. Apply this locally within a
node. A cache hit on different physical ranks disables that extra shortcut
for the proof. Neither shortcut implies that two real cards communicate
the same information to a human.

On 48 five-trick positions the exact results agreed in all three modes.
Times are local sums in a fixed order. Node counts are the more repeatable
comparison. All three modes keep the same bound search and instrumentation.

| Candidate handling | Nodes | Total ms |
|---|---:|---:|
| All physical cards | 40,594 | 3.661 |
| Ordinary contraction | 26,214 | 2.264 |
| Contraction plus proof skips | 16,185 | 1.770 |

That is 35% fewer nodes from ordinary contraction and another 38% from
proof skips. In this run the final search matched all 192 original
scores. It ran 23.88× faster in aggregate at six tricks, while at
three tricks initialization made it slightly slower. On the 48 full deals
it proved 29 threshold answers and finished two complete scores. A change
of two threshold answers in one timed run is weak evidence. Discarding
unsolved layouts would introduce selection bias.

The extra `control` rows contain board, mode (0 all cards or 1 ordinary
contraction), microseconds, nodes and contracted cards. The `saved` rows
give board, depth, ordinary contracted cards and additional skips for the
final method. To run the separate randomized regression use
`uv run --no-sync cargo test --locked --release --manifest-path rust/Cargo.toml --features ending-clock contraction_preserves_the_physical_result`.

The separate check on 1,024 fresh joined Vraag endings matched the
uncontracted search on all 4,608 trick targets. This verifies the tested
perfect-information answers, with both sides using the same bound logic.

### Where this applies in the reference

The [reference](../rust/src/search.rs) already contracts sequences.
It protects exposed cards and separates some winning sequences in second
and third hand because the next player sees the physical rank. Leads and
discards can carry information too. The new skip proves a threshold on
one layout against optimal replies. It cannot certify equal review values,
or identical partner reactions, for two real moves.

Use such skips inside a fixed-layout calculation. At the real decision,
reuse only a payout proved across all compatible histories and replies,
or prune a dominated action if even its upper bound cannot beat a common
alternative's lower bound across those layouts. Keep unresolved cards
available to private search. If the bound depends on the sampled deals,
use it to prioritize work and confirm the choice on fresh private draws.
A timed-out layout stays in the sample with a fallback. Excluding it would
favor deals that were easy for the solver.

## Can private Rust A stop with a safe choice?

A separate Rust experiment keeps the real player's information boundary.
It enumerates the feasible hands, then **every physical reply** until
settlement, without assuming that players make optimal moves. For each
card and layout, record the lowest and highest possible actor points.

* **Robust** means that on every layout, one card's minimum matches
  or beats every alternative's maximum. Changing the probabilities of
  these layouts cannot make that choice worse.
* **Uniform** uses the same inequality after summing each bound over
  all layouts. It applies to the unweighted Rust A card root only.
* **Search** means no proof was found. Give the normal player the
  remainder of the original clock, charging for the failed check too.

Every physical member of a group must qualify before the player may
select the group. This admits arbitrary responses to the card shown.
It does not estimate which card is the clearest signal. Even a reliable
move can have an uncertain score. This experiment returns a move only.
Advice and review still need the values of alternatives.

A first screen on 128 positions per depth at 20 ms saved 54% of elapsed
time with two tricks left and 11% with three. It found no proofs at four.
Restrict the second run to the last three tricks with at most 90 layouts,
16,384 recursive calls and a 1 ms check with periodic deadline polling.
Discard incomplete proofs. Keep all eligible decisions in the timing
denominator, including those with too many layouts. Alternate call order
and compare against the existing timed reference with its own shortcuts.
Use fresh synthetic auctions, one decision per deal, including compulsory
and independent contracts. Recheck disagreements with 128 paired private
continuations. Resample whole deals within depth 10,000 times and treat
the two clocks separately.

| Fresh panel, 20 ms | 2 tricks | 3 tricks |
|---|---:|---:|
| Positions | 256 | 256 |
| Already resolved without draws | 115 | 7 |
| Additional robust choices | 65 | 21 |
| Additional choices under uniform weights | 7 | 3 |
| Median time to check, including failures | 13 µs | 24.5 µs |
| Reference → trial total seconds | 2.320 → 1.247 | 4.478 → 4.049 |
| Time saved (95% interval) | 46.3% (37.8–54.8%) | 9.6% (6.0–13.5%) |

Across these 512 decisions elapsed time fell 22.1% (18.2–26.0%).
The check avoided 96 additional searches. Of the 218 positions with a
proven choice, 172 also had fixed payouts for every move within each
layout. Exactly four proved moves changed the reference recommendation.
Three tied in the independent review and one gained 0.063 points.
Three fallback decisions also changed, including the worst loss of 0.156
on Troel (seed 16994051718905864558). The full mean review change was
+0.0008 points (−0.0010 to +0.0035). On fallbacks median draw counts
went from 346 to 340 and from 97 to 95.

At 250 ms the first 16 cases at each depth saved 16.0% (4.0–30.4%),
with all 32 recommendations unchanged. No call exceeded its allowance
in the fresh run. These are local choice timings on a balanced late-game
panel. They cannot establish a full-game speedup or stronger play.

Reproduce with `m.private_bounds()` in the same one-thread release build.
A `bound` row records deal seed, clock, remaining cards, contract, layout
count, method, all-payouts-fixed-within-layout flag, proof microseconds,
reference and trial microseconds, both draw counts, both action IDs,
uniform lower bound on gain for a changed proven choice (zero placeholder
otherwise), and the sum of 128 private review differences. A missing
choice is 99 with a dash for the review. No live policy changed.

## Does faster double dummy improve joined Vraag play?

Use `m.solver_play()` in the same one-thread release build. Script a
Vraag and a join, rotating the partner, then play private replies to a
decision with at least two distinct options. Keep 128 fresh deals per
depth (four, five and six tricks left), including partial tricks and both
sides of the partnership. At 20 ms compare four ways to choose one card.
Recheck the first 32 at each depth at 100 ms. Rotate execution order.

* **Rust A** keeps its usual private search and adaptive effort.
* **Fast double dummy** solves every candidate to its exact seat payout
  on the same layout. Use the fast trick search above, including the
  current trick in the target. Reuse its table across candidate cards
  on one layout only.
* **Corrected** starts with this solver. On the first layout and every
  fourth thereafter, also play out each candidate with private replies.
  Add the average private minus solver difference on those layouts to
  the solver mean across the whole sample. The correction targets the
  private rollout policy. A clock-dependent sample size and a noisy
  correction can still distort the comparison.
* **Shallow private** spends the entire clock on the same inexpensive
  private replies with effort four. This checks how much of any gain
  comes from coverage alone.

The three trials sample the same random permutation of legal layouts,
without replacement. Only count layouts completed for all choices.
When none completes use the first legal representative and flag the
miss. All decisions use only the actor's hand and public observations.

Lock the four choices before revealing the actual synthetic deal to the
harness. Play each distinct choice to settlement with a fresh eight-sweep
Rust A search at every subsequent nonforced turn, the usual physical
card selection and paired random streams. A second check compares the
moves on 128 new private continuations. It shares assumptions with the
private players. Report actual actor points first, including ties, with
10,000 paired whole-deal resamples within depth. These are exploratory
intervals. The longer-clock subset is a repeat, not independent evidence.

A `play` row contains seed, milliseconds, cards left, declaring side flag,
layout count, Rust A distinct layouts at the shortest nonzero and longest
draw counts. Each of the four methods above then gives elapsed microseconds,
draws, shortest count (or private checks for the trials), chosen action
(99 for a miss), actual actor points and summed private review difference
from Rust A.

| 20 ms, 384 deals | Median layouts at 4 / 5 / 6 tricks | Changed | Better / tied / worse | Seat points vs Rust A (95%) | Private check (95%) |
|---|---:|---:|---:|---:|---:|
| Rust A | 36 / 19.5 / 14 | — | — | — | — |
| Fast double dummy | 859.5 / 496.5 / 213.5 | 141 | 22 / 344 / 18 | +0.076 (−0.068, +0.224) | +0.035 (+0.013, +0.058) |
| Corrected | 473.5 / 254 / 129 | 156 | 20 / 344 / 20 | +0.005 (−0.156, +0.169) | +0.006 (−0.020, +0.030) |
| Shallow private | 228 / 131 / 80.5 | 149 | 22 / 344 / 18 | +0.029 (−0.122, +0.177) | +0.037 (+0.016, +0.058) |

The solver lost 10 on seed 16994333193882591287 and gained as much as
12 on another deal. Compared directly with shallow private it gained
0.047 points (−0.068 to +0.169). At 100 ms on 96 repeated deals its
gap from Rust A was +0.125 (−0.094 to +0.438), with three better results,
88 ties and five worse. Its private review difference was −0.003
(−0.035 to +0.031). No method missed a choice or exceeded its clock.
More layouts did not establish stronger play.

## Playing the partnership through to settlement

After the single-decision screen, compare fast double dummy and shallow
private against Rust A. Use `m.solver_match()` in the same release build.
Take 384 different fresh synthetic deals, each with a scripted join and
a shared private history through trick seven. Include forced and tied
continuations. Cycle the three partner offsets evenly. Run four endings
per deal, rotating execution order. Each candidate takes both declaring
seats in one game and both defenders in the other, always facing Rust A.
All seats see only their own cards and the public record. At each turn
allow 20 ms for a decision between groups and apply the same physical
card selection rule. Match seeds by play number, even after divergence.

For each candidate subtract the declarer score when Rust A declares
from the declarer score when the candidate declares. Halve this difference
to get the candidate's mean seat payout over both sides. A higher number
is better. Compare candidates on the same deals, resampling whole deals
within partner offset 10,000 times. Include actual overtricks and failures.
This tests repeated use by a partnership, including whether the second
player can execute a plan with private information. It cannot isolate
an individual seat's skill or establish strength against human bidders.

A `match` row records deal seed and zero-based partner offset, then fast
declaring, fast defending, shallow declaring and shallow defending. Each
game records declarer points, then nontrivial decisions, elapsed microseconds,
draws, missing choices and clock overruns for Rust A and the candidate in
that order. Draws include repeats for Rust A.

| 20 ms, 384 deals | Mean seat payout (95%) | Better / tied / worse | Contracts made by candidate / Rust A |
|---|---:|---:|---:|
| Fast double dummy | +0.174 (+0.049, +0.309) | 94 / 228 / 62 | 130 / 120 |
| Shallow private | +0.039 (−0.094, +0.174) | 77 / 241 / 66 | 129 / 127 |

The solver's mean was positive at all three partner offsets. Removing
any one deal leaves +0.159 to +0.187. On its worst deal, seed
16994896143835988330, the solver's team failed for −6 as declarers
and then conceded +3 to Rust A on the same contract. Both trials had
that loss. The difference between the two trials' results against Rust A
was +0.135 (−0.030 to +0.303). The solver beat the reference here.
The cheaper private control leaves uncertainty about how much of that gain
requires double dummy.

Across 1,536 endings there were three over-budget solver calls, twelve
for the reference and four for shallow private. One shallow call used
the fallback. All games count. The solver made 5,167 searches consuming
55.05 seconds and Rust A 5,052 consuming 84.24 seconds in those matches.
The solver stops on exhausting the possible layouts. Search counts
and histories can differ after the first disagreement.

### Longer clock on new deals

Use `m.solver_match(True)` for the separate 100 ms run. Keep the same
procedure on 384 new deals, with only the first two games per deal,
alternating order. This asks if the advantage holds with more time.
The different deals prevent attributing any change in the margin solely
to the clock.

| Clock | Solver better / tied / worse | Contracts made by solver / Rust A | Mean seat payout (95%) | Excluding deals with an overrun |
|---|---:|---:|---:|---:|
| 20 ms | 94 / 228 / 62 | 130 / 120 | +0.174 (+0.049, +0.309) | +0.176 on 378 deals |
| 100 ms | 70 / 264 / 50 | 108 / 102 | +0.092 (−0.036, +0.225) | +0.091 on 381 deals |

At 100 ms no call missed a decision. One solver and two reference calls
overran. The solver consumed 234.88 seconds for 5,150 decisions and the
reference 424.93 seconds for 5,050. Much of the solver's saving comes
from finishing all layouts in small endings. Its worst result came on
seed 16995177618812698662. It failed for −10 while Rust A made the
contract for +2. The mean remained positive after removing any single
deal (+0.078 to +0.108). Sampling uncertainty is larger than this range.

The 20 ms result supports testing the solver further as a late-game
partnership player. The longer-clock advantage is uncertain. Neither test
covers bidding, early play, unfamiliar partner behavior or other contracts.
Keep the solver offline. An important follow-up is to change only one
seat, leaving its partner on private search.

### One solver with a private partner

Run `m.solver_match(single=True)` on 384 further synthetic joined deals,
20 ms from the last six tricks. Keep the same prefixes, order rotation
and physical card rules within a deal. In each of four endings replace
just one player with fast double dummy. The partner and both opponents
use Rust A. The `seat` record repeats the short-clock format in order of
asker, partner, then the two defenders clockwise from the asker. The
first work block covers all three Rust A seats, the second the solver.

Average the solver's own seat points over its four roles on each deal.
This equals its advantage over putting Rust A in all seats and averaging
their scores on the same board, since that sum is exactly zero. Use all
deals including ties and clock misses. Report a paired 95% interval by
resampling deals within the three partner offsets 10,000 times. Raw role
scores confound role and policy. This is a separate transfer screen with
private partners, without a direct comparison to two solver seats.

Across the 384 deals the one-seat player earned +0.052 points per
game (95% interval −0.025 to +0.130). It came out ahead on 86 boards,
tied on 242 and lost on 56. On its worst board (16995459093789409482)
the declaring team scored −6 with the solver in either declaring seat
and +2 or +3 when the solver defended. Dropping any single deal left
+0.040 to +0.063. Excluding the nine deals with a missed decision or
an overrun left +0.058. Of 5,138 solver calls one missed and nine
overran. Of 15,113 Rust A calls three missed and ten overran.
A one-seat benefit is plausible but uncertain. The earlier team test
used different boards and changed two seats at once.

### Is there an extra benefit when both switch?

The first 384 one-seat deals permit a direct comparison. Reuse those
four recorded outcomes. On the exact same boards and prefixes, run
`m.solver_match(panel="partners")`. Add three games at 20 ms, alternating
order within partner offset. In file order, the solver controls both
declaring seats, both defenders, then no seats. Check the original seed
and offset row by row. Compare only after all three games on every deal.
This is a development check, since the four single-seat results were
already known and the two batches run at different times.

Let A and B be declarer scores with just the asker or just the partner
switched. Let C and D be declarer scores when switching each defender
alone. Let X and Y be the corresponding scores with both declaring seats
or both defenders switched and Z the all-private score. The four isolated
effects from the switched player's perspective are A−Z, B−Z, Z−C and Z−D.
The extra effect for declaring is X−A−B+Z, and for defending is C+D−Y−Z.
The main comparison averages these two effects. Equivalently subtract
twice the one-seat average from the team average. Z cancels, including
any timing noise in that control. A positive team score alone does not
show that the solver needs a like-minded partner.

Separately, `m.solver_match(panel="replicate")` repeats the four one-seat
games on 1,536 fresh deals, 512 for each partner offset. Seeds begin at
`0xebdd000000000000`. Keep the same search settings, score and whole-deal
interval as the first one-seat test. The primary result uses these new
deals alone. Retain all misses, overruns and ties. No tuning on this set.
Both panels use the same fields as the earlier seat rows with a leading
panel name and one work block pair per game.

| 20 ms comparison | Deals | Mean seat points (95%) | Better / tied / worse |
|---|---:|---:|---:|
| Both solver seats, original boards | 384 | +0.112 (−0.016, +0.241) | 78 / 252 / 54 |
| Extra effect beyond two individual switches | 384 | +0.008 (−0.109, +0.128) | 56 / 267 / 61 |
| Single solver seat, fresh boards | 1,536 | +0.161 (+0.120, +0.202) | 424 / 863 / 249 |

The fresh result stayed positive at every partner offset. Omitting any
one board left +0.157 to +0.164. Removing all 27 boards with clock
flags left +0.162. The solver missed 4 and overran 22 of 20,707 calls.
Rust A missed 10 and overran 42 of 60,770. The worst board for the
solver was 16995740568766120543. The declaring side scored −6 with
either solver declarer and +3 or +2 against a solver defender. The
−4.25 average loss counts in full.

A private partner was enough to see an advantage in the last six
tricks on these scripted partnerships. The separate interaction estimate
is imprecise. On seed 16995459093789409393 the extra effect was −5.
The two solvers declaring together scored −6, exactly what the asker
alone achieved, even though changing just the partner had scored +2.
The all-private result was −8. A useful next test is to let private
players select the partnerships themselves before intervening.

## Do naturally selected partnerships change the result?

Run the release experiment with `m.solver_match(panel="natural")` and
`m.solver_match(panel="mixed")`. Use 512 consecutive new deals per panel
starting at 0xebde000000000000 and 0xebdf000000000000 respectively.
The first uses four Rust A bidders. The second rotates two ordered v2
bidders through masks 3, 6, 12, 9, 5 and 10. Let the actual Rust policies
select their bids with 16 fixed sweeps, including any decision to play
alone. Count every deal. Only proceed on a standing joined Vraag.
Play seven tricks using Rust A at four fixed sweeps for every seat.

On each remaining deal, run the single-seat method above three times.
Keep three Rust A players and rotate the solver through the four roles.
Use 20 ms per decision, including construction and weighting, and
interleave method order within seat. Compare these solver estimates.

1. Give each feasible layout equal weight.
2. Apply the existing pairwise likelihood model to public bids.
3. Include observed card choices in that likelihood as well.

Every method uses the same legal constraints and samples layouts without
replacement. The soft weights never use the actual hidden layout, the
other players' style labels or the acting player's own choices as evidence.
Compare weighted point differences from the first card. Dividing by the
common positive sum of weights would not change the winner. This is a
cheap existing approximation. It does not fit a new bidding convention.

Report the uniform solver versus Rust A, then the paired change from
weighting on the same deals. Use 10,000 whole-deal resamples within
each panel. Show coverage, ties, flags and the mean counting all other
deals as zero effect. The different auction panels have different deals
and different qualifying partnerships. Directly comparing their averages
does not isolate a bidder's effect. Treat these comparisons as exploratory.

Each row starts with panel, deal seed, ordered bidder mask and status.
`other` and `settled` require no play comparison. A `joined` row then
gives absolute asker and partner seats, followed by the four single-seat
game blocks for each method above in order.

| 20 ms, seat points on eligible deals (95%) | All Rust A bidders | Two ordered bidders |
|---|---:|---:|
| Joined deals | 150/512 | 108/512 |
| Uniform solver vs Rust A | +0.098 (−0.030, +0.232) | +0.208 (+0.019, +0.403) |
| Bids vs uniform | −0.027 (−0.118, +0.063) | −0.088 (−0.197, +0.014) |
| Bids and plays vs uniform | +0.008 (−0.078, +0.112) | −0.035 (−0.130, +0.051) |

Including every auction as assigned, the uniform solver gained 0.029
and 0.044 points respectively. Removing deals with misses or overruns
left +0.106 and +0.197 per qualifying deal. In the mixed panel, ordered
players accounted for 82 of 108 asks and 32 joins. On mixed seed
16996303518719541341 the declaring side made +2 with the uniform
solver in the joining seat but lost 6 with either evidence model.
The bids-only model also conceded an extra overtrick in one defensive
rotation. That cost 2.25 points averaged across roles. There is no
clear gain from these soft weights. Use uniform sampling in the next
test. Human bidding and different evidence models remain open questions.

### Does the advantage hold at a longer clock on the same deals?

Use `m.solver_match(longer=True, panel="natural")` and repeat with
`panel="mixed"`. Use the same inclusion and bidding rules on new sets
of 512 deals starting at 0xebe0000000000000 and 0xebe1000000000000.
Record eight games per qualifying board, four roles at 20 ms followed
in file order by four at 100 ms. Alternate clock order within the deal.
All seats get the same clock within each game. The primary comparison
is uniform solver seat points against Rust A at 100 ms. Also estimate
the change in that advantage from 20 ms using the paired board results.
Keep the auction populations separate. The width of each interval
matters when interpreting a change of sign.

| Mean solver seat points (95%) | Rust A bidding | Mixed bidding |
|---|---:|---:|
| Eligible deals | 123/512 | 132/512 |
| 100 ms | +0.037 (−0.089, +0.165) | +0.180 (+0.032, +0.337) |
| 20 ms | +0.075 (−0.089, +0.232) | +0.017 (−0.140, +0.165) |
| Paired change at 100 ms | −0.039 (−0.218, +0.155) | +0.163 (−0.044, +0.388) |

The solver finished ahead on 27 deals and behind on 16 at 100 ms
after Rust A bidding. The mixed counts were 29 and 18. Including all
other auctions as ties gave +0.009 and +0.046 points per deal respectively.
No 100 ms call missed a decision. Removing the two mixed boards with
overruns gave +0.185. At 20 ms Rust A missed five calls in the first
panel. Removing all clock flags from the paired comparison left changes
of −0.040 and +0.167. On mixed seed 16996866468672962750, the solver
tied at 20 ms and lost four points on average at 100 ms. Its side failed
for −6 in both declaring roles and conceded +2 in both defensive roles.
Neither panel establishes that longer clocks change the solver advantage.

### Can one seat use a smaller budget?

The matched test gave all players more time together. To isolate the
cost of shortening just the solver clock, use the same release command
with `m.solver_match(panel="natural_short")` and `panel="mixed_short"`.
Replay the same auctions and seven-trick prefixes. Keep Rust A at 100 ms
on all three seats and allow the solver 20 ms. Play one game per solver
role. Match every board ID, bidding mask, eligibility and role assignment
to the archived matched-clock records. Reuse their 100 ms outcomes as
the paired control. Report the short solver's mean seat points and the
paired change from the original 100 ms solver on the same deals, including
all flags and ties. Bootstrap complete deals within panel as before.
Report elapsed search time per decision separately. A fivefold change
in allowance need not produce a fivefold change in actual search time.
These are previously examined deals, with the control played in a
different session. An interval around zero does not establish parity.

| Solver 20 ms, Rust A 100 ms | Rust A bidding | Mixed bidding |
|---|---:|---:|
| Eligible | 123/512 | 132/512 |
| Mean solver seat points (95%) | +0.057 (−0.059, +0.179) | +0.133 (−0.015, +0.278) |
| Better / tied / worse | 27 / 84 / 12 | 27 / 83 / 22 |
| Change vs 100 ms solver | +0.020 (−0.083, +0.122) | −0.047 (−0.146, +0.038) |
| Mean ms per searched choice, solver / Rust A | 10.79 / 82.80 | 10.66 / 83.82 |

No missed choices. One solver overrun in the first panel. Mixed seed
16996866468672962750 again cost four points. Cutting the solver allowance
changed the score on only 43 of the 255 eligible boards. This suggests a
useful cost saving but leaves the size and direction of the effect uncertain.

## Which decisions benefit?

The earlier 384-decision check suggested looking at leads. On 99 leads
the solver gained 0.222 points (−0.051, +0.576). Use fresh scripted
joined Vraag deals for two separate development comparisons. Run
`m.solver_match(panel="decisions")` then `panel="relead"` in the
single-threaded ending-clock build. Each takes at most 32,768 consecutive
seeds starting at 0xebe2000000000000 and 0xebe3000000000000 respectively.
Use the first qualifying deal per slot, with at least two distinct
options. Rotate partner offset and alternate decision order. Never use
the true layout to choose the move. Keep all misses (first representative)
and overruns. No exclusions based on outcomes.

* **Card choice** compares the solver to Rust A on 1,536 positions,
  evenly covering the four places in the trick at four, five and six
  tricks left. Report leads, following suit, void with a trump available,
  and void without trumps. These describe the choice available before
  either policy acts, even if a player opts against trumping.
* **Next lead** uses 768 different fourth-hand choices with a winning
  option, equally split across the three depths. If the actor wins,
  there is no new observation before leading again. For each winning
  card, sum the results for each possible next lead over the sampled
  deals, then take the best total. Ordinary double dummy optimizes
  separately on every deal before summing. Keep losing options unchanged.
  This borrows the idea of consistency across worlds from
  [αμ](https://arxiv.org/abs/2101.12639) for just one future decision.
  It leaves all subsequent double-dummy assumptions in the estimator.
  Also reconstruct ordinary solver choices from the exact same layouts
  to distinguish this correction from its sampling cost.

Both methods have 20 ms apiece. The primary metric is the paired change
in actual actor points after replacing **only this card**. Lock all
choices, then settle each distinct choice with ordinary private eight-sweep
Rust A play, including the next lead. This measures the recommendation
when a player can reconsider on the next turn. It does not test forcing a
two-card line. Use 10,000 paired deal resamples within depth and turn.
Subgroups overlap and are exploratory. Each row gives the seed, depth,
zero-based place, role, situation, option count, total optimism gap,
then microseconds, layouts or draws and miss flag per method, then
choice and points for control, trial and same-layout control.

### Single decisions at 20 ms

| Situation | Decisions | Changed | Mean points vs Rust A (95%) |
|---|---:|---:|---:|
| All | 1,536 | 539 | +0.012 (−0.063, +0.088) |
| Lead | 384 | 183 | −0.003 (−0.214, +0.203) |
| Follow suit | 511 | 143 | −0.027 (−0.141, +0.080) |
| Void with trump available | 306 | 78 | +0.127 (−0.010, +0.278) |
| Void without trumps | 335 | 135 | −0.015 (−0.152, +0.125) |
| Second to play | 384 | 128 | +0.146 (+0.010, +0.289) |
| Third to play | 384 | 104 | −0.044 (−0.180, +0.089) |
| Fourth to play | 384 | 124 | −0.049 (−0.169, +0.057) |

The solver made 100 improvements and 79 losses. Its median was 370.5
distinct layouts versus 19 draws for Rust A. The earlier lead advantage
did not repeat. Second to play looks interesting among several comparisons.
On seed 16997147943649673967, playing the ace of spades instead of
the five brought the asker from −8 to +2. On 16997147943649673951,
playing the ace of clubs instead of the three cost a defender eight
points. Even in this subgroup the solver can be badly wrong.

Both searches ran late once, on the same board. Excluding that deal
gave +0.014 overall. Neither missed a move. The report initially stopped
because it assumed that zero draws imply a missing action. Rust A can
prove a move directly. One such row had a valid choice and the same
score as the solver. Retain the original results and validate the
explicit miss flag. The second panel had not begun at this stop.

### Making the next lead playable

The common-lead restriction reduced the apparent value of the best
line on 375 of 768 deals, by 0.160 points averaged over all 768.
But it changed only 13 decisions when comparing the same layouts.
The change in actual seat points was −0.010 (−0.035, +0.007).
At 20 ms per method it covered a median of 216 layouts versus 332
and changed 17 choices. Two improved, four worsened and the other
762 deals tied, giving −0.013 (−0.039, +0.004). Neither missed a move.
The trial ran late once. On seed 16997429418626387152 the defender
played the ten of hearts instead of the king and went from +6 to −2.
This restriction exposed optimistic valuations but did not improve
recommendations. Keep ordinary sampled double dummy as the comparator.

### Larger independent checks with fixed work

Use `panel="fixed_cards"` and `panel="signals"` in the same API. Each
assigns 24,576 consecutive synthetic boards, starting at 0xebe5000000000000
and 0xebe6000000000000 respectively. Set Rayon threads to available
hardware threads. Each decision uses one thread. Parallelize independent
boards and write results in input order. Cycle through depths four to six,
all four places in the trick and all three partner offsets. Keep explicit
rows for unavailable and forced cases. Compare one physical action per
policy on a common deal, then ordinary eight-sweep private play. Use
10,000 paired resamples of the eligible deal differences, with seeds
equal to the starting IDs. Also report the mean across all assigned deals
including unchanged rows as zero. Neither comparison estimates speed.

* **Fixed search.** Require two distinct representatives. Compare the
  solver on up to 256 unique layouts to 32 private sweeps, with second
  seat as a planned subgroup. Also keep the solver's decision on the
  first 32 layouts to measure what additional samples buy. Stop at
  exhaustion. The groups are executed with the usual physical card draw.
* **Physical signalling.** Let Rust A choose the group at 32 sweeps. If
  it contains multiple cards, play the highest and lowest separately.
  Retain the same partner and opponents and pair continuation randomness.
  Measure the point change and how often a partner still to play in the
  trick plays a different card. A different reply may also reflect
  changed opponents or sampling order. This measures sensitivity to the
  physical card with current bots. It cannot establish an intentional
  convention or its value to humans.

The 16-thread fixed search stopped on the host speed guard at 17,344
of 24,576 assigned boards. Preserve the partial file and draw no
strength conclusion. The signalling check used seven threads and
completed all 24,576 assignments.

| High minus low | Eligible choices | Mean seat points (95%) |
|---|---:|---:|
| All | 7,099 | −0.034 (−0.072, +0.003) |
| Lead | 2,220 | −0.082 (−0.159, −0.006) |
| Follow suit | 2,402 | +0.005 (−0.067, +0.076) |
| Void with trump available | 906 | −0.059 (−0.159, +0.043) |
| Void without trumps | 1,571 | −0.012 (−0.064, +0.042) |

The partner still had a turn in 3,764 cases. The partner's physical card
changed in 797 (21.2%), including a different suit in 366 (9.7%).
Playing high gained points 512 times and lost points 578 times. Mean
change across all assigned boards was −0.010. On seed 16998273843556518278
a defender leading the eight of hearts earned +10, with a ten of spades
from the partner. Leading the nine instead earned −2, with a two of
diamonds from the partner. Other players also respond to the lead.
On 16998273843556523207 the joiner gained 14 by playing the higher
spade in fourth seat, after the partner had already played. These
observations justify studying the physical choice, including the cost
of signalling to opponents. There is no case here for always playing
the high card.

### Does the solver help across roles after an ordinary auction?

Use `panel="roles"` and `panel="mixed_roles"` on 4,096 fresh assignments
each, starting at 0xebe8000000000000 and 0xebe9000000000000. Retain
the natural and mixed auction construction above, including the
seven-trick private prefix. On each eligible deal run an all-private
control and then switch just the asker, just the joiner, and each
defender separately to the solver for the rest of play. Use 32 fixed
sweeps for private players and up to 256 unique legal layouts per
solver decision. Pair by play index. Keep public turn order, partner,
hidden deal, and physical selection rules fixed. No future actor sees
the layout used to generate the game.

Record the seed, bidder mask and status. For joined deals record the
four seat IDs in role order and five triples of declaring score, solver
decisions and completed layouts. Subtract the control score in each
declaring role and reverse the sign on defense. Average the four effects
per deal for the primary outcome, with separate estimates by role as
diagnostics. Use 10,000 paired whole-deal resamples within auction
population, seeded by its starting ID, and show the all-assigned mean
with zeros outside eligible play. Keep all ties. Fixed work measures a
different comparison from a shared time limit. Do not combine the two.

**Which shortcuts are shared?** Every method starts from the same
player-view card groups, including the exceptions for visible winning
cards. Both variants in the next-lead comparison use proof skips for
both teams inside each double-dummy search. Only the solver seat uses
them in the role comparison. Rust A searches private continuations
with ordinary grouping. The physical signalling comparison uses Rust A
on both sides and changes only the physical card at the selected turn.
The role comparison cannot attribute a score difference to pruning alone.

## Can bridge search shortcuts help price a partnership?

The experiment above gave a solver one seat during **play**. An auction
asks about a much harder position with all 52 cards left. A bidder has
two distinct uncertainties. Who would join, pass or overcall on their
own information? How well could each standing contract play? Use the
solver for the second question. Giving the bidders perfect information
about one another made asking too cheap in the open-invitation check.

Two ideas from [ddfast's description of its bridge search](https://github.com/randalburns/ddfast)
and [DDS](https://privat.bahnhof.se/wb758135/bridge/Alg-dds_x.pdf) to
try in our own Rust search follow. The experiment keeps the existing
ordinary contraction, dependency skips and relative-rank cache.

* Remember a card that previously proved a bound. Try it first when
  legal. Index 4,096 one-byte hints by legal cards, seat, winning seat,
  trick position and target. A collision can only affect ordering.
* Count winners across suits when the leader can first draw **all**
  other trumps with top trumps from hand. Include the partner's trumps
  in that check. Only count already established winners in that same
  hand. Return full rank dependencies on this proof for safety.

Test each separately and together against the current solver on the
same 384 full synthetic hands starting at 0xebec000000000000, rotating
the joiner's offset for each eligible opening. Use 500,000 nodes per
arm per deal, including the first question of whether the partnership
can force eight tricks. Reuse its search to finish the trick count
where possible. Require identical answers whenever two methods
finish. Compare paired completion rates with 10,000 whole-deal resamples.
Count unfinished queries explicitly. The primary metric is how many
exact trick counts finish, including overtricks and undertricks. This
checks work, not elapsed time or bidding strength. A faster bound alone
must not cause hard deals to be dropped from an average.

Use the release test executable built with feature `ending-clock`.
First run `table::positions::double_dummy` for regression checks,
including thresholds against uncontracted shorter endings. Then run
`table::positions::double_dummy::fast::opening::ablation` with
`--exact --ignored --nocapture --test-threads=1`. Each opening row
has its seed, then four groups (baseline, hint, winners, both) with
threshold answer, threshold nodes, final trick count and total nodes.
An answer of 99 means unknown. No training or human deals are involved.

### Full-layout results

On all 384 layouts the four methods each finished only four exact trick
counts. The baseline proved make or set 107 times. Trying an earlier
cutoff move first reduced that to 80 (10 gains and 37 losses). Counting
sure winners alone proved 110 (three gains and no losses), and combining
both proved 81. Use only the winner check in the joint auction experiment.
The native test reported success and all 384 rows passed the independent
checks. The shell returned 145 following a cooling suspension. Treat this
as fixed-node development evidence only, with no speed claim.

### What the asker compares

Rust A ranks the legal bids by estimated **points for the acting seat**.
For each possible deal, consider who joins, who raises and what happens
if everyone passes. Passing is a real alternative whose continuation may
earn or lose points. Only a redeal is necessarily zero. A joined Vraag
with seven tricks scores −6 per partner, eight scores +2 and nine scores
+3. If the only possible partnership outcomes were seven or eight, even
a 70% chance of making eight would give 0.7 × 2 − 0.3 × 6 = −0.4.

The search uses each layout across the active options. It downweights
hands on which earlier voluntary actions looked costly compared with
the alternatives, including earlier passes. While a Vraag is open,
the reference also gives more weight to stronger hypothetical askers.
One extra estimated trick of personal contribution doubles this relative
weight. The reference anticipates this inference in replies to its own
Vraag. There is no required 5/3 split. Private estimates use each
player's own hand and public observations. Surviving bids get further
comparisons when the budget permits. See [bidding](../rust/src/auction.rs)
and [the reference convention](../rust/src/auction/convention.rs).

## Does a solver buy better bids at longer clocks?

Compare the same **decision**, keeping Rust A's private auction replies,
bid inference, shortlist and final confirmation. Change only how the
outer bidder prices a sampled deal that ends in a joined Vraag. This
includes a partnership after passing. Solo, displacement, decline and
unrelated contracts keep their normal continuations. The responder
never sees the actual asker's hand.

* A uses the usual private play on every sampled deal.
* Tail plays seven tricks by the earlier one-trick full-information
  policy, then solves all six remaining tricks exactly.
* Full attempt first spends up to 16,384 proof nodes on the entire
  layout, asking for eight tricks first, then the exact score. Use the
  winner check, rank grouping and proof-based skips. Use 16,384
  table slots instead of 131,072 on this short probe. If unfinished,
  use Tail and respect any proven make or set bound. Neither variant
  discards a layout because the solver hit the node limit. As for A, a
  clock interruption drops the whole incomplete comparison.

Use 64 Vraag opportunities and 64 Meegaan opportunities at 250 ms
each. Repeat the first 24 per role at 2 s and first 12 at 10 s. These
are nested comparisons, never additional independent deals. Rotate
through the four positions to ask and the three positions to volunteer.
For each index take the first reaching deal in its own 2,048-seed block
from 0xebed000000000000 or 0xebee000000000000 respectively,
using indices starting at 240. Two earlier four-lane trials at index zero
stopped on host speed limits after 35 decisions each. Exclude both.
All prior decisions come from private Rust A at 16 sweeps. This balances
opportunities, so the frequency of offers in the sample cannot estimate
a table's natural join rate.

Rotate method order. Use the same search seed and a single thread per
decision, with two independent boards in parallel, one per role. Combine all five
methods below in one run to share the A control. A host cooling flag
(WIEZEN_BID_COOL) may delay a new decision but never pause its clock.
Record speed limits and interpret throughput only on this shared host. Lock choices before
settlement. Play each distinct action through on the original synthetic
deal, with common seeds by phase and turn, private Rust A at 16 bidding
and 8 card sweeps. Retain all agreements and report any failure to finish
one sweep separately, substituting Pass. The primary comparison is the
paired change in the acting seat's actual points versus A. Report each
role and clock separately, with 10,000 paired whole-deal resamples,
disagreement counts and sensitivity to individual swings. Clock changes
use only overlapping boards. A favorable average from a few changed bids
is exploratory. Neither the continuation players nor the auction
prehistory constitute human validation.

Use the same release test executable as above with RAYON_NUM_THREADS=1
and WIEZEN_BID_MS set to 250, 2000 or 10000. Run
`table::positions::double_dummy::offer::bid_dd::comparison` with
`--exact --ignored --nocapture --test-threads=1`. Each biddd line gives
milliseconds, opportunity ID, index, deal seed, prior bids and actor.
For A, Tail and Full attempt it gives choice (99 on timeout), completed
sweeps including confirmation, elapsed microseconds, completed joined
forecasts, full-layout threshold and exact proofs, seat points and final
contract (0 redeal, 1 partnered, 2 alone, 3 other). Forecast work includes
finished calls within discarded sweeps. Count completed sweeps separately
from proofs. This experiment is offline only.

### What if the simulated bidders can see the layout too?

On the **same panels** give each simulated player full knowledge of one
sampled deal. Work backwards through the *remaining* partnership auction.
When no one has asked yet, a player can pass or ask. After Vraag, compare
joining now with that seat's own score after passing, including later
volunteers. At the end an unjoined asker can decline for zero. Break ties
by passing. An earlier Pass can therefore lead to a different asker and
even invite the original player back. Keep the higher contracts from
the ordinary private simulation. This optimizes partnership choices
conditional on no such overcall, with estimated contract values. It does
not solve all possible auctions.

Use the same seven-trick heuristic and exact six-trick finish for both
solo and partnership. A layout with a fixed opening lead and turned trump
has only three two-against-two partitions. Cache the number of tricks by
team within one candidate and one layout. If one side can take n tricks
the opposite side takes 13 − n. Recalculate native payoffs for each
contract, since reversing declarer and defender scores directly is
incorrect. Compare all twelve ordered pairings with fresh solves in the
regression test. Solo values use their own target and 3-to-1 payout.

Compare Rust A, the open partnership calculation, and an equal average
of the open and private continuations' points on each sampled layout.
For the average, price both terminal contracts by the same card method.
The half weight is an exploratory stress test. Private bids still supply
the overcall check and original standing flag in both variants. Bidder
zero commits to a single choice over weighted layouts. Only the matched
private settlement after commitment is used for grading. Report how many
extra asks actually find partners and how they score, since escaping
every bad partnership on paper can make weak asks look too safe.

Open and the 50/50 mixture are the fourth and fifth groups of the
same biddd row. For those two groups the three work fields count repriced
alternatives, distinct solver calls and cached trick totals used.
Repeated positions across clocks are not independent.

### Equal-time results

Keep Rust A. Giving simulated responders full information makes asking
look too safe against private players. Every method still uses the
earlier public bids and only the real actor's hand. A is the ordinary
private reference. Each entry below gives the number of times the player
chose the named action followed by the **mean change in seat points
versus A across all opportunities**, including agreements.

| Opportunity | Clock | Hands | A count | Tail | Full attempt | Open | 50/50 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Vraag | 250 ms | 64 | 21 | 26 / −1.16 | 23 / −0.19 | 59 / −1.23 | 42 / −0.75 |
| Vraag | 2 s | 24 | 6 | 8 / −0.29 | 6 / −0.13 | 23 / −0.96 | 16 / −0.96 |
| Vraag | 10 s | 12 | 1 | 4 / −0.92 | 4 / −0.92 | 11 / −3.75 | 9 / −4.33 |
| Meegaan | 250 ms | 64 | 25 | 25 / −0.91 | 25 / +0.13 | 26 / −0.97 | 24 / −0.92 |
| Meegaan | 2 s | 24 | 11 | 12 / +0.50 | 11 / +0.21 | 12 / −0.29 | 12 / +0.46 |
| Meegaan | 10 s | 12 | 7 | 7 / 0 | 6 / +0.67 | 9 / −2.00 | 7 / 0 |

On the same first 12 ask opportunities, Open asked 11 times at every
clock. A asked six, four and one times respectively. At 250 ms on all
64, 20 of Open's 39 extra asks ended in partnerships and five of those
won. The 95% paired interval for Open's score change was −2.73 to +0.19.
At 10 s it was −8.92 to +1.33. On synthetic case 243 at 10 s, Open's
Vraag lost six where A's Piccolo earned 15. On 240 it earned ten where
Pass lost two. For Meegaan, the apparent 10 s gain for Full attempt
came from a single changed decision. These panels do not establish an
improvement or a population loss.

All 1,000 decisions finished. The full attempt proved make or set on
1,481 of 18,847 contract calls including work in incomplete sweeps. It
finished two exact full trick counts. Most calls used the six-trick
fallback. On 10 s Meegaan decisions Open completed a median 813.5
sweeps versus A's 474, yet its two changed joins both lost. CPU speed
limits ranged from 85 to 100 percent, including 80 of 471 readings below
90 percent at 10 s. The same wall budgets and rotating order help, but
do not treat this as a calibrated speed comparison. More samples can
stabilize a biased model of which partnerships will form.

## A table for the final two tricks

Test only at a fresh lead with two cards per hand in a joined Vraag.
No forced lead, remaining exchange or hidden-deal weighting is decided
by the table. Each lookup gives the remaining tricks under perfect
information on **one sampled layout**. A bidder must still aggregate
over layouts.

Rotate the leader to seat zero, keep clockwise order, and record the
offset of the other seat on that side. Put trumps first. Sort the other
suits, forget gaps between ranks and keep the order of ownership in
each suit. There are 41 patterns for the lengths, 8! / (2!)⁴ = 2,520
owner words, and three partner offsets. A dense table keeps some
redundancy between equal-length suits to simplify the index. The
309,960 one-byte results and 131,801 index bytes take about 431 KiB.
The corresponding three-card layout would already have
102 × 369,600 × 3 = 113,097,600 result slots before indexing.

Generate once by playing every legal card in Rust, without grouping.
Store the tricks taken by the side on lead. Convert to the other side
by subtraction from two. The first version marked every physical rank as potentially important
on a lookup. This is safe but blocks pruning on earlier tricks. A
tighter bound covers every possible contested winner. In each suit
there must be a lower live rank for a winner to beat. Mark the second
lowest live rank and every physical rank above it. Singletons need no
rank dependency. Keep suit and follow obligations unchanged.
Check both thresholds on 4,096 positions with all trump, lead and
partnership offsets covered. Check entry into the table from five
tricks out as well.

Run the release test executable with feature `ending-clock` and
`table::positions::double_dummy::fast::endings::ablation` using
`--exact --ignored --nocapture --test-threads=1`. Measure table
construction separately. Compare the same 1,024 synthetic positions
at each of four, six and seven tricks left, alternating order in
blocks of 32. Require identical trick counts. Report the ratio of
total elapsed times, with paired block intervals. Fewer nodes alone
do not establish a speed improvement. A solver timing does not measure
the complete bidding loop.

On 1,024 positions per depth the all-ranks version at a37c0cd ran at
1.104×, 0.889× and 0.938× baseline throughput at four, six and seven
tricks left. The tighter mask reduced table-assisted six-trick work from
1,700,624 to 1,610,636 nodes. That still exceeds the original 1,418,513
nodes without the table. Throughput relative to the concurrent baseline
was 1.076×, 0.835× and 0.859×. All counts matched in both runs. These
are repeat measurements on development layouts, not fresh evidence.

Letting deal-local bounds and quick winners answer **before** consulting
the table restored much of the lost pruning. At six tricks the table now
took 1,381,208 nodes against 1,418,513 and at seven it took 5,341,035
against 5,479,075. Solver throughput ratios were 1.108 [1.071, 1.146]
at four tricks, 0.981 [0.953, 1.010] at six and 0.981 [0.957, 1.006]
at seven. All 3,072 results still matched. Building the table took 307 ms,
excluded from these ratios. Keep the table offline. The four-trick gain
does not extend reliably to the six-trick bidding fallback.

## Who volunteers when the asker expects trust?

Cross the asker's expectation with the other players' actual response.
On 384 fresh synthetic opportunities (Vraag prefix indices 480 through
863, 96 per position) compare four choices on the same actor-local
32-sweep all-action review. The first three expect each extra trick
of estimated personal contribution to multiply relative hand weight by
1, 2 (reference), or 4. All retain evidence from the existing auction.
The fourth uses the open partnership calculation. These are sensitivity
controls. No multiplier is calibrated to people.

After locking all four actions, play a Vraag on **every** board with
each of the three private response styles independently. Apply the
style only while joining this particular invitation is legal. Play
every distinct non-ask choice normally. Keep the same deal and phase
streams. No player receives another's type or hand. Subsequent choices
use private Rust A at 16 bidding and eight card sweeps. Record joins
before displacement as well as standing partnerships. Score the
chosen actions on all 384 boards and compare the estimated Vraag
value with its intervention outcome. The main diagnostic is how actual
trust changes volunteering and the asker's realized points on a fixed
invitation. Show changes for estimated contribution up to three, over
three through four and above four, without applying these descriptive
bins to bids. Pair by original deal, resampling within opening position
10,000 times. These are fixed-work comparisons, not clock benchmarks.

Use the release test executable with feature `ending-clock` and
`table::positions::double_dummy::offer::bid_dd::trust::cross` with
`--exact --ignored --nocapture --test-threads=1`. Each trust row gives
index, seed, seat, prior passes, strength proxy, three triples (points,
final contract code, ever joined) and four triples (action, predicted
Vraag points, alternate score or zero for an ask).

### What changed when private responders trusted the ask?

With the same 384 forced invitations, neutral responders joined at
some point on 83 boards, reference responders on 227 and stronger
responders on 240. The neutral-to-stronger change in the asker's
mean points was −1.98 [−2.63, −1.33]. At estimated potential up to
three, the asker's points moved from −0.57 to −3.30. Above four they
moved from +2.45 to +1.94. These averages include displacement and
decline. Compulsory asks include weak hands a selective player would
usually pass.

The neutral, reference, stronger and open expectations chose Vraag on
213, 133, 121 and 366 boards. Against reference responders, Open lost
1.47 points per opportunity relative to A [−2.12, −0.82]. Of the 235
extra asks, 127 ended partnered. On those 127 deals Open lost 563 total
versus five lost on A's alternative actions. On case 685 Open forecast
+2.29 for Vraag and lost 14. A passed and gained 20. On 674 Open gained
21 against stronger responders following displacement while A's Piccolo
lost 15. Stronger anticipation changed the result vs A by just +0.057
[−0.208, +0.333] against stronger listeners. Keep A. Test the listener's
side independently.

### First response to a selective asker

Use fresh opportunities 960 to 1343. Record whether each of the three
private askers above would ask. Then intervene with a single Vraag
and test the immediate response with each of the three private styles,
Open, and Tail. Keep every other legal bid available. Use separate root
seeds for the two seats. No selection flag, true strength or later play
is available to the responder. Play out Pass and Meegaan on each deal
as well as each distinct chosen move. Retain all displaced partnerships.
Group by which askers issued a natural invitation, keeping overlaps
paired. The unconditional invitation is a control with no hand selection.

The primary contrast is the stronger-minus-neutral listener score change
on stronger asks minus that on neutral asks, assigning zero if the
respective invitation was absent. Average over **all** deals, keeping
overlap. Report conditional seat points, signed forecast error and joins
as diagnostics. Resample whole deals within opening position as above.
Use `table::positions::double_dummy::offer::bid_dd::trust::listeners`
with the same release test options. Rows give index, seed, seat, prior
passes, strength, three source choices, Pass and Meegaan (points, final
code), then five triples (action, forecast for joining, actual points).

### Results on 384 first responses

On the invitations made voluntarily by each synthetic bidder, the
following are the first responder's points relative to Rust A per offer.
Brackets are paired 95% resampling intervals. Sources overlap.

| Asker | Offers | A joins | More trusting joins | More trusting vs A | Open vs A | Tail vs A |
|---|---:|---:|---:|---:|---:|---:|
| Neutral | 215 | 61 | 110 | −1.89 [−3.17, −0.73] | −1.27 | −0.47 |
| Reference | 144 | 43 | 71 | −1.69 [−3.25, −0.33] | −1.08 | −0.26 |
| Stronger | 126 | 37 | 66 | −1.42 [−2.72, −0.21] | −0.97 | −0.23 |

The all-deal interaction was +0.995 [+0.401, +1.633]. Why positive
when the trusting responder lost points? On 118 invitations made only
by the neutral source, extra trust lost 383 total points against the
neutral listener. On the 29 made only by the stronger source it lost
one. The other 237 deals cancel. Selectivity mostly removed opportunities
to be hurt. This is different from winning more on the remaining offers.

On reference asks the more trusting listener overpredicted the value of
joining by 2.76 points on average, against 0.90 for A. Of 244 points lost
relative to A, 54 came from 30 extra joins, 79 from two dropped joins
and 111 from 11 changes between other actions. On deal 1122 the stronger
listener bid Misérie for −21 while passing scored +10. On 1330 it passed
for +6 while A's Piccolo lost 20. Both cases had two prior passes.
Keep the entire menu in future comparisons. These are synthetic decisions
from the fixed-work experiment at `590f1f2`. Human calibration is still
open under [the separate validation design](HUMAN_VRAAG_VALIDATION.md).

### Can the evidence for a strong asker level off?

Compare the reference doubling rule with a smooth alternative on fresh
opportunities 1440 to 1823. Set x to estimated individual potential minus
13/4. The alternative relative weight is `3 / (1 + 2 × 2^(−1.5x))`.
This corresponds to an illustrative one-third chance at average potential.
Both weights equal one there and have the same local log slope. The
alternative approaches three at high potential and stays positive on
weak hands. There is no required trick split. Both tails change.

Use `trust::bounded_listeners` in the same setup with neutral, reference,
stronger and bounded listeners. The primary outcome is the paired
difference in responder points, bounded minus reference, conditional on
a voluntary reference ask. Use 10,000 whole-deal resamples within
opening position. Report the other two sources separately. Keep every
menu and all outcomes. Inspect predicted join bias, decisions involving
other bids, leave-one-out means and exposure to costly mistakes.

As a sensitivity check, give each invitation a probability proportional to
`1 / (1 + 2 × 2^(−b x))` using b = 0, 1.5 and 3. Average points under
these selection weights, normalizing within each resample. This assumes
an artificial sender whose decision depends only on private potential.
It includes a deliberately favorable model match. The real hand feature
is used only in evaluation, never supplied to a listener. Neither these
scenarios nor the voluntary bot asks represent observed human play.

### Bounded signal results

The fixed-work run at `14db4ad` completed all 384 deals. Each listener
made one choice per opportunity. All three groups below overlap.
Positive forecast errors mean the listener overestimated its own points
from joining, averaged over all offers including those it declined.

| Source | Offers | Joins A → bounded | Mean error A → bounded | Responder points vs A, 95% interval |
|---|---:|---:|---:|---:|
| Neutral | 211 | 67 → 29 | +3.28 → +2.14 | +0.53 [−0.26, +1.28] |
| Reference | 155 | 52 → 21 | +2.00 → +0.75 | +0.34 [−0.54, +1.22] |
| Stronger | 134 | 43 → 17 | +1.16 → −0.13 | +0.03 [−0.74, +0.82] |

Against the reference asker, the bounded listener gained 99 points
on 32 dropped joins. One added join tied. Seven other switches cost
46 points. For example, on deal 1651, A's Misérie earned 21 while
passing lost 10. On 1798, passing earned six while A's Piccolo lost 15.
Against the stronger source the 27 dropped joins gained just 19 points.
Giving no extra weight to strength led to only six joins on 134 stronger
asks and underpredicted joining by 2.07 points.

An exploratory check compared forecasts with the same forced-join
settlement on every offer. Root mean squared error fell from 6.56 to
6.06 on reference offers and from 6.29 to 5.99 on stronger offers.
The respective changes in mean squared error were −6.24 [−9.64, −2.92]
and −3.66 [−7.16, −0.33]. These are correlated diagnostics. Each
outcome includes one continuation and any displacement.

For artificial senders with slopes 0, 1.5 and 3, the points gaps were
+0.98 [+0.39, +1.59], +0.35 [−0.40, +1.10] and +0.24 [−0.58, +1.07].
The clear advantage on indiscriminate invitations would exaggerate the
case for a cautious policy at a selective table. Keep A. Next separate
how much the listener learns about the asker's hand from how well it
prices a partnership once the hand distribution is given. Validate the
selection model on withheld players before inferring human performance.

### Separate the evidence in Vraag from the price of Meegaan

Use `trust::signal_price` on 1,536 fresh development opportunities
1920 through 3455. This extends the first-response setup above. Three
voluntary askers each use 32 draws as before. Intervene with Vraag on
every board, including those where none asked, for an unselected control.
For each immediate listener (neutral, reference, bounded), compare
32 draws with 128 at the same fixed review effort. Verify each ordered
layout and recompute each relative weight from the neutral observation
weight. The shorter bank is the exact prefix. All menu options remain
available. Settle each distinct choice once with the same private
continuation as before, including forced Pass and Meegaan.

For each listener, forecast the asker's own potential as the weighted
mean over sampled hands. Check against the same 12-draw private feature
of the true synthetic hand only after decisions are locked. This is a
noisy proxy for hand strength. It differs from tricks actually scored.
Also compare the predicted personal value of joining against its realized
points on the forced continuation including displacement. Use the same
bank for both predictions and report effective sample size.

Primary comparison on voluntary reference offers at 128 draws is the
paired change in mean squared potential error for bounded vs reference.
Check signed errors, join squared error and responder points as diagnostics,
including adverse decisions and splits by prior Pass. Resample whole deals
within opening position 10,000 times and preserve overlapping offers.
Check whether more draws close the gaps and whether the same pattern
holds against the more selective source. A better payout estimate with
worse hand inference would suggest compensation between errors. Neither
would establish a human partner model.

The `diagnose` row has index, seed, asker, prefix length, three asker bids,
six tuples (bid, join estimate, estimated potential, effective samples)
in budget then listener order, true potential and eight (points, final
code) pairs in Pass, Meegaan and the six choices' order.

### Where does the gain come from?

All 1,536 matched deals completed at `1c0b994`. On 577 voluntary reference
offers at 128 draws, bounded vs A changed mean squared potential error
by **−0.451 [−0.586, −0.316]**. The error concerns the asker's estimated
strength feature, not actual tricks won.

| Diagnostic on those offers | Reference | Bounded |
|---|---:|---:|
| Mean error in estimated potential | +0.634 | +0.094 |
| Effective samples of 128, mean | 40.1 | 70.6 |
| Mean error in own points from joining | +1.474 | +0.220 |
| Root mean squared error in those points | 6.099 | 5.873 |
| Joins | 166 | 56 |
| Own points per offer | +0.201 | +0.858 |

The responder gained +0.657 [+0.275, +1.064] points per offer.
The change at 32 draws was +0.567 [+0.200, +0.954]. Increasing A's
draws alone reduced mean squared strength error by 0.072 [−0.047,
+0.188]. The smaller 32-draw bounded model already improved the
strength estimate substantially. With 573 more selective offers,
bounded gained +0.442 [+0.050, +0.844] at 128 draws. These sources
overlap. The observed points effects are secondary, synthetic results.

On reference offers, 110 switches from joining to passing gained
254 total points. A further 118 came from 18 switches between other
actions. On deal 2226 the listener passed for −6 instead of making
Misérie for +21. On 2684 it made Misérie for +21 instead of losing
15 at Piccolo. Of the 110 new passes, 53 ended in a standing
partnership with another player. Track both original seats.

### Whose points improve?

Post hoc mechanism check on these same frozen synthetic cases. Use
`trust::paired_seats` with `WIEZEN_SIGNAL_ROWS` set to the raw text
from the previous test (SHA-256
`9da37c8a4af6848e14e6ae38639f5218c2bd11fb71c905835c64b06079c408ec`).
Retain all 1,536 cases. Only the 300 changes in the first listener's
128-draw choice require replay. Equal choices imply exactly zero paired
differences under identical future policies and seeds. They supply no
absolute outcomes in the additional scenarios.

Compare ordinary later invitations against bounded later invitations
and cross each with eight and 32 card draws. Hold the original deal,
first two actions and all bidding budgets fixed within each branch.
Only later voluntary listeners still facing the original invitation
receive the variant. Reuse identical continuations after a join or
overcall. Require exact agreement with every original responder
score and terminal category at ordinary eight-draw play. Track
all four seat deltas separately. The original two seats can become
opponents, so their sum is descriptive only. Keep the same whole-deal
intervals. A loss to the asker alongside a gain to the responder
would flag a possible mismatch with the partnership goal. These are
counterfactual continuations on development deals, not a replication.

### When the original partners benefit

The replay at `f889b2f` recovered both terminal categories and responder
scores on all 300 disagreements. On 577 voluntary reference offers,
changing the first response from A to bounded had these effects in
points per offer. The paired intervals include unchanged decisions.

| Card draws per seat | Later listeners | Asker | First responder |
|---:|---|---:|---:|
| 8 | A | +0.66 [+0.34, +1.00] | +0.66 [+0.28, +1.06] |
| 8 | Bounded | +0.78 [+0.46, +1.13] | +0.51 [+0.14, +0.90] |
| 32 | A | +0.24 [−0.06, +0.55] | +0.30 [−0.12, +0.72] |
| 32 | Bounded | +0.30 [+0.01, +0.61] | +0.20 [−0.20, +0.61] |

Of 110 switches from Meegaan to Pass, the immediate partnership would
have stood on 95. It won 49 times with eight draws and 64 with 32.
With eight draws and ordinary later listeners, 51 switches helped both
seats, 15 hurt both, 28 moved them in opposite directions and 16 tied
at least one seat. On deal 2112 both went from −14 to +7. On 2484 both
would earn +4 together, but passing paid the responder +12 and left
the asker with −12. The 34 switches ending in other contracts after a
pass contributed 233 of the asker's 366 points gained on these switches.

As an exploratory stress test, retain reference offers with probability
`1 / (1 + 2^(2 × (c − potential)))`, setting c to give half the original
offers in expectation. Weighting fixed decisions this way increased
mean potential from 4.22 to 5.14. The responder's gain at eight draws
with A listeners shrank to +0.07 [−0.39, +0.56]. A table of selective
human bidders could differ materially from these bots.

### Isolate card-play strength by seat

Use `trust::card_effort` with the same inputs. Replay both actions on
all 300 disagreements at 128 card draws with ordinary later listeners.
Require unchanged contract categories and join flags. For every
Meegaan-to-Pass switch where Meegaan stands, hold that original
partnership fixed. Starting from eight draws each, give 32 draws to
the declaring pair only, the defenders only, the asker only and the
first responder only. Keep the same public auction and private play
streams. Compare with the recorded eight and 32 draws for everyone.
Report paired differences among standing joins separately from points
per offer. These are exploratory mechanism checks. More card draws
are a search intervention, not a model of human play.

### Which side benefited from more search?

The paired card-play check at `828bbd2` preserved all contract categories
and join flags. Of 95 standing partnerships declined by the bounded
listener on voluntary A offers, 49 made the contract at eight draws.
Changing just one side gave these results. Points are for one member of
the original partnership, relative to eight draws everywhere.

| Seats using 32 card draws | Made | Change in points, paired 95% interval |
|---|---:|---:|
| Asker | 58 | +1.05 [+0.12, +2.00] |
| First responder | 63 | +1.69 [+0.73, +2.64] |
| Both partners | 67 | +2.16 [+1.10, +3.21] |
| Both defenders | 49 | −0.16 [−1.30, +0.94] |
| Everyone | 64 | +1.32 [+0.30, +2.30] |

With 128 draws for everyone, 58 made it. On deal 2550 the partnership
went from +4 to −10 at both higher budgets. On 3342 it went from −10
to −6 to +2. Across all 577 offers the bounded listener's advantage at
128 fell to +0.18 [−0.22, +0.59] per response. The asker gained +0.34
[+0.05, +0.65]. More cautious bidding looks especially good when the
would-be partners play cheaply. This single set of card streams cannot
establish which player needs extra search most.

### Check the card streams and timing within the deal

Use `trust::play_repeats` on the same input. Keep all 254 switches from
Meegaan to Pass across the full panel, checking which 228 would have
stood. Replay those joins with three new card-search streams per deal
and unchanged auction seeds. Run the six eight/32 configurations above
(including the baseline) and two more where the partners receive
32 draws only on tricks 1–6 or only on tricks 7–13. Preserve early
settlements and include zero changes. Average repeats within deal
before resampling. The original play streams are excluded. Compare
pair-only with defender-only, the two individual roles with each
other, and early with late. These are sensitivity checks on selected
deals, not fresh population estimates or matched-time comparisons.

### Repeated private play results

At `2a49386` all 254 switches were accounted for, with 228 standing
partnerships and three new card streams per deal. On the 95 standing
reference partnerships, the success rate moved from 59.6% with eight
draws throughout to 70.2% with 32 for the partners only. The gain
was +1.33 points per partner [+0.76, +1.91]. Improving only the defenders
cost the partners 1.10 [0.45, 1.78]. Improving everyone yielded +0.35
[−0.26, +0.93]. On the 91 selective cases the corresponding point
changes were +1.47, −0.73 and +0.52. Groups overlap.

The apparent advantage for extra work on the joiner alone disappeared.
Joiner minus asker was −0.09 [−0.62, +0.44] on reference offers and
−0.29 [−0.83, +0.25] on selective offers. Early minus late was +0.25
[−0.31, +0.79] and +0.18 [−0.43, +0.77]. No clear reason to specialize
by role or phase. On 2732 the pair won +2 every time at eight but lost
6, 8 and 10 at 32 against unchanged defenders. On 3330 they went from
three losses of six to wins of 2, 3 and 2. Keep private continuations
with more than one level of partner and defender play in the evaluation.

### Can a frozen partner model interpret a selective invitation?

Use `trust::ask_profile` with the original signal-price input and hash
above. Fit the existing smoothed invitation likelihood ratio separately
for zero, one, two and three preceding public passes. Fit on 384 prior
opportunities per position, using only private potential and whether
neutral and selective synthetic bidders asked. Apply the selective to
neutral ratio on top of ordinary bid evidence. This approximates a
specific change in bidder behavior. The ordinary evidence model need
not match neutral play exactly.

Use fresh indices 3840 through 4991. Compare neutral, reference, bounded
and fitted listeners on identical 128-draw banks with the full legal
menu. Nobody receives the new sender's identity. Play distinct choices,
Pass and Meegaan with ordinary later listeners and 32 card draws.
Primary diagnostic is fitted minus bounded mean squared potential
error on voluntary selective offers. Check voluntary A and neutral
sources for transfer, plus unselected controls. Keep the two seat
scores, join errors, effective samples and prior pass splits. Use
10,000 paired whole-deal resamples within position. Keep the profile
frozen. A benefit on its training style alone cannot establish
compatibility with unfamiliar human partners.

This borrows the fixed partner premise of [Lockhart et al.](https://arxiv.org/abs/2011.14124)
and the distinction between hidden cards and uncertain strategy in
[Bayes’ Bluff](https://arxiv.org/abs/1207.1411). The previous play
sensitivity checks vary continuation policies externally. [Pluribus](https://noambrown.com/papers/19-Science-Superhuman_Supp.pdf)
also gives players a choice of continuation inside search, constrained
by their own information. That stronger operation is still untested here.

### What a Vraag meant to the next seat

The frozen profile check at `e1decd3` completed all 1,152 fresh deals.
On the 375 selective offers the fitted listener had **higher** mean
squared error than bounded trust. The difference was +0.075 tricks²
[+0.003, +0.146] for personal strength and +1.269 points² [+0.342, +2.201]
for joining. It joined 21 times against 45 for bounded trust. Relative
to bounded trust it gained 0.171 points per offer [−0.065, +0.419] for
the responder and cost the asker 0.251 [0.028, 0.489]. On 4246 it passed
instead of bidding Piccolo and missed +15. On 4943 passing instead of
joining improved its result from −10 to +8. Keep the fitted listener
experimental.

**Personal potential assumes a partner.** The estimator counts only
the asker's tricks over 12 hypothetical partnerships, four with each
other seat. Partners are assigned regardless of willingness to join.
A player can help the pair take eight by yielding a trick. The personal
estimate therefore cannot by itself grade the bid.

For a separate descriptive check we retained only voluntary invitations
by Private rollouts. Earlier passes came from private play. Opportunities
were balanced by opening position before selection. Each bidder compared
all legal choices using 32 samples per action. The next seat had 128
samples. We forced that seat to join on the same board, allowed later
raises and played out each standing contract with private observations.
The responder estimate averages the same personal measure over the
possible asker hands weighted by the responder. No seat saw the other
players' actual cards during its decision.

| Deals and card samples | Voluntary asks | Personal estimate | Responder estimate | Overcalled | Pair made eight | Where responder would join |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,536 development, 8 | 577 | 4.22 | 4.86 | 86 | 232/491 (47.3%) | 88/142 (62.0%) |
| 1,152 fresh, 32 | 414 | 4.08 | 4.87 | 65 | 163/349 (46.7%) | 69/106 (65.1%) |

In the fresh set the next player would join on 127 offers, of which
21 were overcalled. On the 106 standing contracts each partner averaged
−0.56 points. Making eight pays +2 each and taking seven costs 6.
Across all 127, joining instead of passing cost the responder 1.72
points on average [0.51, 2.95] in 10,000 paired resamples within
position. Keep this comparison separate from the asker's alternatives.
Among 257 offers where that seat preferred Pass, 42 were overcalled
after a forced join and the pair made 86 of 215 (40.0%).

The panels use different deals, so differences between rows cannot
isolate the effect of more card samples. These synthetic checks do
not estimate human norms. In future comparisons report the pair's
success, overcalls and both players' points. To judge Vraag itself,
also play the best legal alternative on the same deal, chosen before
seeing the outcome, with voluntary responses on both paths.

### Does the lookup still help when comparing every legal card?

**Sampled double dummy** chooses a single card on the average of exact
points over possible deals. Precompute the two-trick table once before the
offline card panels. Share it across the uniform, weighted and corrected
solvers on four-trick joined Vraag roots only. Preserve the same outer
sampler, candidate groups, rank proofs and physical plays. Keep the table
out of bidding and private search. The decision to use it at four tricks
is provisional. The earlier speed check solved one entire position, while
the card player evaluates every representative and shares its local cache.

Run the ignored release test `fast::endings::action_cost` with
`ending-clock`. For each of three through six tricks generate 4,096 new
synthetic positions with multiple groups, balanced by turn. Use each
known layout purely to time the two exact algorithms. Require identical
values for **every** representative. Alternate order by 64-position
block and report warm throughput ratios with paired block intervals.
Report setup separately. This cannot measure strength or include the
cost of generating and weighting a player's possible layouts.

## Reading a voluntary rank without splitting the search

In the earlier high vs low comparison, a partner followed with a different
physical card in 552/2,220 leads, 124/706 follows, 39/283 plays when void
with trump available and 82/555 discards. Denominators require the partner
to have a turn left. In 569 cases only the partner remained, removing the
possibility of an intervening reply. In 89 of these the partner changed
cards, including 42 changes of suit. An opponent still had a turn in 4,728
of all 7,099 cases. The archive records partner responses only. This is
sensitivity to a physical play, not evidence that anyone read a convention.

[Bridge defenders signal count](https://intobridge.com/blog/lias-carding-explained/)
even with dummy visible. [Policy based inference in Skat](https://ieee-cog.org/2019/papers/paper_123.pdf)
suggests evaluating the observed choice under each hypothetical hand.
Test a narrow, deliberately imperfect version. The convention concerns the
number of cards of the suit held **immediately before** this play.

* **Random rank** chooses uniformly within the selected group.
* **High on even** plays the highest member on even length and lowest on
  odd length with probability 3/4. Otherwise it chooses uniformly.
* **High on odd** reverses the preference with the same noise.

In the ignored Rust test `decisions::rank_signal::rank_reading`, assign
4,096 scripted joined Vraag deals from 0xec13000000000000. Rotate partner
offset, four to six tricks remaining and first through third play of the
trick. The next seat can be a partner or opponent. A fourth card would
end the trick and change who leads. Record skipped deals. Keep singletons,
forced decisions and ties. Choose the group once with 32 private draws.
Average over **all** its physical members with the three probabilities
above. Keep the existing public-winner exceptions.

The next player sees one physical card. On up to 128 distinct possible
layouts from that seat, add the card back to the sender's hypothetical
hand and reconstruct the legal group as it was before play. Compare
sampled double dummy with rank ignored, high on even and high on odd.
Multiply each layout's weight by the assumed probability of that rank
divided by its chance under uniform choice within the reconstructed group.
A singleton has ratio one. The receiver never learns the actual group,
sender type or hand. This isolates an adjustment relative to random
carding. It omits the probability of choosing the group itself, so treat
calibration as an empirical question.

The primary comparison is the change in mean squared error for the
probability of even length when the sender and listener both use high on
even, relative to ignoring rank. Retain all reached cases. Also report
reversed and random senders, partner versus opponent and contexts, choice
changes and paired receiver points. Settle different choices with the same
fresh private eight-draw continuation streams. Identical choices contribute
zero to the difference without replay. Report only differences. Use 10,000
paired resamples by deal with seed 20261230. A system that helps both sides
read cards can leak information. This experiment assesses the immediate
reader, leaving full-table, repeated and human signalling for separate tests.

### Lookup and signalling results

At `fc87edf` the solver gave identical values for every card on 4,096
layouts per depth, including partial tricks. Warm throughput ratios
with the two-trick lookup relative to ordinary search were 1.174
[1.106, 1.245] at three tricks and 1.164 [1.119, 1.211] at four.
At five and six they were 1.018 [0.985, 1.053] and 0.967 [0.916, 1.004].
Setup took 333 ms. Keep it available for repeated short searches.
There is no clear case for always probing deeper.

Of 4,096 assigned signalling deals, 3,391 reached a decision. Reading
high as even when sent that way cut parity error by 0.01133
[0.00827, 0.01445]. It changed 0.66% of actions and gained 0.0010
points [−0.0010, +0.0033]. Both partners and opponents read more
accurately. On deal index 891 one such lead changed the opponent's
choice from 18 to 36 and reduced that reader's score from +8 to +6.
Assuming high means even raised error by 0.01370 [0.01076, 0.01659]
with random senders and 0.03875 [0.03514, 0.04240] with the reverse
convention. Keep the convention out of default advice.

### Should the asker have chosen Vraag?

Replay the 1,152 profile opportunities as a development diagnostic.
Use the same 32-sample full-menu Private rollouts search. Verify all
opening choices against the profile archive. Only on the 414 voluntary
asks, compare Vraag with the highest ranked remaining bid from that
same search. Fix both choices before playing out the deal. Every later
player acts freely using 16 auction samples or 32 card samples with
paired streams by public turn. Nobody sees another player's hand.

Primary measure is the difference in the asker's points across all
414 offers against ordinary private replies, including redeals and
overcalls. Compare bounded and neutral interpretations at every live
Meegaan opportunity on both paths as sensitivities. Report actual
partner offsets and joint success separately. Keep the original deals
paired in 10,000 resamples within opening position using seed 20261230.
A single continuation per choice cannot certify an individual bid.
The conditional comparison also leaves missed invitations unresolved.

### What happened when the bot chose Vraag?

On the 414 selected hands the search predicted a mean **+1.470** point
advantage for Vraag. Playing both choices through gave **−0.766** points
per offer against standard responders (95% interval −1.488 to −0.065).
Asking did better 171 times, tied 92 and did worse 151. Deal 4184
illustrates the downside. The player chose Vraag over Pass by 0.31
expected points. Asking scored −12 in a standing partnership, while
passing scored +21 against another contract. One outcome cannot tell us
which prediction was better for this particular hand.

| Standard responders | Offers | Vraag minus next choice | 95% interval |
|---|---:|---:|---:|
| Opening bidder | 97 | −3.031 | −4.732 to −1.351 |
| After one or more passes | 317 | −0.073 | −0.861 to +0.691 |

Partners made eight or more tricks in 128 of 210 standing partnerships.
Another 25 joins were displaced. There were 116 other overcalls, 12
alone games and 51 redeals. On the alternative path a passer can later
join someone else's Vraag. The readback corrected its check for that
case and separated the test harness prefix from the first record.
All 1,152 choices matched the original panel without rerunning the games.

The same overall contrast was −0.010 (−0.703 to +0.676) with bounded trust
and +1.430 (+0.795 to +2.082) with the extra signal disabled. Both paths
can encounter the changed responders. Selection on the highest search
estimate can also exaggerate its advantage. These comparisons do not
identify a single cause or measure how a human would respond.

### Learning to read an auction

[Lockhart et al.](https://arxiv.org/pdf/2011.14124#page=5) estimate how
likely each player was to have taken their observed actions under a
proposed deal. Their bridge experiments also test an agent with a fixed
partner separately from a pair trained together. In Wiezen the partnership
itself depends on the auction. The first experiment tests the inference
step alone.

The Rust test `ranges::choice::choice_likelihood` reads the existing
`WIEZEN_RANGE_INPUT` development archive. Fit a regularized multinomial
choice model on three groups of 102 deals and test on the fourth, rotating
through all groups. All four rotations of each deal stay together.
Normalize over the actual legal bids. Use bid identity, contract family,
opening position and the acting hand's strength, length and shape.
For each of 64 legal allocations multiply the probabilities of earlier
actions by other seats. Replay own actions only to update the public
state. No player labels, extra Vraag multiplier or required trick counts.
This is a small approximation using public context at each step. It
does not learn an arbitrary history-dependent strategy.

Across 6,859 unforced bot decisions without declarations, adding private
hand features reduced held-out bid log loss from 1.022 to 0.911 nats.
All four groups improved. Score the same 1,117 observer views on 331
deals as the earlier comparison. All legal-only losses matched exactly.
Average within deal, then across deals. Intervals use 10,000 paired
whole-deal resamples by group with the fits fixed.

| Mean squared high-card point error per other seat | Legal only | Current | Current without extra Vraag signal | Learned choices |
|---|---:|---:|---:|---:|
| All histories | 13.192 | 13.129 | 12.465 | 11.967 |
| Vraag open | 12.558 | 14.048 | 12.456 | 12.459 |
| Passes only | 12.859 | 12.871 | 12.871 | 12.832 |
| Piccolo | 14.552 | 12.166 | 12.166 | 10.069 |
| Abondance (25 deals) | 14.857 | 14.466 | 14.466 | 15.937 |
| Misérie | 16.044 | 14.136 | 14.136 | 11.482 |

The overall strength difference versus current was −1.162 (−1.557 to
−0.765). With Vraag open it was −1.589 (−2.149 to −1.014), but the
difference versus simply removing the signal was +0.003 (−0.207 to
+0.215). Across the other histories on 308 deals, the learned model
reduced that error by 0.929 (0.504 to 1.342) in a follow-up check.
Overall individual card ownership loss was 0.67780 versus
0.69249 current and 0.67706 legal only. The difference versus legal only
was +0.00074 (−0.00020 to +0.00173). The earlier allocation classifier
did better at card ownership (0.67613) and worse at strength (12.446).
Dividing log likelihood by the square root of the number of observations
gave 0.67628 and 12.088, respectively, in a sensitivity check.

This is evidence about bot choices. High-card points are an imperfect
proxy for partnership tricks. For a human-facing bidder, validate the
same choice probabilities on independent voluntary bids including passes.
Test both the asker's expectation of responses and the prospective
partner's decision using joint wins and seat points against fixed players.
Keep the simple removal control, all nonjoins and displaced contracts.

### Joint invitation search

[Joint Policy Search, section 5](https://arxiv.org/pdf/2008.06495#page=5)
changes several information sets together and recomputes how often later
decisions are reached. Here the possible partners can also end up as
opponents, so the common-payoff guarantees for pure cooperation do not
apply. This is a restricted two-decision adaptation. Fit one policy
pair across many deals. No individual deal gets its own fitted policy.

* Use one position with Vraag legal on each synthetic deal, balanced by
  zero, one, two or three earlier voluntary passes from the ordinary
  player. The next seat is assigned before seeing either action. Compute
  the action prices from each actor's own hand and public observations,
  including the first reply even when the opener would prefer something
  else. A hidden redraw must leave both private decisions unchanged.
* The archived menu fit is used only to estimate Pass versus overcalling
  conditional on not asking. Drop Vraag from both the labels and menus,
  and exclude all response positions. For a hypothetical prior actor
  with private partnered potential t, the initial probability q of
  asking is sigmoid((t − 5) / 0.6). An observed pass gets probability
  (1 − q) times its conditional probability. Multiply across previous
  actions by other seats. The ordinary extra signal is disabled in this
  search, including simulated replies. Keep this starting belief fixed
  over this first policy update.
* Each actor compares the target bid with the best other legal action.
  The probability of choosing the target is sigmoid((t − center −
  per_pass × earlier_passes) / 0.6 + price × point_gap). The initial
  centers are 5 for Vraag and 3 for Meegaan. These are private estimates
  with a hypothetical partner. The game pays for the actual combined
  tricks. Try center shifts −0.5, 0, +0.5, per-pass shifts −0.125, 0,
  +0.125 and price weights 0.125, 0.25, 0.5. Start at the middle values.
  All scale choices are exploratory. No observed ask or join is a target
  label for these two policies.
* Cache full native continuations for declining to ask, asking and
  joining, and asking with a different reply. Retain the reference's
  alternative if it differs. With ask probability a and conditional
  join probability r, integrate the three branches with weights
  1 − a, ar and a(1 − r). Subsequent actors have ordinary full choice,
  including further joins, raises, reopening and refusal. Fixed effort
  is 16 auction samples and 8 card samples with common streams by turn.
  Count displaced partnerships in points. A first-pair win requires
  that pair's contract to stand and succeed.
* Score each role equally across two settings. Half its value comes
  from the joint profile and half from playing with a fixed counterpart
  drawn equally from the initial center and ±0.5. Search all 729 pairs.
  Maximize the sum subject to neither role losing on this training
  objective versus the starting pair. Compare with tuning each role
  separately against an unchanged counterpart, then pairing the two.
* Train on prefix indices 8192–8383. Freeze before testing 12288–12479.
  The primary contrasts are the held-out objective per role against
  the start and independent tuning. Also switch one seat at a time
  against the unchanged reference, which is absent from the objective.
  Report 10,000 paired whole-deal resamples within opening position,
  seed 20261230. Count non-asks, non-joins and displaced contracts.
  Keep all comparisons exploratory. The fixed styles are hypotheses,
  and a proxy cannot establish human compatibility.

Use the same 408-board archive as the auction reader, SHA-256
`497d1f82d1ad90699396d6dd68bcd41b921e074db4d46c186a9e64e3ff733910`.
Run the following with its path in WIEZEN_RANGE_INPUT.

```sh
uv run --no-sync cargo test --locked --release --manifest-path rust/Cargo.toml \
  --features ending-clock table::positions::double_dummy::offer::bid_dd::joint::joint_policy \
  -- --exact --ignored --nocapture --test-threads=1
```

This experiment belongs to the auction comparison only. Retire the
test module and conditional reader after the transfer decision. No
app, neural training or saved-game path uses these changes.

#### First comparison and frozen replication

The tested revision was `1b43d75`. On 192 fresh hands the joint policy
asked 13.0% of the time versus 21.0% for the starting pair and 40.6%
for the reference. Mean estimated personal strength conditional on
asking was 5.61, 5.24 and 4.06, respectively. These are averages of
noisy private estimates, not actual tricks won. On the mixed objective
the joint policy changed potential asker and responder points by −0.056
and +0.059 versus the start and +0.014 and −0.016 versus independent
tuning. All four 95% intervals included zero.

Changing just the potential asker against the reference gained 1.159
points per opportunity (0.398 to 1.984). Changing just the responder
lost 0.543 (−1.042 to −0.067). The latter joined on 60.3% of the
reference offers versus 30.8% originally. With the jointly trained
asker held fixed the same responder switch gave +0.044 (−0.121 to
+0.263). Dropping deal 12406 alone moved that estimate to −0.040.
The report checker counted the textual row tag twice at first. The
corrected check verified 70 numeric fields on every held-out row
without rerunning play.

For a separate replication use the same command with
`WIEZEN_JOINT_REPLICATE=1`. Freeze the joint asker at (5.5, +0.125,
0.25), separate asker at (5.5, +0.125, 0.125) and both learned
responders at (2.5, −0.125, 0.125). The fields are center, shift per
earlier pass and point weight. The centers hit the grid edges. They
are not estimates of optimal human thresholds. Keep the same nuisance
fit on the same historical archive. Skip the grid search. Evaluate
new indices 16384–17151 only, 192 per opening position. Repeat the
original contrasts. Also compare responder replacement with each of
the standard, initial and jointly trained askers fixed across both
sides. Report results separately from the original 192.

#### Can we avoid relying on a cooperative partner?

Use the first 192 held-out deals now as development data. Keep the 768
replication deals out of policy selection. No new gameplay is needed.
The existing ten profiles contain a complete three-by-three comparison
of current (0), initial (1) and jointly trained (2) players. Independent
tuning is the remaining profile. The standalone Rust reader indexes those
settlements without choosing actions from the actual layout.

Choose one pair for opening and one for any preceding passes. For each
seat, compute its own replacement gain against each of the three possible
counterparts. Reject a pair if any mean falls below −0.05 points per
opportunity. This train-only constraint is not a guarantee. Rank
survivors by the sum of own replacement gains, giving half weight to
the selected pairing and half to the fixed styles equally. Never tell
a bidder which counterpart it faces. Measure each unilateral change
against current play and the actual joint score change for each seat.
Include ties and unaccepted offers. Neither seat is a guaranteed ally.

```sh
rustc --edition 2021 --test experiments/joint_selection.rs -o "$OUT/check"
"$OUT/check"
rustc --edition 2021 experiments/joint_selection.rs -o "$OUT/select"
"$OUT/select" "$FIRST" > "$OUT/frozen"
"$OUT/select" "$FIRST" "$REPLICATION" > "$OUT/test"
```

The selection from the first output (SHA-256 `957e0df9aefe450659863db1505fc4ff9f64bb0b7729299d56a06e4d1c3a650f`)
was [2, 0] on opening and [1, 0] after passes. Both use the current
first response. Freeze these before reading replication payoffs.
This follow-up was proposed during collection and is exploratory.

#### Replication on 768 new opportunities

On revision `944b0c5` (output SHA-256
`21ab671130b0e6f43cad06cd6b1eb82b940c0b5f9901ccfb55dc6c6c182ab7a3`),
joint training versus separate tuning changed the two role scores by
+0.011 [−0.004, +0.028] and +0.003 [−0.007, +0.012]. Neither comparison
distinguished the methods. The evidence concerns the bids they chose.

| One change against the current players | Mean seat points gained per opportunity | 95% paired interval |
| --- | ---: | ---: |
| Jointly trained asker | +0.438 | +0.045 to +0.843 |
| Initial asker | +0.417 | +0.043 to +0.805 |
| Opening and later fallback from `d8fbbf3` | +0.434 | +0.057 to +0.825 |
| Jointly trained responder | −0.525 | −0.837 to −0.200 |

The trained asker asked on 12.1% of opportunities with mean estimated
strength 5.47 versus 40.5% and 4.05 for the current player. In an
exploratory breakdown, reducing Vraag on current asks contributed
+0.304, introducing it elsewhere +0.036 and changing other bids +0.098.
To reproduce, hold the responder fixed. Recover the slope of seat
points against ask probability from the initial and trained asker
records per deal. They share the same alternative. Multiply the slope
by the probability change from the reference, separately on current
asks and non-asks. The remainder is the alternative change. Reconstructed
endpoints were integral and asking matched existing scores on current asks.

With current askers the new responder joined 62.2% versus 25.4% of
invitations. Standing first pairs made 56.5% versus 71.0%. The same
responder replacement earned +0.010 [−0.092, +0.110] with trained
askers. Deal 16391 cost that responder 29.97 expected points with
a current asker. Removing any one deal left the mean loss at least 0.486.
The next candidate is the selective asker with unchanged replies.
Check time budgets and play across different partner styles before
adoption. These bot continuations do not measure human play.

### Is the solver better when playing second to a trick?

The earlier 384-position subgroup suggested +0.146 points at 20 ms.
Check a fresh set before generalizing. Reuse the release-only
`ending-clock` extension from the equal-time panel. In an isolated
directory with one Rayon thread, run `m.solver_match(panel="second")`
then `m.solver_match(panel="second", longer=True)`. The ordinary wheel
has no such entry point.

Take the first 864 eligible scripted joined Vraag positions beginning
at seed 0xebfc000000000000. Cycle through four, five and six tricks left
and all three partner offsets. Require a second player with at least two
distinct options after the same legal card grouping. Use the same positions
and keys at 20 and 100 ms. Alternate who goes first within each
depth and offset and reverse the order for the longer test. Build the
two-trick table once per process before play, as in the earlier panel.
Only four-trick probes use it.

Both methods receive only the acting hand and public observations.
The current search plays out each possible deal with private players.
The solver plays optimally on each sampled deal and chooses one action
across those deals. Execute each distinct recommendation on the original
layout, then use ordinary eight-sample private play to settle. Include
ties, missed decisions with the first legal representative and overruns.
The primary outcome is the solver's mean seat point change at 100 ms.
Report the 20 ms replication and paired change separately. Use 10,000
paired deal resamples within depth and partner offset, seed 20261230.
Report action changes, gains, losses and adverse cases. A lower bound
below −0.05 points leaves material harm unresolved. A scripted auction
and one decision cannot by themselves justify changing all reference
play. A promising result needs natural auctions, other positions and
checks on the production time budgets.

#### Second-hand result

On `579c2e1`, both methods chose a card on all 864 positions at both
clocks. The solver saw many more layouts. Its earlier apparent gain
did not replicate clearly.

| ms | Median samples, current / solver | Different cards | Better / worse settlement for solver | Mean points gained (95%) |
| ---: | ---: | ---: | ---: | ---: |
| 20 | 20 / 463 | 311 | 51 / 48 | +0.038 (−0.046, +0.127) |
| 100 | 95 / 1732 | 282 | 37 / 39 | +0.025 (−0.054, +0.108) |

The paired change was −0.013 (−0.100, +0.074). At 100 ms neither
method ran late. At 20 ms both ran late once on the same board.
External load crossed the starting guard in 1/9 and 3/36 readings
during the runs. Interpret counts as shared-machine measurements.
On seed 17004466293044150773 the partner was void with trumps
available. At 100 ms the solver lost six where private play won four.
On 17004466293044150452 a defender gained ten following suit.

Comparing across clocks after the fact, the 20 ms solver gained
0.017 (−0.065, +0.101) versus 100 ms private play. Increasing solver
time changed only 32 choices and 14 settlements, seven gains and
seven losses. The practical loss boundary remains inside the primary
interval. Keep private play and test whether cheap solver estimates
can screen out easy cases without losing the close decisions.

Exploratory cross-play on the same 768 opportunities held the next
bidder fixed. Switching the current asker to the trained one gained
+0.582 [+0.212, +0.958] with the initial responder, +0.762 [+0.384,
+1.147] with the trained responder, and +0.438 [+0.045, +0.843] with
current replies. The trained and initial askers were within 0.04
points of each other under each style. The three comparisons reuse
deals and are not independent replications.

### Does selective asking survive a clock?

Run `joint::selective_clock` in the same isolated release test binary
as `joint_policy`, using the same offline training input. Use 128 new
opportunities, indices 20480–20607. Each of the four opening positions
gets 32 trials. Prepare ordinary private prefixes and lock all choices
before scoring. Run the two methods sequentially at 250 ms each,
alternating order within opening position. Time hand estimation,
reading prior passes, full menu search and the invitation probabilities
together. The pre-trained prior is loaded once. The reference keeps its
usual shortlisting. The challenger estimates every alternative because
the trained rule needs a common comparison with Vraag. The initial
rule uses that same search. Fall back to Pass on incomplete decisions.

Play out each different branch once with the same private continuations
as before. Integrate the choice probabilities for both frozen rules.
Report all deals, errors, late calls and mean seat points relative to
the current player. The primary comparison is trained versus current.
Use 10,000 paired whole-deal resamples by position with seed 20261230.
A lower 95% bound below −0.05 leaves material harm open. This short
screen cannot establish human compatibility or transfer to long clocks.

At revision `8895fe7`, all 128 paired calls completed on time. Current,
initial and trained asked on 26.6%, 15.3% and 9.1% respectively.
Trained versus current earned −0.126 [−1.042, +0.861] per opportunity.
Current Misérie won 21 on case 96 where the challenger mostly passed,
but lost 21 on case 46 where the challenger mostly played Piccolo for
+15. The previously described decomposition gave +0.062 from changed
Vraag rates and −0.188 from other choices, where just seven changed
settlements determined that term. This is too uncertain to adopt.

### Isolate the asker's decision

The next standalone test replaces the above timed driver, reproducible
at its pin. Run `joint::ask_filter` at 250 ms on indices 22528–23039,
128 per opening position. Use exactly one ordinary timed search with
its normal shortlist, collecting the bid prices without switching to
review mode. Retain the current bid unless it is Vraag. Only then
estimate personal strength and apply the same two probability curves
to the actual score margin over the highest ranked alternative.
The working clock includes this extra computation. No prior fitting,
asker types, changed responder behaviour or alternative search.
This measures an isolated component of the learned bidding policy.

Lock both probabilities and choices before scoring. Reuse non-asks as
exact ties and play out both branches for each ask. Keep incomplete
choices as passes. Count late decisions and any change in their rate.
Use all 512 opportunities for trained minus current as primary, initial
minus current as secondary. Resample as above. Keep −0.05 as the
practical loss boundary. Check sensitivity to individual deals,
earlier passes and stronger versus weaker estimates descriptively.

#### One-search result

On `6c4c5a0`, 130 of 512 searches preferred Vraag. All 382 other
choices stayed identical. Among the 130, the runner-up earned more
46 times, less 61 times and tied 23 times. On the shared machine
the extra calculation averaged 11 microseconds per opportunity.
One unchanged non-ask was late in both versions. None missed.

| Policy | Ask | Estimated strength on asks | Made / standing pairs | Change per opportunity (95%) |
| --- | ---: | ---: | ---: | ---: |
| Current | 25.4% | 4.26 | 44 / 61 | — |
| Initial filter | 9.1% | 5.34 | 20.7 / 24.8 | +0.053 (−0.151, +0.257) |
| Trained filter | 5.8% | 5.64 | 13.9 / 16.2 | +0.032 (−0.204, +0.266) |

Fractional counts integrate over the bid probabilities. The trained
filter raised conditional success from 72% to 86%, but gave up about
30 made partnerships while avoiding about 15 failed ones. On the
39 standing partnerships where the asker estimated under five tricks,
25 succeeded. A personal estimate is a poor substitute for whether
the team can make eight. In case 272 the challenger almost always
preferred Piccolo for −15 over a neutral Vraag exit. In case 325
it usually passed for +5 instead of losing ten after an overcall.

Keep the reference. At equal time the current player already asked
less often than on the earlier fixed-sample panel. Both population
and effort changed, so the difference cannot be attributed to time
alone. The next comparison should reprice the joint outcome with
selective volunteers, retaining compatible weaker hands. Test both
players against several fixed partner behaviours. Count missed wins
as well as failures avoided, and keep human validation separate.
The report reader stripped a test harness prefix before the first
record. All 512 ordered choices and scores or ties were checked
against the original output without regenerating games.

### Can two small solver samples identify safe shortcuts?

Use `solver_match(panel="consensus")` with the experimental extension
on 24,576 new scripted joined Vraag boards from 0xebfd000000000000,
with the fixed-search seat, depth and partner schedule above. Use
seven workers across independent boards. The previously stopped panel
remains excluded. This development check tests a new decision rule.

Split the first 32 distinct compatible layouts into consecutive groups
of 16. Use their pooled solver choice only when both groups prefer it
strictly to every alternative. Otherwise use the ordinary 32-sweep
private choice, including when fewer than 32 layouts exist. Freeze
the indicator before sampling any more layouts. Keep the 256-layout
solver as a separate comparator. Each eligible fixed-search row ends
in the indicator. Only the acting hand and public observations inform
any of the choices. Replay and settle each different action once.

Primary outcome is hybrid minus private seat points per eligible deal,
including ties. Use 10,000 paired whole-deal resamples with seed
20261231. Report the 95% interval, triggers, changed moves, outcomes
and adverse examples. Also compare both solver budgets to private play
and count when the larger solver reverses an accepted recommendation.
A lower bound above −0.05 and at least 25% coverage justify a separate
equal-clock test. Stop otherwise. This experiment runs the controls
on every eligible board and cannot measure elapsed savings.

On `8de97fd`, 14,510 decisions were eligible. The shortcut took
6,211 (42.8%), changed 1,448 moves, gained points on 333 and lost
points on 248. Average gain was +0.0258 [+0.0108, +0.0409] per
eligible decision and +0.0152 across all assignments. Using the
solver throughout gained +0.0321 [+0.0072, +0.0571] with 32
and +0.0407 [+0.0165, +0.0652] with up to 256 layouts.
The larger solver reversed 204 accepted choices. On deal
17004747768020878873 both solver budgets lost three points on
defense where the private choice earned ten. On 17004747768020874973
both gained 15 over private play. Both screening gates passed.

### Does the shortcut buy time without sacrificing points?

Use `solver_match(panel="shortcut")` with one thread and the normal
warm table. Start at 0xebfe000000000000. Use the first 2,592 eligible
positions on new scripted partnerships, cycling through four to six
tricks left, every position within a trick, and three partner offsets.
Use the paired decision protocol above with 100 ms per method and the
same private continuation. Spend at most the initial 25 ms allowance
trying to complete the two groups. On ties, disagreement or incomplete
coverage, use ordinary private search with the original start time.
Column seven flags acceptance. Keep all misses and late choices.

Require a lower 95% bound above −0.05 points per eligible decision and
at least 15% lower observed mean decision time before checking natural
auctions. Use 10,000 paired resamples within the 36 cells, seed 20270101.
Record changes, adverse cases and incomplete decisions. Retain the
reference until validated in representative games.

## Joint bidding and private endgames

On 2,592 scripted partnership decisions with four to six tricks remaining
(`b7973d7`), spending up to 25 ms checking agreement between two batches
of 16 layouts brought average latency from 89.77 to 52.63 ms. The two
batches agreed in 1,091 cases. Across all decisions 204 moves changed,
53 scored better and 43 worse. Mean seat score changed by −0.0135
(95% paired interval −0.0490 to +0.0212). A defender void with trump on
board 17005029242997572972 fell from +8 to −2. The shared computer had
four high-load readings in 94 checks. This warrants testing in real
auction continuations. It does not show a strength gain.

The ignored Rust test `joint::extended_joint` expands the original
192-case fit to 4,096 and then 32,768 independent reached opportunities.
Each fit is frozen before scoring a separate block of 2,048 and 8,192
new opportunities respectively. Each block balances zero to three
preceding passes. No tuning on either test block. Hold the full menu,
16 auction draws and eight private card draws fixed. Compare the old
player, previous trained asker, first checkpoint, current joint fit and
separate fit. Cross each with the old next player, three fixed joining
styles and the newly fitted responder. Integrate their random choices
on the same legal branches, including unchanged deals.

Also change only the asker's own late card play in standing partnerships.
Use the four-trick table and 32 distinct compatible layouts. Both halves
must strictly agree, otherwise keep private play. Measure the incremental
seat points on every test deal, including zero effects. This fixed-work
test cannot establish a wall-clock advantage. The primary comparisons
are the original trained asker versus the old player, extra training
versus the original fit, and adding the solver to the longer fit. Average
equally over the four frozen partner types, resample whole deals by
position and show each partner separately. Report both players' actual
points. Fitted responders are exploratory. Use independent matched clocks
before promoting a new combination.

### Confirmatory result and independent clocks

On the separate 8,192 deals, the 32,768 and 4,096 fits selected the
same asker. They doubled the coefficient on the gap to the alternative
from 0.25 to 0.5 and dropped the explicit pass-count penalty. Earlier
passes still change which hands are probable. Across the four frozen
partner types, this gained 0.0223 asker points per opportunity over
the deployed fit (simultaneous 95% interval +0.0099 to +0.0348).
Adding the solver gained 0.0061 more (+0.0005 to +0.0118). Each style
gained on average. The next seat before the solver scored 0.0085 less
(ordinary interval −0.0211 to +0.0041). The solver hurt on 553 boards,
including −5.67 on 86131. Joint versus separate fitting remained
unresolved (−0.0022, ordinary interval −0.0071 to +0.0028). No grounds
to assume still more training on this same grid will help.

For the next check use the ignored Rust test `joint::clock_match::frozen_clocks`.
Use 1,024 unseen indices starting at 98,304, balanced by number of
earlier passes. Both askers use one identical 250 ms full-menu evaluation.
Keep the previous four fixed next-player styles and compare actual terminal
points on the same deals. In standing partnerships the asker alone gets
100 ms per eligible late play. Alternate which method plays first within
each position. Spend up to a quarter of that budget checking two disjoint
groups of 16 distinct layouts sampled without replacement. Use the private
fallback within the original deadline. Other players keep fixed work.
Track late calls and total time separately. Stop on missing decisions.
The primary comparison is longer training with the solver against the
deployed bidder with private play. Also isolate each component, show
next-seat deltas and adverse hands, and use the same paired intervals as
above. Do not select by whether a join, branch change or score change
happened. This comparison concerns one seat changing in synthetic play.

### Equal-time result and independent replication

On 1,024 unseen opportunities, longer training and the solver together
changed the asker's score by −0.0005 points per opportunity (paired 95%
interval −0.0267 to +0.0245). The longer fit alone gained 0.0107
(−0.0130 to +0.0336). Adding the solver cost 0.0112 (−0.0254 to
+0.0002). These are ordinary intervals. All three still include zero
after adjusting for the three comparisons. The next seat gained 0.0021
(−0.0343 to +0.0397) with both changes.

The bidder gained a little on average against each simulated style,
while the solver lost a little against each. On deal 99,191 after three
passes, the bidder gained 0.53 but the solver lost 4.42. Removing the
two largest solver losses shrank its mean cost to 0.0038. Keep every
deal in the primary result. The solver accepted 1,706 of 4,460 calls.
Mean time per eligible card fell from 84.5 to 50.9 ms across the
branches reached. External load exceeded the quiet thresholds in 78 of
287 samples, so this is a descriptive cost comparison. One bid and one
card in each arm ran late. Excluding affected deals left the combined
estimate at −0.0005.

Keep the reference unchanged. Repeat the same three comparisons with
`joint::clock_match::replicate_clocks` on 4,096 fresh opportunities
starting at 106,496. Use the same frozen fits, partners, time limits,
order balance and paired analysis with 20,000 position-stratified
resamples (seed 202612312). Report these separately from the original
1,024. Score only the complete panel. Four times the data should roughly
halve the interval widths if the variability stays similar.

## Full clocks and the effect of luck on a card decision

Compare three ways of choosing **one move** on joined Vraag. Keep the
decision private. Only the evaluator can inspect the original synthetic
deal after the choices are locked.

- **Private search** uses the ordinary full-rollout player on this
  research branch. The branch predates later live bidding work.
- **Double dummy** samples legal layouts without replacement and solves
  each for all retained moves with both sides seeing all cards. Use the
  full decision budget until every layout is covered. This gives a
  perfect-information value for each sample. It cannot certify optimal
  play with hidden cards.
- **Hybrid** adds an estimate of the difference between private rollout
  and perfect play on every fourth sample starting with the first. After
  exhaustive coverage, spend remaining time on fresh private rollouts.
  Combine the corrected estimate and these extra samples in proportion
  to their private check counts.

Use release tests with the ending-clock feature. Run the following
ignored functions individually with --exact --ignored --nocapture
--test-threads=1 under table::positions::double_dummy. Give the two
timed stages one Rayon thread on an otherwise quiet host. Keep the
normal budget safety margin and reject interrupted panels.

1. Run clock::panel::full_budget::positions over 4,096 fresh synthetic
   deals starting at 0xec17000000000000. Use unforced auctions with
   16 sweeps and four-sweep card play. Keep case and done records in
   order including every ineligible deal. For three to seven tricks
   remaining take the first 192 positions per depth, rounded down to
   complete blocks of six, minimum 24. One qualifying turn per deal
   per depth, starting at an assigned seat offset. Recheck each replay.
2. Run fast::endings::cache_cost on 4,096 separate scripted layouts per
   depth. Compare the 128 KiB rank cache to a 2 KiB cache checking
   every rank mask on collisions. Require equal scores. Alternate order
   over 64 blocks of 64. Use 20,000 paired resamples of 32 adjacent
   block pairs in depth order (NumPy default_rng seed 202612314).
   Set a depth's bit in WIEZEN_CACHE (five bits, shortest first) only
   if the 99% lower interval endpoint for original time divided by
   compact time exceeds one. Both use a warm ending table at four tricks.
   Keep the original throughout if over 5% of load samples exceed 25%
   for one external process or 60% total.
3. Set WIEZEN_CASES to the filtered record file. Run
   clock::panel::full_budget::clocks at 100 and 1,000 ms on every
   position and 10,000 ms on the first 24 per depth. Balance all six
   method orders. Include late calls, agreements and failures to choose
   (use first retained card). Report draws, distinct layouts, private
   checks, time and full coverage. Apply the same load rule to qualify
   timing evidence.
4. Lock the complete comparison output as WIEZEN_LOCKED. Run
   clock::panel::full_budget::rescore. Match on deal, depth and clock.
   The primary measure is the acting seat's change in IWWA points
   against private search on the original deal with common eight-sweep
   private continuation play. Show win, tie and loss counts, plus the
   mean when dropping each single deal in turn. As in bridge matchpoints,
   award a win one and a tie half for a separate frequency comparison.
   Never change the game payout.

Repeat disputed choices with eight fresh continuation seeds on that
deal. Then separately average over up to 32 distinct compatible layouts
with common continuation seeds. These draws respect hard information
but omit soft bidding and card signals. They may include the original
layout. This tests sensitivity to hidden cards under that assumption.
A shared move has exactly zero difference in all three analyses.

Average **once per original decision**, including agreements. Use
10,000 paired deal resamples per depth and clock (seed 202612315, clocks
then depths ascending) for descriptive 95% intervals. No independent
replicates from repeated play on the same board. Record worst swings.
Validate a proposed switch on fresh auctions before any change to play.
