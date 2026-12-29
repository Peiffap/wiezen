# What computer poker can teach Wiezen

**First test whether asking survives a change of table.** A player can
profit from a weak Vraag when everyone else is reluctant to join. More
games against the same three bots can pin down that behaviour very
precisely while saying little about a table that accepts often.

## How much evidence do we already have?

I checked the same [four archived matches](BRIDGE_STRATEGY.md#reproduce-the-counts).
Each original deal was played four times, changing which policies sat
where. Match on deal, absolute asker, asker policy and the entire
seat-by-seat auction through Vraag. This fixes the cards, public history
and asker type. The other seats can change.

| Historical observation | Count |
|---|---:|
| Original deals / games | 408 / 1,632 |
| Requests / requests followed by a join | 1,259 / 175 |
| Matched pairs of requests | 577 |
| Neither game had a join | 484 |
| Both games had a join | 76 |
| Only one game had a join | **17 pairs on 16 deals** |

In those 17 pairs, the unjoined game ended in 12 redeals, four Piccolos
and one Vraag alone. All 17 partnerships survived the auction. On deal 31030048 the
Rust A asker received zero on the redeal and −6 with a partner. On
31050063 the corresponding results were zero and +2.

These are coverage counts. Other policies, time-limited choices and
subsequent play can all change together. The 17 contrasts cannot tell
us what accepting caused. Selecting only these pairs would also hide
the effects on the decision to ask. Count each original deal once for
uncertainty, including repeated matches on the same board.

## Opening Vraag under different table assumptions

The [native cross-play test](../rust/src/table/tournament/crossplay.rs)
uses two ideas. [Bridge joint policy search](https://arxiv.org/abs/2008.06495)
suggests testing both sides of a convention together.
[Pluribus](https://noambrown.com/papers/19-Science-Superhuman.pdf#page=4)
considers different ways opponents could continue. Here we compare
two fixed interpretations of an opening Vraag. There is no training
or equilibrium claim.

| Cell | Opener expects | Actual responders |
|---|---|---|
| 00 | Ordinary | Ordinary |
| 10 | Strength signal | Ordinary |
| 01 | Ordinary | Strength signal |
| 11 | Strength signal | Strength signal |

The reference (`vraag_signal_v1`) uses both assumptions from cell 11.
It also applies them when one, two or three players have passed before
Vraag. The archived experiment below isolates first-seat Vraag only.
Historical `paired_screen_v2` results predate the convention.

In this experiment only the player to the dealer's left can change the opening forecast.
For its candidate Vraag, the simulated responders can put more weight
on hands with stronger askers. Independently, all three real responders
can use that signal while this specific invitation is open. They keep
the full menu. Passing, overcalling, asking later and changing the
standing contract remain legal. A later Vraag uses ordinary play.
Cards, exchanges, settlement and the lone decision use Rust A.

The [signal](../rust/src/auction/convention.rs) doubles the relative
weight per extra estimated trick. This is an experimental sensitivity
setting. On each proposed asker hand, redraw the other hands privately
using the public turned card and dealer. Rotate the asker to seat zero.
Average own tricks over four native tree trajectories per possible partner,
with a separate tree for each partner. Use the same random stream
for this feature throughout. The score is a noisy proxy for potential.
It sets no five-trick minimum or three-trick joining rule.
The outer responder multiplies Rust A's existing bid weight by this
factor. The opener's simulated responders start from ordinary private
draws. They apply the same factor on their own samples. These searches
differ in depth and prior, so matching the switches need not give
calibrated expectations.

Keep all four games for every deal, including no opportunity, no ask and
redeals. Compare 01 to 00 for an unexpected change of table, 11 to 01
for the benefit of anticipating it and 10 to 00 for the cost of expecting
it mistakenly. Track all four settlements. The opener's gain is offset by
the other three players in aggregate. This test cannot establish joint
benefit for a specific pair or predict human play.

For reproduction, use the rl release test binary with
`--exact table::tournament::crossplay::opening_table --ignored --test-threads=1`.
Set `WIEZEN_OPENINGS` to an ascending file of unique decimal deal seeds,
`WIEZEN_CELLS` to a new output file and `WIEZEN_VISIT_CAP` to the shared
ceiling. Require a zero exit, four rows per deal and a final balanced
receipt. Each row gives the seed, opener, cell, four absolute scores,
contract, auction, offer estimates and visits. Work is fixed at 16 bid
and four card sweeps. Additional model costs count toward the ceiling.

## Can a responder learn how much a Vraag means?

This [development test](../rust/src/table/tournament/crossplay/partners.rs)
borrows two ideas. Change the policies on both sides of a convention as
in [Joint Policy Search](https://arxiv.org/abs/2008.06495). Keep a
distribution over styles separate from the distribution over cards as
in [Bayes' Bluff](https://arxiv.org/abs/1207.1411). Partners emerge
during our auction. Check individual settlements, since gains for an
asker can come at a volunteer's expense.

**Estimate the signal.** Use the 84 eligible opening decisions on the
same 102 synthetic deals above. Keep both choices per opportunity,
including all non-asks. Do not select by join, contract or subsequent
score. The two styles are the old frequent asker and the current
selective one. Estimate how likely each is to ask at each possible
private hand potential, smoothing over nearby hands with a Gaussian
kernel one trick wide. Add one observation at the style's overall ask
rate, itself smoothed by adding one ask and one non-ask. Apply the
ratio of selective to frequent likelihood to ordinary bid evidence.
The shared kernel denominator cancels. No minimum trick count is set.

**Adapt from public history.** Start each observer at equal odds of
a frequent or selective table. After each deal use the first eligible
opening action only (skip declarations and the observer's own decision).
Multiply odds by the ratio of the two overall probabilities of the
observed ask or non-ask. Never learn from the other counterfactual
games, revealed hands or scores. With probability p of a selective
table before the deal, the additional weight is (1 − p) + p × ratio.
This approximates a table with a common style. The likelihood ratio
corrects a proxy, since the base engine already prices historical bids.

**Compare together and apart.** Use 31,030,000 through 31,030,047,
reused development seeds outside the calibration set. Reset every eight
deals. Cross three expectations when pricing Vraag (ordinary, current
reference, estimated equal mixture) with three actual response rules
(reference, estimated equal mixture, estimated adaptive). Keep all nine
games per deal, 16 bidding and four play sweeps, including later asks,
displacement and redeals. The equal-mixture sender is an unfamiliar style.
The current reference is cell 1/0. Only the opening choices inform
adaptation. Applying the same signal after passes is an extrapolation.

Compare adaptive minus static on the seat immediately after the first
actual asker, zero on no asks. Check the asker's change too. For changes
to both roles use the preassigned opening seat and its clockwise neighbour
on every deal. Keep all four settlements and show negative tails.
Resample whole eight-deal sessions together. Six sessions are exploratory.
A change in join frequency alone cannot justify promotion.

**Reproduction.** Use the width-one release test with feature `rl`,
`table::tournament::crossplay::partners::partner_panel`, exact ignored
test only. `WIEZEN_PARTNER_FIT` has 84 rows in deal order with potential
and two 0/1 ask flags from cells 00 and 10 (check 01 and 11 agree).
`WIEZEN_PARTNER_OUT` must be new. Require 432 games and the final total
within six billion tree visits. Reject partial data. No live model or
human history is updated.

## Follow-up with a single assigned responder

[Pluribus](https://noambrown.com/papers/19-Science-Superhuman.pdf#page=4)
considered four possible continuation strategies per player beyond its
search horizon in six-player poker. That is a useful alternative to
assuming every future player behaves like the searcher.

Start with a frozen Rust A asker and **one preassigned potential responder**.
Keep the other two players fixed. Change two things independently.

| What the asker expects | What the responder actually does |
|---|---|
| Ordinary or more willing to join | Ordinary or more willing to join |

* Vary expected willingness only inside the asker's forecasts. Vary actual
  willingness only on a legal invitation in the assigned responder's own
  view. Hide the actual assignment from the asker. Validate that the
  intervention changes acceptance on independent common offers first.
* Freeze a response based on the volunteer's private estimate. Include
  an equally frequent hand-independent change as a control. This separates
  the effect of more joins from the information in who joins. Keep Pass
  and all overcalls available. No invented trick minimum.
* Use the [four-seat fixture](VRAAG_DEVIATION_FIXTURE.md) and its
  [paired sampling plan](VRAAG_DEVIATION_PANEL.md) as scaffolding.
  These bits have different meanings from the existing sender and
  listener experiment. Register them separately. Include every original
  deal, including no asks and no offers. Keep all four actual settlements,
  re-entry, displaced partnerships and the option to decline.
* Measure the asker's points per original deal in each cell. Does
  expecting more joins help **more** against the willing responder
  than against the ordinary one? Report both differences and their
  interaction. Also report the responder's gain, losses to other seats,
  the frequency of weak asks and the worst losses. Define strength
  before the choice using private [hand potential](VRAAG_POLICIES.md#a-common-measure-of-potential),
  never realized partner tricks. Match total work and test unfamiliar tables.

If the intervention changes acceptance but expectation barely changes
bids or payoffs, the feedback explanation loses support. This test
complements the [nested Pass check](BRIDGE_STRATEGY.md#does-responder-2s-pass-change-the-opening-bid).
Only [blind human observations](HUMAN_VRAAG_VALIDATION.md) can test
whether five and three describe human expectations.

## Does the candidate only work when everyone knows its convention?

[Pluribus played both as the only bot and as five bots facing a single human](https://noambrown.com/papers/19-Science-Superhuman.pdf#page=5).
Our [planned duplicate comparison](FIXED_DUPLICATE.md) gives each
policy two seats. That leaves a useful question unanswered. What happens
when one player joins a table of three who all use the other convention?

On fresh matched deals rotate one candidate through all four seats among
three incumbents. Then reverse the roles. Keep all four settlements.
Compare two numbers in the same units as our duplicate gap.

* **One newcomer.** Average the lone candidate's points over the four
  placements. This measures the gain from replacing one incumbent.
* **One holdout.** Negate the mean points of the lone incumbent over
  its four placements. This measures the gain from replacing the last
  incumbent with the candidate.

Both signs favour the candidate when positive. For the first contrast
the missing baseline is the corresponding seat in an all-incumbent
game. For the second it is that seat in an all-candidate game. With
one shared deal and schedule the four baseline seats sum to zero
**on every deal**. We can therefore skip both homogeneous games and
compute the mean contrasts with **eight games instead of ten**.
This cancellation only applies to the equally weighted signed mean.
Run the baselines for seat-specific effects, individual losses or tails.
Keep the same outer streams across placements and never share hidden
information between seats.

A gain at the second table and a loss at the first would suggest
dependence on the surrounding players. Estimate the paired difference
and uncertainty by original deal. Examine the auction paths before
attributing any difference to a convention. Keep all games in the
primary mean. This proposal is separate from the duplicate pilot.

## Three more ideas worth borrowing

**Model what a call reveals.** [ReBeL](https://arxiv.org/pdf/2007.13544#page=4)
represents uncertainty from the public history and the players' policies.
A question for our asker is “Which hands would the rest of the table
think I could hold after this Vraag?” A bid can help a volunteer find a
good partnership and help the defence find a damaging lead. Compare the
gain with listeners alone interpreting the same signal, then with both
defenders interpreting it too. Condition each seat's compatible deals on
its own hand. Keep each card in exactly one hand. Do not treat our own
call as independent evidence about the other seats.

**Try to beat a frozen player.** Poker's
[Local Best Response](https://arxiv.org/abs/1612.07547) looks for profitable
deviations without solving the entire game. On separate development
deals search for one narrow change, such as raising more after apparently
weak requests. Freeze it and test against unseen opponents and deals.
A gain demonstrates a specific vulnerability in that lineup. A null result
cannot prove safety. Four individual seat payoffs sum to zero, but partners
can form and change. The two-player zero-sum convergence guarantee for
[counterfactual regret minimization](https://poker.cs.ualberta.ca/publications/NIPS07-cfr.pdf)
does not carry over to this setting. See the [multiplayer discussion](https://noambrown.com/papers/19-Science-Superhuman.pdf#page=3).

**Measure luck separately.** [AIVAT](https://dmorrill10.github.io/assets/publications/aaai18-burch-aivat.pdf#page=6)
reduced standard deviation by 85% in the DeepStack human match. The
paper estimated about 44 times fewer games for the same precision.
That is a poker result. AIVAT uses known action probabilities for the
players it corrects. Our search visits, forecast success rates and the
probability of scoring positive points cannot substitute for them.

### A smaller test with a known probability

This proposed control uses a fair coin. It is not full AIVAT and must
stay outside the [current fixed-work pilot](FIXED_DUPLICATE.md).

1. At one predeclared opportunity per game, run the **same frozen policy**
   twice on the identical private view with independent fixed-work seeds.
   Keep the full resulting actions, including physical choices. A fresh
   fair coin picks which action to execute. The other result never changes
   the game or its later random draws. Require isolated decision state and
   the same downstream policy, with no timing effects or selection on the
   actions. If there is no opportunity, the correction is zero.
2. Before the coin, attach a fixed cheap score to each choice. For example,
   score Vraag as one and all other calls as zero. Subtract the average of
   the two scores from the score of the executed choice. Even on a hand
   where one search asks and the other passes, the difference is equally
   likely to be +½ or −½. Its expectation is exactly zero conditional on
   the two choices. We never need the bot's probability of asking.
3. Aggregate that difference with the same seat signs and rotations as
   the actual board gap. On separate development boards estimate a fixed
   multiplier in points. On untouched boards subtract the scaled difference
   from the gap. Show both estimates. The coin correction has zero mean
   even if the cheap score is poor. A bad score can increase variance.
   Avoid using the same data to fit and judge the multiplier.
4. Keep every deal. Never filter to asks, actual joins or disagreements.
   Use independent schedules across deals and preserve paired rotations.
   Compare **variance of the board gap × total cost per board**, including
   the extra search, against ordinary duplicate games. If overhead is 25%,
   variance must fall by more than 20% just to break even.

The coin preserves each policy's choice distribution under the stated
conditions. It can remove some search randomness. It cannot remove a
real difference in how two policies handle a rare deal. If ordinary
decisions rarely disagree or most variation is between hands, prefer
more independent deals and stratified reviews. Do not apply this
correction retroactively to the archived games.

## Reproduce the coverage counts

From the repository root with the archived synthetic matches. This only
reads recorded actions and scores. The [trace decoder](../experiments/duel_report.py)
and [complete board check](../rl/duel.py) are shared with other reports.

```sh
ROOT=tournament_results/reopen-league
uv run --no-sync python - \
  "$ROOT/contraction-31030000/games.jsonl" \
  "$ROOT/inference-anchor-31050000/games.jsonl" \
  "$ROOT/inference-uniform-31040000/games.jsonl" \
  "$ROOT/v2-31010000/games.jsonl" <<'PY'
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
from experiments.duel_report import trace_rows
from rl.duel import completed

seen, asks = set(), defaultdict(list)
for filename in sys.argv[1:]:
    games = [json.loads(row) for row in Path(filename).read_text().splitlines()]
    assert len(games) == 408
    for board in completed(games, 102):
        seed = board[0]["seed"]
        assert seed not in seen
        seen.add(seed)
        for g in board:
            bids = [(r[0], r[1]) for r in trace_rows(g) if r[-2] == "auction"]
            positions = [i for i, (_, a) in enumerate(bids) if a == 53]
            if positions:
                (i,) = positions
                seat = bids[i][0]
                mode = g[
                    "candidate_mode" if g["mask"] & (1 << seat) else "reference_mode"
                ]
                prefix = tuple(bids[: i + 1])
                joined = any(a == 54 for _, a in bids[i + 1 :])
                asks[seed, seat, mode, prefix].append(
                    (joined, g["contract"], g["scores"][seat])
                )
assert len(seen) == 408
assert all(len(x) <= 2 for x in asks.values())
repeats = {k: v for k, v in asks.items() if len(v) == 2}
mixed = {k: v for k, v in repeats.items() if v[0][0] != v[1][0]}
print(
    len(seen),
    sum(map(len, asks.values())),
    sum(j for v in asks.values() for j, c, p in v),
)
for part in (asks, repeats, mixed):
    print(len(part), len({k[0] for k in part}))
print(Counter(sum(j for j, c, p in v) for v in repeats.values()))
print(Counter(c for v in mixed.values() for j, c, p in v if not j))
print(Counter(c for v in mixed.values() for j, c, p in v if j))
print(
    Counter(
        "positive" if p > 0 else "negative" if p < 0 else "zero"
        for v in mixed.values()
        for j, c, p in v
        if j and c == "Vraag + meegaan"
    )
)
PY
```
