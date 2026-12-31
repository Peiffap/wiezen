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
