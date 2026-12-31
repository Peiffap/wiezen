# Training the two sides of Vraag together

**Research only.** A player who asks with weak cards may do well if everyone
usually passes. Change how often partners volunteer and the very same ask
can become expensive. We therefore change both policies in one optimisation
and measure the points of the seats involved.

## What earns points

Before anyone bids, assign one potential asker and one of the three other
seats. Neither knows where the other is. On the same deal, compare four
possibilities for those two seats.

| Asker | Assigned responder | Question |
| --- | --- | --- |
| Current | Current | What happens today? |
| Fitted | Current | Does changing only the offer help? |
| Current | Fitted | Does changing only the reply help? |
| Fitted | Fitted | Do the two decisions still work together? |

The paired score is the sum of those two seats' actual points, averaged over
all three assignments. Include a seat even if someone else joins first,
the offer is overcalled, the asker chooses a different bid or the deal
ends in a redeal. Selecting the eventual volunteer would reward picking
easy partnerships. Summing all four seats would always give zero.

The other two players follow one of nine simulated styles. The convention
centres on five estimated personal tricks for asking and three for joining,
each shifted independently by up to half a trick. These are soft
expectations with a points term. Personal strength measures expected tricks
**with a partner** in twelve private simulations. It is distinct from the
actual number taken, which can depend on who chooses to win a trick.

## How the fit works

1. Play out the best other bid, every reachable join, and the remaining
   auction after declines. Use the same physical deal throughout each
   trajectory. Each player sees their own cards and the public history.
   Keep the final four seat payouts, including subsequent overcalls and
   the asker's solo decision.
2. Sum over the competing actions with their probabilities. A responder's
   contribution depends on the chance of an ask and the preceding players
   leaving the invitation open. In turn, the incentive to ask depends on
   each later player's chance of joining. Differentiate the product with
   respect to **both** policies at the same settings before updating either.
3. Give equal weight to the assigned pair's gain and the sum of the two
   individual gains when playing separately with the simulated styles.
   Add a training penalty for moving far from these styles' action
   probabilities on the opportunities they reach. This guards against a
   convention that works only with copies of the fitted player.
4. Learn separate probabilities from actor strength, the number of earlier
   passes, reply order and whether the best alternative is a raise. Holding
   those circumstances fixed, stronger hands cannot lower the probability.
   There is no minimum trick requirement. The fit models other players
   during simulation. A full-menu candidate ranks its own legal moves by
   simulated points without a second selection rule.

## Reproducing the fit

The [standalone Rust fit](../experiments/partnership_fit.rs) reads the two
archived synthetic response panels. Each has 4,096 independent opportunities
balanced by opening position, with 16 auction sweeps and four card sweeps.
The file called `replication.test` is development data used to choose the
penalty. Keep a fresh panel separate. No saved games are inputs.

```sh
rustc --edition 2021 --test experiments/partnership_fit.rs -o /tmp/partnership-test
/tmp/partnership-test
rustc --edition 2021 -O experiments/partnership_fit.rs -o /tmp/partnership-fit
/tmp/partnership-fit "$ARCHIVE/replication.train" "$ARCHIVE/replication.test"
```

| Panel | SHA-256 |
| --- | --- |
| Fit | `f63cca7c73c8c2b0f2853e63073ababd724eefe7336d1add4349aa60b259c5cb` |
| Development | `d3bc2e9acbdf7741722460e134d55e543657662838f09b6dd4ea05884eae5411` |

Each line contains the opportunity index and seed, one opening record,
one to three responses, the outcome after no join and the visit count.
Each record has strength, the points gap to the alternative, the old
probability or sampled choice, alternative action ID and an outcome.
Outcomes give four deltas clockwise from the asker and a standing partnership
flag. The opening record scores the alternative. Response records score a
join. The fit reconstructs the live probabilities from the menu and ignores
the sampled decisions.

Of four penalty weights (1, 2, 4 and 8), weight 1 gave the largest
development improvement on all three measures. The two individual gains
were +0.040 and +0.018 points per assigned opportunity, with +0.080 summed
points for the two seats changing together. These are model selection
numbers. They do not measure the strength of the full-menu player.

With the optional third input, `fresh`, the tool tests only the frozen
weight-1 model. Each of the 1,024 held-out deals has the same layout
as the earlier panels, with a recorded probability for both roles. The
sixteen test tables vary both centres independently by ±0.15 and ±0.4,
with price coefficients 0.375 and 0.175 respectively. Report the two
individual gains and the paired gain per original opportunity. The
97.5% normal intervals use independent deals as units. The extra pair
interval is descriptive. These checks cover one invitation and its
possible responses. They cannot establish that the full search
anticipates human actions correctly.

The engine research owner should retire this standalone fit once the
candidate is rejected or trained in the shared auction model. Preserve this
revision and panel hashes for replay. Coefficients and reach weights for
the nine training tables are computed once per deal before gradient updates.
The tool has no runtime or application dependency.
