# What computer bridge can teach a Wiezen player

**First test what it costs to pass while someone else can still join.**
In four archived bot comparisons, 120 of 175 joins came after at least
one pass. A player passing now can end up defending a partnership.
How well does the asker anticipate that possibility when choosing Vraag?

This is a research plan. Keep the [Wiezen rules](RULES.md), Rust A and
the existing scoring table. All strategies below use only the acting
player's cards and the public record at that turn.

## What happens after a Vraag?

Across 408 distinct deals played four ways, 321 deals produced at least
one Vraag and 56 produced at least one join. The table counts games.
Each row includes only offers that reached that responder.

| Response to the same ask | Opportunities | Pass | Join | Raise |
|---|---:|---:|---:|---:|
| First | 1,259 | 1,087 | 55 | 117 |
| Second, after one pass | 1,087 | 1,003 | 25 | 59 |
| Third, after two passes | 1,003 | 816 | 95 | 92 |

After a first pass, someone later joined in 120 games and someone
raised before any join in another 151. Together that is **271 of 1,087
games (24.9%)**. Three passes left the asker 85 solo games and 731
redeals. Nine of the 175 joins were
subsequently displaced.

On seed 31030045, rotation 0, the auction was Vraag, Pass, Meegaan,
Pass. The first passer earned **+8** as a defender. The same sequence
on 31040067, rotation 0, earned that seat **−2**. Neither game tells
us what that seat would have earned by joining.

These are descriptive counts from mixed bot matchups. Rotations share
cards. Later opportunities select different hands, so the third seat's
higher join rate does not establish a positional cause or a human norm.
The [opening-hand study](ASKER_STUDY.md#observations-on-the-fixed-development-sample)
used a different population and weighting.

## 1. Play out the consequences of declining an invitation

[Ginsberg's Borel search, algorithm 4.0.2](https://www.cs.cmu.edu/afs/cs/project/jair/pub/volume14/ginsberg01a.pdf#page=22)
follows candidate bids through subsequent calls on common possible deals.
Wiezen already does this in the outer [auction](../rust/src/auction.rs).
The distinction is **whose forecast is being computed**.

Number responders 1, 2 and 3 clockwise after the asker. When the
actual player considers opening Vraag, the following calculations
are nested inside one another.

1. `auction_terminal` gives responder 1 the full menu. It continues
   the actual simulated auction after each choice, including raises
   and re-entry.
2. While comparing that menu, responder 1 considers passing.
   `Bidder::price` advances the pass. `vraag_value` then models
   invitations to 2 and possibly 3.
3. **Inside that forecast**, `Bidder::joins` values a join by 2 as
   standing. It values a pass by 2 as if the asker could immediately
   play alone or decline. Responder 3 can still change either outcome.
   The outer auction never skips that player's turn.

Of the 1,003 recorded auctions with two passes, the last responder
joined 95 times and raised 92 times (**18.6% combined**). That shows
what can happen at the table. Neither this fraction nor 24.9% measures
how often step 3 changes the bot's choice.

**Where to look.** Count calls by parent calculation and number of
responders left. In the example above only the inner comparison for 2
can change. For an actual Pass on an existing Vraag, the next full-menu
bidder can invite at most the last responder, so that direct effect
disappears. A private bidder considering opening their own Vraag can
start invitations at 1. This also happens when pricing alternatives
to an observed bid. Keep historical [bid weighting](../rust/src/ordered.rs)
frozen for the first test, then isolate that separate effect.

### Does responder 2's Pass change the opening bid?

Measure how often the **root choice after confirmation** changes across
all decisions where Vraag is legal. Freeze consecutive deals and include
every such view on the ordinary Rust A path, even non-asks. Pair fixed sweeps,
outer deals, historical weights and search seeds. Change only the branch
**root Vraag → 1 prices Pass → 2 compares joining with passing**.

1. Keep 2's join price. Compare today's Pass price with advancing Pass
   on a copy and giving 3 the full menu. Follow raises and re-entry
   with the ordinary reply policy, each actor's own view and separate
   private draws. Never apply the change recursively. After all passes
   preserve the asker's solo decision and seeds. Declining pays zero.
   The last responder's two Pass prices must agree exactly.
2. Score both paths for 2 with `Trials::points` on identical ordered
   private deals and weights, with separate trees. Compare the weighted
   prices once. Ties pass. Only the join decision goes back to 1.
   If none flip, 1's Pass price must be identical. Otherwise replay
   1's Pass estimate in order and rerank the full menu.
   A changed tree can affect later draws even on identical deals.
3. If 1 changes bid, follow the new outer auction. Reuse a result only
   with identical inputs and search state. Select finalists separately
   and price any newly reached finalist on the paired confirmation
   stream. With the change disabled, require identical choices and work.

Report signed changes in Pass value, flips by 2, bid changes by 1
and final switches into or out of Vraag or between alternatives.
Track any join separately from a standing partnership, displacement,
a raise before any join, solo play and redeal. Cluster by original deal.
Charge all nested calls and replays. Stop if few changes reach the root
or the cost crowds out more useful searches.

Changed choices alone say nothing about quality. Test continuation after
a join separately. Check choices against independent common continuations
and stop if forecasts worsen. Reserve strength claims for a separate
[duplicate comparison](FIXED_DUPLICATE.md) with all four settlements
and deals without a Vraag.

## 2. Infer what a bid means at this table

[Lockhart et al., sections 3–4](https://arxiv.org/pdf/2011.14124#page=5)
use models of the people expected to make subsequent decisions. The
model that paired best with an established bot differed from the one
that played best with a copy of itself.

Rust A already discounts possible hands using the estimated cost of
a player's observed bid relative to alternatives (`evidence_weight`).
A nearly costless Vraag may be plausible on many hands. That fact alone
does not say how often this bidder asks on a weak hand.

Compare two frozen tables on the same deals. One readily makes weak
requests. The other tends to ask with stronger hands at the same
public asking rate. For a listener, compare what **each type would
actually choose** on each hypothetical asker hand. Keep pass and raise
as alternatives. Use the same type for that player throughout a deal.
A previous pass and a later join by one person form a sequence.
Do not count our own bid as evidence, discard legal weak hands or
multiply a second interpretation of the same bid into the first.

For example, suppose strong and weak hands are equally likely. A player
asks on 80% of strong hands and 20% of weak ones. At a second table
they ask 50% of the time with either hand. Both tables ask equally often. An observed ask
raises the first listener's chance of facing the strong hand to **80%**.
At the second table it stays at **50%**. These are illustrative
probabilities. The answer depends on the listener's own cards too.

Cross the listener's belief about the asker with the actual asker.
Then reverse the experiment. Vary how readily the asker **expects**
people to volunteer independently of how readily they **do**. Measure
whether weak asks become expensive and whether the asker changes course.
Test the forecast first. The [private responder study](PRIVATE_RESPONDER.md)
found that one change raised false joins from 4.95% to 10.07% of
opportunities against a bot. Better matching a bot and earning more
points with people are separate tests.

The [five and three hypothesis](HUMAN_VRAAG_VALIDATION.md) concerns
private expectations. Never make it a legality rule.

## 3. Change both sides of the convention, then try breaking it

[Tian et al.](https://arxiv.org/abs/2008.06495) show why changing
one collaborator at a time can miss a jointly beneficial strategy.
In Wiezen, nobody starts as a guaranteed teammate. Test a more
informative asker alone, a more trusting responder alone, both, and
neither on each deal. Maintain the [assigned roles](VRAAG_DEVIATION_PANEL.md)
even when the two players become opponents.

For each seat ask whether it would earn more by switching back while
the other keeps the convention. The [incentive test](VRAAG_INCENTIVES.md)
distinguishes a coordination problem from incentives to defect. Include
a matched-rate asker whose choices convey no private strength. That
control separates useful information from a general increase in joins.

## 4. Count who else learned from the bid

[Ginsberg](https://www.cs.cmu.edu/afs/cs/project/jair/pub/volume14/ginsberg01a.pdf#page=22)
points out that open-card evaluation misses the cost of telling defenders
how to play. [Bethe, chapter 3](https://openreview.net/notes/edits/attachment?id=PKHtNKz5RG&name=pdf#page=57)
also studies information given away by a card choice.

Freeze a completed auction and replay private card play four ways.
Give the extra bid interpretation to neither side, the two partners
only, the defenders only, or both. Everyone always sees the public
auction. Keep the deal and effort paired. Measure the partners’
point gain when only they use the information and how much survives
when the defenders use it too. Split adjacent and opposite partners.
This isolates the play effect on standing contracts. A second whole-game
comparison must include changes in who asks, joins and displaces them.

## 5. Read a card in light of the alternatives

GIB [uses the cards a player did not play](https://www.cs.cmu.edu/afs/cs/project/jair/pub/volume14/ginsberg01a.pdf#page=21)
as evidence. A narrow Wiezen example needs no estimate of strategic
skill. Suppose a known Rust bot follows with the queen. Compare equally
likely legal holdings where the queen was the only possible card or
where queen and jack were the only legal cards and the engine grouped
them. The [physical card draw](../rust/src/decision.rs) picks the queen
with probability 1 or ½ respectively. In this two-case example the
first holding now has probability **⅔**.

This calculation is exact only under those assumptions. Test a small
late position where every legal hidden completion has a single group.
Obtain group size from the hypothetical player's view before the play.
Keep the prior owner constraints and count the observed physical card
once. Test alternative alias policies, including a player who always
chooses the queen. The latter observation adds no evidence in this
example. Ordinary human card choices need their own model. Avoid
extending the [failed opening-lead predictor](LEAD_ONE_SWEEP.md) by
blindly guessing which group a player would prefer.

## 6. Look for a line of play that works across several hands

[Bridge Baron](https://www.cs.umd.edu/~nau/papers/smith1998computer.pdf)
decomposed play into tactics. [The αμ work](https://arxiv.org/abs/2101.12639)
examines which possible deals can be won by one playable strategy.
Use that idea to test whether a plan requires unavailable information.

- **Joined Vraag.** Compare taking a winner now with keeping an entry
  to lead a suit the partner might trump. Let that partner act on
  their own cards. Include layouts where a defender trumps instead.
- **Piccolo.** Compare winning the first safe trick with delaying it.
  Track whether the player can give up the lead and avoid a second
  trick, including when another declarer still needs one.
- **Misérie.** Compare forcing the declarer to win now with preserving
  a later entry. In open Misérie only the exposed holdings become public.

Start with two or three tricks left. Keep the same choice at identical
private views until an observation separates them. Compare those
contingent lines with a diagnostic allowed to choose differently on
each hidden deal. The difference measures reliance on hindsight.
Score each complete line with the existing four-seat payoff. A binary
make/fail objective would miss overtricks and independent declarers.

## Reproduce the counts

Use the four original reopening league logs under the same directory.
The read-only excerpt uses the [existing trace reader](../experiments/duel_report.py)
and [board checks](../rl/duel.py). No policy, simulation or game data is
added to the application. The IDs are the [recorded bid labels](../experiments/position_report.py).

```sh
ROOT=tournament_results/reopen-league
uv run --no-sync python - \
  "$ROOT/contraction-31030000/games.jsonl" \
  "$ROOT/inference-anchor-31050000/games.jsonl" \
  "$ROOT/inference-uniform-31040000/games.jsonl" \
  "$ROOT/v2-31010000/games.jsonl" <<'PY'
import json
import sys
from collections import Counter
from pathlib import Path
from experiments.duel_report import trace_rows
from rl.duel import completed

totals, deals = Counter(), set()
for filename in sys.argv[1:]:
    games = [json.loads(row) for row in Path(filename).read_text().splitlines()]
    assert len(games) == 408
    for board in completed(games, 102):
        seed = board[0]["seed"]
        assert seed not in deals
        deals.add(seed)
        events = Counter()
        for g in board:
            rows = list(trace_rows(g))
            bids = [r[1] for r in rows if r[-2] == "auction"]
            if 53 not in bids:
                continue
            assert bids.count(53) == 1
            if (seed, g["rotation"]) in ((31030045, 0), (31040067, 0)):
                print(seed, [(r[0], r[1]) for r in rows if r[-2] == "auction"], g["scores"])
            reply = bids[bids.index(53) + 1:]
            events["asks"] += 1
            for i, action in enumerate(reply, 1):
                assert i <= 3
                if action == 52:
                    events["pass", i] += 1
                    continue
                events["join" if action == 54 else "raise", i] += 1
                if action == 54 and g["contract"] != "Vraag + meegaan":
                    events["displaced"] += 1
                break
            else:
                assert len(reply) == 3 and g["contract"] in ("Redeal", "Vraag alleen")
                events[g["contract"]] += 1
        totals.update(events)
        totals["deals with ask"] += bool(events["asks"])
        totals["deals with join"] += any(events["join", i] for i in (1, 2, 3))
assert len(deals) == 408
print(totals)
PY
```
