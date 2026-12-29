# Would both players keep a stronger Vraag convention?

**Test the asker and the potential volunteer separately.** A cheap way
out after three passes can make weak requests attractive. Frequent weak
requests give a responder reason to wait for an exceptional hand. Each
policy could then look sensible against the other. More deals from those
same bots could give a more precise estimate of the wrong table.

The [archived bots](VRAAG_TRICKS.md#archived-diagnostic-28-december-2026)
declined 731 of 1,259 requests after no join. In the 166 partnerships
that stood, askers took 2.52 tricks on average and volunteers 6.25.
Those outcomes tell us little about the hands that passed. They cannot
tell us what people expected when they bid.

## What other games teach us

**Bridge has a close precedent.** In [Ginsberg's GIB paper, pp. 324–325](https://www.cs.cmu.edu/afs/cs/project/jair/pub/volume14/ginsberg01a.pdf#page=22),
two bidders can each compensate for an assumed conservative partner and
together bid too aggressively. A search can also learn to exploit a mistake
in its own model of the opposition. Test the response the asker *expects*
separately from the response another player *actually gives*.

**The best pair can be the worse partner.** [Lockhart et al., table 1](https://arxiv.org/pdf/2011.14124#page=7)
evaluated two agents with search on 10,000 held-out bridge deals. Higher
is better. Compare agents **within each column**. The two duplicate tests
score different seat assignments in international match points per deal.

| Training partner | Playing with WBridge5 | Playing with a copy of itself |
|---|---:|---:|
| A model of WBridge5 | **+0.48** | +0.56 |
| Another copy of the learning agent | +0.12 | **+0.85** |

These are computer bidding tests with perfect-information contract
evaluation. In Wiezen the partnership forms during bidding. Anyone else
can join first, a raise can displace the pair, and defenders hear the
signal too. Play out the actual four seats with private information.

| Evidence | What to try here |
|---|---|
| [Rong, Qin and An on bridge](https://arxiv.org/abs/1903.00900) infer the partner's cards before choosing a bid. [Bayesian Action Decoder](https://proceedings.mlr.press/v97/foerster19a.html) updates shared beliefs from actions in Hanabi. | Keep every legally possible hand. Give more weight to hands on which this player would voluntarily choose the observed call from this menu. A forced request provides no such signal. |
| [Off-Belief Learning](https://proceedings.mlr.press/v139/hu21c.html) separates the policy explaining previous moves from the one used for future play. | Change the interpretation of a past Vraag while holding the actual asker and future policies fixed. Then change actual asking while holding interpretation fixed. |
| [Joint Policy Search](https://arxiv.org/abs/2008.06495) examines joint changes in bridge that improving one player at a time can miss. | Test both changes together, then let each player revert alone. |
| [Other-Play](https://proceedings.mlr.press/v119/hu20a.html) studies incompatible conventions in Hanabi. [Fictitious Co-Play](https://arxiv.org/abs/2110.08176) uses partners of different strengths in Overcooked. | Hold out entire partner and opponent policies. Include weak, selective, unfamiliar and hand-independent bidders. Keep human tables separate. |

## How to interpret an ask

For example, suppose equally plausible strong and weak hands ask 80%
and 20% of the time respectively. Seeing a voluntary Vraag would make the
strong hand 80% likely. If both kinds ask 50% of the time, the **same
overall asking rate** leaves the strong hand at 50%. These are illustrative
probabilities. The key input is how asking varies with the hand. Apply the
same reasoning to a volunteer's response and to earlier passes.

Start with separate frozen table models. Before asking, average each
model's continuations over potential volunteers, passes, overcalls, playing
alone and declining. After an ask, update both the hand and plausible
table model from the public choices. Never condition on the future
volunteer's identity. When the population mix is unknown, show how the
recommended bid changes across plausible models. Validate the chance
**anyone joins per request** separately from the chance one particular
player joins **per offer reached**.

Treat five tricks from the asker and three from the volunteer as a
[blind prediction to test](HUMAN_VRAAG_VALIDATION.md). Both may expect
to win the very same trick. Even if their combined expectation is eight,
a certain eight pays **+2 each** while equal chances of seven and nine
pay **−1.5 each** on average (−6 or +3). Compare the full distribution of
[native seat points](RULES.md#scoring) with passing and every legal raise.

## What would count as a dilemma?

Cross the two [frozen policies](VRAAG_CONVENTION.md) on identical deals.
Assign roles before dealing. Keep every non-ask, missed offer, redeal,
displacement and loss. Each player sees only their own cards and public
history, with no hint about which policy the other seat uses.

| Change measured in that seat's own points | Assigned asker | Assigned responder |
|---|---|---|
| Adopt with ordinary counterpart | A10 − A00 | R01 − R00 |
| Adopt with adopting counterpart | A11 − A01 | R11 − R10 |
| Both adopt versus both ordinary | A11 − A00 | R11 − R00 |

The first bit changes the asker and the second changes the listener.
Both seats must gain on the last row before either strict pattern applies.

- **Coordination trap.** Both lose by switching alone but each would stay
  once both switch. Test a shared convention with compatible players.
- **Prisoner's dilemma pattern.** Each prefers ordinary play against either
  counterpart. Either could profit by leaving even after both adopt.
  Test susceptibility to weak asks and excessive caution before trusting
  the convention. See the [strict payoff conditions](https://plato.stanford.edu/entries/prisoner-dilemma/).
- **Mixed or uncertain.** Report which role gains, against whom and by how
  much. A higher join rate or a positive responder interaction alone
  cannot establish either pattern.

For an independently assigned counterpart who adopts with probability p,
the advantage of switching is (1−p) times the first row plus p times the
second. For example, −1 and +3 break even at 25%. This sensitivity calculation
holds the player's beliefs fixed. If a player learns the other's style over
repeated games, evaluate that adaptation separately.

All conclusions are conditional on two policies and two fixed bystanders.
The four seat scores sum to zero. Gains for the two assigned seats come
from the other players. Neither a general equilibrium nor a human
convention follows from this comparison.

## Audit completed settlements

The [sampling plan](https://github.com/Peiffap/wiezen/pull/219) and
[native fixture design](https://github.com/Peiffap/wiezen/pull/220)
specify the upstream checks. Only use the following offline reader on
verified complete terminal rows after release for analysis. It performs
no play, reads no cards and cannot verify policy behavior or provenance.

```sh
uv run python -m experiments.vraag_incentives deals.json settlements.jsonl
```

Supply the frozen ordered JSON array of unique string deal IDs separately.
Each JSON line has a string `deal`, integer `repeat` (0 or 1), distinct
assigned absolute seats `asker` and `responder` (0–3) and `00`, `10`,
`01`, `11` with four integer seat deltas in absolute order. Each deal needs
12 ordered assignments × two repeats, even when the profiles agree.

Within a repeat, changing the assigned roles cannot change ordinary play
in 00. In 10, fixing the asker makes the other three assignments identical.
Across all rotations each 00 role averages zero. In 10 the average responder
gets minus one third of the assigned asker's mean, since the responder
cycles through all other seats. Check these identities before interpreting
any difference.

The reader averages within each deal first. It resamples whole deals
100,000 times together (seed 20261229), with linear percentile bounds at
0.05/12 and 1−0.05/12 for the six effects. The nominal simultaneous target
is 95%. The extra responder interaction measures how much the responder's
gain from switching changes when the asker switches. Its ordinary 95%
interval is separate. The reported pattern describes the interval signs
only. A small or unrepresentative sample can give misleadingly narrow
intervals. Check exposure, precision, downside and independent replication
before drawing conclusions. Only artificial payoff matrices have been
used to test this reader.
