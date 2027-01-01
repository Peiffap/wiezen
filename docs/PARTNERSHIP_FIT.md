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

## First check on new deals

The jointly trained pair gained **0.088 points per assigned opportunity**
on 1,024 new deals. Most of the gain went to the asker. This result is for
changing the probability of taking the partnership bid over a fixed
alternative. It does not justify switching the live full-menu player.

| Comparison with the December reference | Mean change in points | 97.5% interval |
| --- | ---: | ---: |
| Switch the asker alone against the style panel | +0.070 | −0.009 to +0.149 |
| Switch one responder alone against the style panel | +0.009 | −0.014 to +0.032 |
| Switch both assigned seats, sum their points | +0.088 | +0.030 to +0.147 |
| Asker's share of that change | +0.111 | +0.030 to +0.191 |
| Assigned responder's share | −0.022 | −0.059 to +0.014 |

Removing the most favourable deal left the combined gain at +0.078.
An earlier fit that updated each seat's own return estimates against the
other’s changing policy gave −0.026 combined [−0.128, +0.077]. The
combined objective was added after the initial design, before reading
the new scores. Its interval is exploratory.

When **all** seats used the fitted probabilities, the frequency of asking
rose from 13.5% to 20.4% on the balanced opportunities. The chance of
finding a partner conditional on asking fell from 69.8% to 61.2%. Among
standing pairs, 80.3% made the contract, up from 77.6%. Estimated
contribution averaged 5.21 tricks when asking and 3.61 when joining.
These are conditional averages over different hands, not requirements.

The fresh response file has SHA-256
`888abbf5817d47f9e93858dc1df7c02469436b51e3a14d342f0022d32f8b6630`.
Each of the four opening positions contributed 256 opportunities. There
were 16 sweeps for bidding and four for card play. The comparison uses
synthetic partners, with no evidence of transfer to human play yet.

## Why the simulator needs a separate check

In a diagnostic on 65 previously studied synthetic offers, the fitted
responses inside a full-menu simulation put joining above passing twice
in 96 sweeps per decision. Using the full likelihood of the observed ask
while retaining the other terms raised that to 17. The predicted mean
join advantage moved from −3.51 to −1.23 points. Playing through both
choices gave +1.12 [−0.62, +2.88]. The paired forecast error still
averaged −2.36 [−4.13, −0.62] with full weight. Intervals here are 95%
paired bootstrap intervals. These repeated diagnostics motivate testing
the contribution of clipping and averaging separately on fresh auctions.
Keep raises in the eventual decision test.
