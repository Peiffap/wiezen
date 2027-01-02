# Hidden hands after a selective auction

Offline only. Generate 4,096 full games with the deployed selective bidder
and private continuations at 16/4 sweeps. No assigned contracts, earlier
opportunistic table, old likelihood arrays or human data. Keep the first
2,048 deals for fitting and the rest for evaluation, including redeals
in the denominator when reporting coverage.

Fit log frequency ratios for rank and trump status in the original bidder's
hand versus a random hand with the same public turn. Separate bids that
stood from displaced bids, and passes before, during and after an offer.
Include a separate decision to play alone. A played card gives soft
evidence against remaining alternatives the player often prefers. Estimate
the preference from voluntary selections versus uniform legal choices in
training, by side, contract family and lead, follow or discard. Preserve
known ownership, open hands, exchanges and voids as hard constraints.
Ignore the observer's own actions in likelihoods. Forced observations with
no competing remaining card contribute no relative evidence.

This is a smoothed rank approximation. It does not reconstruct the exact
probability of a whole auction. At play, alternatives are scored only on
cards still held. Known cards and their owners are constant across legal
layouts. On 128 identical private layouts at each prefix compare uniform,
auction only, and auction plus prior plays. Score hidden card ownership
with raw multiclass Brier loss, squared error of remaining high card
points and effective sample count. Exclude fully resolved positions from
loss statistics. Average within deal before computing paired intervals.

Run the ignored release tests (feature rl) table::selective::traces then
table::selective::forecasts with SELECTIVE_DEALS set to the same fresh
path. Rows start with the index and contain only synthetic action IDs.
Forecasts print held-out index, contract family, target, cards played,
hidden count, then three triples in the order above. These predictions
alone cannot establish strength. Test decisions by paired replay separately.

## Joined Vraag decisions by remaining tricks

Use the same held-out natural joined games for all arms. Take the first
48 distinct deals (or all when fewer are eligible) with two or more retained moves at 13, 11, 9, 7, 5,
4 and 3 tricks left. Include the opening lead, then rotate the offset
within each trick. Run one second per method on every case. Balance the six orders of the three players. The
deployed player is the control. Both candidates get exactly the same fit
from the same selective table. They calculate their weights from the
public prefix and the actor's view. The private search keeps future seats
private. The solver draws without replacement and plays perfectly inside
each sample. When it cannot finish even one layout, use a short weighted
private choice charged inside the same clock. A fallback is not a solve.

The test-only solver retains the rank contraction, partition proofs, quick
tricks, move ordering, relative hand keys and two-trick lookup from
`ce6e648`. Only the four-trick entry depth activates the lookup. To save
allocation and reuse proofs it now retains the bound table for one decision.
Trump, teams and contract are fixed. Clear the hand-dependent rank encodings
on every new layout. Match the complete relative position and leader.
On a hit with different physical cards, prohibit any pruning derived from
the previous layout's physical winner masks. See [Haglund and Hein](https://privat.bahnhof.se/wb758135/bridge/Alg-dds_x.pdf)
for bridge techniques. No bridge engine or foreign rules are used.

Run table::selective::compare::clocks on one quiet worker. Pass
SELECTIVE_DEALS and a new SELECTIVE_CHOICES file. After checking all
up to 336 rows against the replayed panel, run table::selective::compare::judge with the same inputs.
The judge uses the shared paired private evaluation on a new sample and
reports weighted and unweighted points. The judge uses the simpler rank and auction prior. The uniform result
is important because the judge and challengers share the auction fit. Show each method's paired gains against the deployed player and
the direct solver minus weighted private difference, including ties,
failures to solve, sample counts and uncertainty by deal. No switch from
one favourable depth cell or on the strength of a sampling speedup alone.
These experiments stay out of the app until a decision is documented.

## Reading legal choices

Use the same 2,048 training games and 2,048 evaluation games above. The
ignored Rust test `table::selective::signals::signals` learns how often
a legal rank group is selected from the groups actually available. A
conditional logit model distinguishes leads, follows and off-suit plays,
declaring and defending sides, and individual and other objectives. The
features describe rank, trump, live top cards, length, extremes, winning
the trick, the cheapest winner, overtaking one's side and grouped ranks.
Within the chosen group the training player selects a rank uniformly.
A single legal card has probability one.

At each public prefix reconstruct the earlier choices backwards. For each
other player start with their proposed hand, put back only cards already
seen and rebuild the legal alternatives at that turn. Use the square root
of the product of observed choice probabilities with the auction prior.
Never condition on the true menu, a future card or the observer's own
choices. Score previous and new methods on exactly the same sampled
hands. Separate the effects of choosing uniformly among legal cards,
choosing uniformly among groups, and learning preferences among groups.
Require the earlier forecast columns to reproduce exactly. This is a
prediction diagnostic on simulated play at the training search budget.

## Sending a signal

Run `table::selective::signals::messages::messages` on those paths. At
each nonterminal grouped choice in a joined Vraag replay every physical
rank within the chosen group. Compare ordinary random execution with a
hypothetical sender favouring the highest member on three or more cards
in the suit before playing and the lowest otherwise. Use that preference
80% of the time and random choice the rest. No historical signal or
agreement is presumed. Restore ordinary play for the next comparison.

Each of the three other seats draws 128 compatible layouts from its own
view immediately after the play. A reader can agree with, ignore or
reverse the convention for this card. Include samples where the sender
had only one option. Average the squared error for predicting three or
more cards over all ranks with the sender's probabilities. Average
within each original deal before summarising. Keep the two opponents
together. Test a mistaken reader facing a random sender too. These
effects are conditional on opportunities to communicate. Learning
something about length is different from earning points for the team.

### Development results, 31 December

On 1,452 held-out deals with hidden cards, the mean ownership loss was
0.61005 after the auction alone, 0.60755 with uniformly chosen legal
cards, 0.60372 with uniformly chosen groups and 0.60052 with learned
choices. The learned preferences contributed −0.00320 ± 0.00055 beyond
grouping. Effective samples fell from 112.6 for the earlier simple rank
model to 90.8 of 128. In the 236 joined Vraag games the new model beat
simple ranks by 0.00919 ± 0.00202. Half-widths are approximate 95%
paired intervals across deals. The improvement includes learning how
a bot groups cards. Human transfer is unknown.

On 3,282 grouped plays in those 236 games, matching the simulated
length signal instead of ignoring it reduced length loss by
0.01523 ± 0.00130 for the partner and 0.01551 ± 0.00106 per opponent.
The paired difference was +0.00028 ± 0.00141. Assuming the signal when
the actual player chose randomly increased the partner's error by
0.00752 ± 0.00104. Keep random execution and test the learned reader
separately. No point gain follows from these prediction results alone.


### Matched one-second comparison

Before starting any clocks we selected the learned legal choice model
above for both challengers. This is exploratory since the choice used
ownership forecasts on the same evaluation panel. Both methods build
weights inside the decision budget. Only the public action history and
fixed coefficients are prepared ahead. A public frame has no private
hands. Reconstruct the menu using the proposed holding of each past
actor, omitting the observer. The private challenger retains the
inexpensive rank approximation during its own hypothetical replies.
The solver plays the sampled layout with all hands visible internally.
Actual unseen hands are unavailable to both players. No ten-second cases
are scheduled, and no experimental mode is added to the app.

### A king played while the ace is still unseen

Run `table::selective::signals::messages::cover::winners` on the same
selective paths. For joined Vraag, consider a lead or an overtaking
follow with exactly one higher card of that suit still out. Separate
positions with an opponent yet to play. Count ranks in the current trick
as seen. Include players with no choice. A higher card in the same hand
protects against a higher follow, but the trick can still be trumped.

For the actual paths, record who had the higher card when the lower
one took the lead and whether it held up. Only attach later replies
to the card actually played. Never feed them back into the forecast.

For the immediate inference test, hold the selected group fixed and
vary the physical rank just this once. Compare random choice with
an 80% preference for the lowest or highest member, random otherwise.
For example, from exactly A and K in the same group, K has probability
0.50, 0.90 or 0.10 respectively. From K alone it has probability one
conditional on that group. The reader also accounts for the probability
of choosing the group. It reconstructs the group in each proposed hand
and applies the same half-strength likelihood as for earlier actions.

Weight each possible showing by its probability under the sender.
Estimate separately whether the sender holds the missing rank and
whether either player on that side holds it. Exclude observers who
hold it themselves from the reported error. Use paired differences
in squared error with approximate 95% margins clustered by deal.
This measures what observers learn before seeing the next play.
It cannot establish how a human would interpret the card or whether
choosing a particular rank increases the partnership's score.

In 141 simulated deals there were 184 actual kings taking the lead
with an opponent still to play and the ace unseen. Among 147 where the
partner lacked the ace, the player showing the king had it 48 times
(32.7% ± 8.4 percentage points). After the king won and the ace stayed
out, that was 47 of 95 (49.5% ± 10.9). These are different conditional
samples. In the 57 cases where the partner was next and an opponent
last, the immediate rate was 22 of 57. The last player held it 19 times
and the opening leader 16 times. No restriction on ability to
trump was applied.

Among 128 opponent observations originally behind the king without
the ace, after it won with the ace unseen the king player's side had
the ace 93 times, split 55 with the player and 38 with their partner.
Counts are per observer, so both opponents can contribute. In the
hypothetical low-rank experiment, the matching reader changed immediate
ace-location loss by +0.0014 ± 0.0051 for the partner and −0.0062 ±
0.0058 per opponent yet to act, against the uniform-rank reader on
the same king plays. These exploratory results do not support adopting
a compulsory low-card signal. Learning when a player chooses to risk
a winner rather than duck is a separate question.

### Stress test for reading the previous plays

Run `table::selective::signals::transfer::styles` on the same saved
synthetic paths. Pick one decision per test deal, the first with two
distinct options after at least `12 + index % 24` plays. Replay the
prefix with its original physical ranks and with everyone consistently
showing either the lowest or the highest member of the chosen group.
Carry the swapped ranks forward. Check the actor, voids and trick counts
after every step. This changes rank habits, not the underlying choice of
suit or the decision to overtake.

Compare ownership forecasts with 128 identical samples per perspective.
Also price actual decisions with 16 fixed private sweeps. The two
challengers have identical simulated replies. One uses bids alone at
the root, the other also reconstructs earlier legal choices. Include
the deployed control. Only after all choices have been recorded for
that view, finish each distinct option using paired eight-sweep private
continuations on the original simulated deal. Equal decisions count as
zero. Report settlement changes by deal and keep forecast calibration
separate. These hands have appeared in earlier diagnostics. They can
identify regressions but cannot independently justify deployment.

Of 2,048 simulated test deals, 1,344 reached an eligible decision. The
three rows below reuse the same deals. Each difference compares reading
past legal choices with using the auction alone at the current decision.
Lower ownership loss and higher acting-seat points are better. Intervals
are approximate paired 95% intervals by deal.

| Earlier rank choices | Ownership loss change | Changed moves | Points per deal |
|---|---:|---:|---:|
| Original | −0.0104 [−0.0118, −0.0090] | 219 | −0.086 [−0.298, +0.127] |
| Lowest equivalent | −0.0081 [−0.0094, −0.0068] | 181 | +0.083 [−0.098, +0.263] |
| Highest equivalent | −0.0114 [−0.0128, −0.0100] | 222 | +0.060 [−0.144, +0.263] |

On original histories, ownership loss fell from 0.6129 to 0.6025. The
effective sample size fell from 114.7 to 82.5 out of 128. Of the 219
changed moves, 52 earned more, 48 earned less and 119 settled equally.
One open Misérie (test index 1551) cost 84 points relative to reading
only the bids. Omitting that deal gives −0.023 points per deal. The
difference against deployed play was −0.039 [−0.360, +0.283].

Keep the reader experimental. A single realised continuation can be
lucky. Test the changed moves on additional compatible hands with
common continuations and retain all equal actions in the denominator.
The rank variants test robustness to what others show. They do not
establish which card a human partner would understand.

### Double-dummy proof cost on joined Vraag

The updated search settles a forced last trick directly, skips calls with
an already decided target and uses the running winner to order replies.
Both versions use rank contraction, partition proofs and the same small
endgame table. This changes neither the cards sampled nor their weights.

Against the solver at `0e3520d`, two synthetic panels matched every
root move score (112,130 and 111,931 comparisons). Each used 24 positions
at each of 4, 5, 7, 9 and 11 tricks left, including partial tricks. For
each depth, sample 1,024, 512, 64, 6 and 1 legal layouts per position
respectively. Reuse a search cache across the layouts of one position.
Run old, new, new, old and reverse that order on alternating positions.
Include cache allocation and prepare the endgame table before timing.

The first panel used 4.8% fewer recursive calls. On the second panel,
the old and new solvers used 31.19 and 26.80 seconds of thread CPU time
in aggregate (14.1% less). This total depends heavily on the deepest
positions. All 24 positions per depth used less CPU time at 5, 7, 9 and
11 tricks, versus 16 of 24 at four tricks. Background load exceeded
the elapsed-time limit on the first run and its repeat. The CPU
diagnostic does not establish a wall-clock gain or more samples in a
live decision. Existing one-second decisions predate this change.

## Private play to six tricks, lookup at two

This offline Rust player keeps one compatible layout fixed per sample.
It scores each legal card group on that same layout. Before the last six
tricks, each simulated player chooses from their own hand and public
history. At 24 cards left, double dummy takes over for the rest of that
sample. A move already inside the final six tricks goes directly to the
solver. The root player averages the scores across layouts, weighted by
the fitted auction and play evidence. Only the solver sees all four
sampled hands. No player receives the real hidden hands.

### How large a table?

Precompute the last two full tricks once. Rotate the leader, remove rank
gaps and sort interchangeable suits, keeping trump distinct. The 56 suit
shapes and 2,520 owner sequences give 141,120 slots. Store trick totals
for each possible team and lone player. For Piccolo and both Miséries,
store the two winners by live declarer objectives. Each actor maximises
their own total settlement, breaking ties by the other seats' payouts
in clockwise order. This is one convention for resolving indifference.

The arrays use about 3.32 MiB. Construction took 384 ms on this run,
outside the decision clocks. With the same indexing, three tricks would
need 136 × 369,600 = 50,265,600 slots before storing outcome variants.
Instead we tested sorting equivalent suits on demand at three tricks.

- Exhaustive legal play agreed on 1,440 endings at one to three tricks,
  including partial tricks. We checked all legal first cards.
- On 6,640 constructed positions across all ten contract families at two
  through six tricks, all three settings gave identical seat payouts.
  Across two passes, recursive calls fell from 3,837,826 without the
  table to 1,435,088 with it (62.6% fewer). Extra three-trick symmetry
  gave 1,429,946 calls, another 0.36%. Keep the two-trick table.
- These counts measure work in the solver. They do not predict the
  strength of decisions made from incomplete information.

### One-second decision screen

Use the held-out selective games above. Work backwards by deal number,
taking one eligible move per deal, up to three in each contract and
depth. Natural positions must offer at least two distinct card groups.
Keep six constructed Solo and Solo Slim examples separate. Some natural
deals have appeared in earlier analyses. This is an exploratory screen.

Rotate the order of the deployed player, the informed private player
and the hybrid. Give each a second per decision. The hybrid includes a
50 ms private fallback and samples without replacement. Both informed
players use the same fitted evidence. They differ in sample allocation
as well as continuation. Lock choices before scoring. Compare on 32 new
paired layouts per disagreement using simpler auction and rank weights
and eight-sweep private continuations. Count agreements as zero. Check
uniform weighting and the original synthetic deal separately.

To reproduce, use the release test binary with feature `rl`. Run
`table::selective::solver::verify::tables` and then the ignored tests
`table::selective::compare::hybrid::choose` and
`table::selective::compare::hybrid::settle` in order. Set
`SELECTIVE_DEALS` to the archive above. Use one test thread, one Rayon
thread for choosing and a fresh working directory for the choices file.

There were nine naturally reached positions per family in eight families,
one per synthetic deal. All three players completed all 72 decisions
without fallback. The six constructed examples exercised the two Solo
families and do not enter any estimate. Differences are expected points
for the acting seat, including ties. Intervals are approximate paired
95% intervals by deal. The contract mix is balanced deliberately.

| Tricks left | Median draws private / hybrid | Hybrid minus informed private | Better / tied / worse |
|---|---:|---:|---:|
| 8 | 129 / 239 | −0.113 [−0.411, +0.185] | 6 / 13 / 5 |
| 6 | 392 / 3,888 | −0.050 [−0.297, +0.197] | 6 / 13 / 5 |
| 4 | 1,808 / 2,388 | −0.317 [−0.619, −0.015] | 0 / 18 / 6 |
| All | | −0.160 [−0.324, +0.003] | 12 / 44 / 16 |

At four tricks the hybrid can exhaust all legal layouts, while private
sampling can repeat them. Background load exceeded the quiet threshold
on 11 of 42 readings, so these counts do not establish throughput.
Against deployment the hybrid scored −0.130 [−0.289, +0.029]. Informed
private play scored +0.030 [−0.082, +0.142] against deployment.

The hybrid and informed private player disagreed on 29 cards. With
uniform judging their difference was −0.139. On the original synthetic
deals it was +0.222 [−0.667, +1.112]. The largest expected loss was
Misérie 1941 (♥9 versus ♦6, −3.30). The largest gain was Piccolo 2019
(♦9 versus ♣K, +1.65). Dropping any one deal leaves the primary mean
between −0.186 and −0.116. The depth breakdowns are exploratory.

### Four-trick follow-up

Rechecked the six disagreements after seeing the results, using a
separate instrumented copy. All six had enumerated their complete
support. Scoring every card group both with and without the two-trick
table gave identical results on all 75,790 comparisons across 24,785
layouts. Then take 512 fresh uniform draws per position, weight them
with the hybrid's own evidence and play out both choices with the same
eight-sweep private players. This changes both the sample and the
weighting relative to the primary screen. Keep the results separate.

| Deal | Family | Exact layouts | Hybrid advantage under perfect play | Under private play |
|---|---|---:|---:|---:|
| 2020 | Troel | 1,875 | +0.003 | −0.024 |
| 2012 | Piccolo | 4,675 | +0.016 | −0.525 |
| 2009 | Piccolo | 14,700 | +0.142 | −0.101 |
| 1971 | Misérie | 1,260 | +0.178 | +0.246 |
| 1962 | Joined Vraag | 2,100 | +0.045 | +0.031 |
| 1941 | Misérie | 175 | 0.000 | −3.711 |

Two of the six initial losses reversed. In 1941 the defender's ♥9 and
♦6 tied on every layout with perfect information. The hybrid took the
first tied card in its enumeration. Under private play the moves left
very different chances for the other players to make mistakes. Changing
the weights cannot resolve a tie that holds on every layout.

In a second diagnostic, nine of 24 four-trick decisions had another
card that tied the hybrid choice on every layout. Across all 24 we
enumerated 212,855 layouts. On those nine decisions we ran 32 fresh
50 ms private backups each. Accept the backup only inside the exact
tie. In 1941 the tied cards were ♥9, ♣9 and ♦6. The backup picked ♦6
32 times. These repeats measure consistency on one deal, not strength
on 32 deals. Reusing the backup for exact ties merits a fresh test.
Neither diagnostic changed the choices in the one-second comparison.

### Opening throughput under frozen partnership bidding

Compare the existing solver with two isolated alternatives, compressed rank
keys using BMI2 and a proof that a leader can cash winners across suits when
no other hand has a trump. Reuse 58 synthetic Vraag settlements from the
terminal-label panel, with both bids and contracts fixed. Rotate solver order
and use one second per layout. Time an eight-sweep private continuation on
each same layout. Use the existing portable keys for the cross-suit arm.

All exact arms solved 30 of 58 positions. They returned identical payouts on
common completions. Compressed keys left the search tree unchanged and gave
a matched speed ratio of 0.998 [0.957, 1.032]. Cross-suit proofs gave
1.011 [0.979, 1.043] on common completions, with no added solved positions.
Exact throughput was about 0.83 completions per second. The cheap private
continuation finished all layouts at about 3.9 per second.

The exact score with the same private fallback lowered mean absolute
offer-versus-alternative error from 4.594 to 4.469 against two deeper private
replays. The paired change was −0.125 [−0.646, +0.292] points. The existing
solver and both alternatives produced the same scored sample. Keep the
existing engine for the opening decision. This reused speed panel has
frozen bidder behaviour. Human partnership calibration and paired payoffs
remain the checks for a change to Vraag or Meegaan.

### Ranking bids before pricing both exactly

Replay the two frozen auction paths for each Vraag or Meegaan
opportunity. Give both paths a shared one-second clock. For a monotone
contract, convert each proved trick range to a seat payout range using
the normal settlement table. Compare the ranges after each proof.
Record when they establish a preferred bid or exact tie, then continue
the same search toward exact prices. If a proof times out, retain the
last completed bounds. Redeals have a fixed value of zero. The test
skips branches with multiple independent declarers.

| Decision | Supported pairs | Strict preference | Exact tie | Both payouts exact |
| --- | ---: | ---: | ---: | ---: |
| Vraag | 21 of 24 | 17 | 1 | 9 |
| Meegaan | 23 of 24 | 12 | 5 | 12 |
| All | 44 of 48 | 29 | 6 | 21 |

Stopping at the first certificate would have used 14.89 seconds and
253.0 million nodes on the same search traces. Continuing toward two
exact prices used 29.67 seconds and 492.4 million nodes. Fourteen resolved
rankings still lacked exact prices at the deadline. The median payout-gap
interval at the first strict preference was 14 points wide. The bounds
contained all 39 comparable archived scores.

This tests one layout per opportunity under perfect information and
fixed auction responses. A hidden-hand bidder needs a fresh paired bank
with shared auction-aware weights, sampled responses and confidence
intervals across deals. Judge the bid choices at equal time with an
independent private continuation. Keep payout estimate error as its own
metric.

Reproduce on the frozen terminal-label bank with
`table::selective::solver::terminal_ranking::matched_rankings` in the
release Rust test executable with the `rl` feature, `--ignored`
and one Rayon worker. Set `WIEZEN_TERMINAL_INPUT` to `branches.in`,
`WIEZEN_RANK_MILLIS` to 1000 and `WIEZEN_RANK_PAIRS` to the two
branch IDs per row derived from the opportunity log.

```sh
awk '$1 == "op" {print $2 "-" $3 "-" 53+$2, $2 "-" $3 "-" $6}' freeze.log > pairs.in
```

### Equal-time bidding with bounded solver prices

Take 48 distinct natural auction prefixes from the final quarter of the
synthetic bank. Keep six Vraag opportunities per opening position and
eight Meegaan opportunities per responder offset. Both contenders use
the deployed asker and joiner, auction likelihoods, sample seeds,
private auction replies, screening and confirmation. Each gets one
second per decision on a single worker. Run both against the same
public auction and acting hand.

The candidate changes the payout estimate on sampled auctions ending
in partnered or lone Vraag. It spends up to 4,096 proof nodes on the
opening, asking for the contract target first. If it has an interval,
the one-trick perfect-information player advances to six remaining
tricks. The solver then uses the two-trick lookup with up to 16,384
proof nodes. On an unfinished tail the one-trick player finishes the
sample. The final estimate respects the proved opening interval.
No compatible deal is rejected for being hard to solve.

Lock the bids before assessing them. On the two chosen actions, run
independent banks of 32 auction-weighted proposals at eight inner
sweeps each, using private auctions and private card play. Use mean
seat points as the primary endpoint and paired intervals by role and
position. Retain agreements. For payout accuracy, compare both
contenders' forecasts on the same chosen actions to the private
bank means. Report available samples and effective samples separately.

Run `table::selective::bid_clock::compare` with release Rust tests,
`rl`, `--ignored`, `--nocapture` and `RAYON_NUM_THREADS=1`.
Set `SELECTIVE_DEALS` to the sealed synthetic games and
`WIEZEN_BID_PREFIXES` to a new file.

The reference completed 3,901 weighted layouts and the candidate 4,391
at 983.1 and 983.8 ms per decision on average. Median effective sample
counts rose from 12.5 to 18.7 on Meegaan and from 70.8 to 72.5 on Vraag.
Of 3,609 completed solver prices, 186 opening ranges tightened and none
became exact. The opening probes used 76% of the recorded solver nodes.
The six-trick solve completed 3,599 times.

The candidate agreed on all 24 Vraag decisions and 23 of 24 Meegaan
decisions. Its only change was passing over a standing Vraag that the
reference joined. Both arms still priced joining above passing. The
candidate's smaller estimated gap changed the fitted joiner's choice
on the shared seed. The two private banks both favored joining. Averaged
over the full panel, the candidate gained −0.061 expected seat points
per decision with a paired interval of [−0.183, 0]. The one changed
decision accounts for the entire difference.

Separately, mean absolute payout error on the common set of chosen
bids was 0.819 points for reference and 1.047 for the candidate.
Keep the reference auction continuation. This screen found more
completed layouts with weaker point forecasts and only one bid change.

### Reserve opening proofs for near-target prices

On a disjoint panel of 48 held-out auction prefixes, compare the live
reference, the always-probe solver and a solver that prices the six-trick
tail first. Give all three one second per decision, with each order of
the three methods used eight times. The new solver attempts the
4,096-node opening proof only when the tail estimate is at the contract
target or one trick below it. On those layouts, ask only whether the
target is attainable. Carry the completed make/set bound into the
price. Both solver arms use the same earlier trick policy, exact tail
search and lookup table.

Use the same two independent private banks of 32 deals per position
for all three chosen bids. Report the paired seat-point difference
first and forecast error on the common set of bids separately. Count
how often an opening proof actually changes the estimate as well as
how often it produces a bound.

Run `table::selective::bid_clock::order_opening_proofs` with the same
release test settings and the same sealed synthetic games as the
previous comparison. Provide a fresh `WIEZEN_BID_PREFIXES`.

| Arm | Completed layouts | Median effective count | Solver nodes | Absolute payout error |
| --- | ---: | ---: | ---: | ---: |
| Reference | 3,875 | 38.2 | | 1.238 |
| Always probe | 4,405 | 39.5 | 19.04M | 1.157 |
| Near-target probe | 4,426 | 43.3 | 8.79M | 1.183 |

Mean search time was 983.6 to 983.9 ms across arms. Near-target saved
54% of solver nodes and attempted 989 opening proofs across 3,467
prices, compared with 3,485 proofs across 3,485 prices. Each arm
changed three tail estimates with its completed opening bounds.
Always probe solved one opening outright.

The near-target solver gained 0.206 expected seat points
[−0.047, +0.549] per decision against the reference and lost 0.030
[−0.086, 0.000] against always probe. The gain against the reference
came from Meegaan opportunities. One 7.52-point pass-versus-join
decision accounts for 76% of the net gain. The two independent private
banks gave overall gains of 0.157 and 0.256 against the reference.
This result and the earlier one-second panel leave reference promotion
open. Retain the cheaper solver variant for further offline testing.

### Removing work outside the exact solver

Six sampled near-target clock windows put 3,050 of 4,667 active stack
samples in private card continuations, 1,465 in auction replies, 72 in
history weighting and 51 in exact proofs. The windows included four
Vraag and two Meegaan decisions.

Compare the live reference, the previous hybrid and an otherwise
identical hybrid with two shortcuts. Private auction replies can stop
pricing an option that cannot catch the incumbent. In sampled
Abondance, Solo and Solo Slim play, consecutive highest trumps in one
hand must win separate tricks. If those guaranteed tricks settle the
contract, return its exact payout without simulating further cards.

Use 96 held-out positions disjoint from both previous bid comparisons,
with 48 Vraag and 48 Meegaan opportunities. At eight fixed sweeps per
position both hybrids returned identical bids, forecasts and sample
counts. Private tree visits went from 79.88M to 69.72M, a 12.7% reduction.
The payout certificate skipped 523,256 subsequent cards across
12,140 sampled contracts.

At one second per bid, the reference, previous hybrid and optimized
hybrid completed 8,120, 8,796 and 8,295 layouts respectively. Median
effective sample counts were 31.0, 37.5 and 38.1. The optimized hybrid
used approximately 263,000 private tree visits per completed layout,
against 240,500 for the previous hybrid. These are aggregate costs
including unfinished sweeps. Diagnose the budget allocation separately.

Two independent private banks of 32 deals per position evaluated the
chosen bids. The optimized hybrid gained 0.134 points per position
against the reference [−0.043, +0.355] and 0.057 against the previous
hybrid [−0.073, +0.228]. Mean absolute payout errors on the common set
of chosen bids were 1.089, 1.092 and 0.990 points, respectively.

Run `table::selective::bid_clock::optimize_private_work` using the
previous release settings and give `WIEZEN_PRIOR_PREFIXES` the two
earlier prefix files as a colon-separated path list.

On 24 stratified positions from that panel, repeat the two hybrids with
fresh search seeds. Compare adaptive effort with four private sweeps for
screening and eight for confirmation where confirmation is reached.
Give every arm one second. The optimized hybrid's adaptive effort rose
from 14.41 to 18.00 per completed layout, and completed layouts fell
from 2,256 to 2,136. With inner effort held steady, the same optimization
raised completed layouts from 5,480 to 6,367, or 16.2%
[14.8%, 17.5%] on paired role-stratified resamples. Median effective
sample counts rose from 95.2 to 111.1. This timing check reused positions
and measured throughput. Run `table::selective::bid_clock::reply_effort`
with the same release settings and earlier prefix exclusions.

On 96 further held-out auction prefixes, compare the live reference
with the optimized hybrid under adaptive and fixed inner effort.
All arms get one second. The two hybrids share the same auction
conventions and settlement machinery, with four inner sweeps in
screening and eight in confirmation for the fixed arm. Use two new
banks of 64 layouts at eight private inner sweeps. Grade the chosen
bids in expected seat points and report payout error separately.

Run `table::selective::bid_clock::prioritize_layouts` with
`WIEZEN_PRIOR_PREFIXES` listing all three earlier prefix files.

| Arm | Completed layouts | Median effective count | Mean absolute payout error |
| --- | ---: | ---: | ---: |
| Reference | 6,843 | 33.7 | 1.604 |
| Adaptive hybrid | 8,589 | 34.6 | 1.417 |
| Fixed-effort hybrid | 21,452 | 91.9 | 1.132 |

Fixed effort completed 2.50 times as many layouts as the adaptive
hybrid. In the first 66 positions that ratio was 2.53 and in the last
30 it was 2.45. The host's speed limit read 95% before the job, 68%
midway and 58% at exit. Use the paired clock comparison for relative
throughput under these conditions.

Against the reference, the fixed-effort hybrid gained 0.280 expected
seat points [−0.104, +0.731] per decision and changed 15 of 96 bids.
It gained 0.042 [−0.132, +0.231] against the adaptive hybrid. Against
the reference, the estimate was −0.131 for Vraag and +0.691 for
Meegaan. Keep the existing reference based on the paired choice
results. The fixed budget earns more weighted layouts and gives
closer payout forecasts against the private judge.

### One weighted deal per solve

The full solver player should sample compatible complete deals using
the acting hand and evidence from the auction and cards already played.
On each sampled deal, evaluate all legal plays on the same layout
with no private redraws on subsequent card turns. Apply the same rule
to card play after a simulated auction. Simulated bids still need a
model of how each participant acts on their own hand and public history.
Use completed, paired layout values for the choice and count incomplete
solves and any approximate fallback separately.

In the earlier one-second direct solver screen on joined Vraag, the
median number of completed exact layouts was zero at the lead, 12
with 11 tricks left, 284 with nine and 2,882 with seven. Informed
private play completed 87, 114, 208 and 339 respectively. At the
opening the solver needed its private fallback on 36 of 48 positions.
This identifies where solver speed still constrains the one-layout
approach. Evaluate bid and card quality independently of throughput.

### Double dummy from the first trick across all contracts

Compare the private reference with two fixed-layout solvers on the
same set of legal card groups, at one second per decision. Sample
compatible hands without replacement and weight each layout using
the public auction and previously observed card choices. For each
layout, use the same hands for every candidate move and continuation.

Each solver first tries an exact full-position comparison with a
12,288-node cap per layout. If it cannot price the whole menu exactly,
apply the same one-trick perfect-information policy to every move
until six tricks remain. Then use an exact solver with a 4,096-node
cap per tail. Finish a capped tail with the one-trick policy. Keep
these layouts in the weighted comparison and count them separately
from full exact solves. Neither solver redraws during play.

Test consecutive highest trumps as a lower bound for their owner's
side. In independent games, order replies toward the outcome of the
last live contract, and stop proving that branch once its payout is
known. Validate identical completed payouts on exhaustive short
positions and matched 250,000-node checks.

Use four first-trick positions, two from tricks two and three, and
two with eight tricks remaining per contract family. The Solo and
Solo Slim cases are constructed legality and throughput checks.
Grade differing choices on 32 fresh layouts with the private player.
Report weighted and uniform seat-point gaps for the natural deals.

On the 32 natural first-trick positions, the median layout counts were
86.5 for private play, 785.5 for the previous solver and 844 for the
optimized solver. The median exact counts for the two solvers were
7 and 11. The optimized solver completed zero exact layouts on 13
positions. The fixed-node check solved the same 7 of 32 first-trick
layouts in both versions. Completed payouts agreed.

The largest exact gain was an Abondance with eight tricks remaining.
The same fixed-layout comparison took 82,994 nodes before the change
and 72 after it. In the timed comparison this position accounted
for 53,958 of the 54,534 added exact layouts on natural deals. The
chosen card remained the same in all three arms on that position.

Against private play, the optimized solver scored −0.147 expected
seat points [−0.531, +0.238] per natural position and −0.311 on the
first-trick subset. Against the previous solver it scored +0.018
[−0.027, +0.069] across natural positions. Keep the private reference.
The constructed Solo positions establish solver coverage, with shared
actor views and controlled strong hands. They remain outside the
natural strength estimate.

Run `table::selective::compare::opening::compare` with release Rust
tests, `rl`, `--ignored`, `--nocapture` and one Rayon worker. Use
`SELECTIVE_DEALS` for the sealed synthetic game bank and
`WIEZEN_OPENING_PRIOR` for the whitespace-separated indices of
earlier held-out card decisions.
