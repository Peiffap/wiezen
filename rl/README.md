# Experimental PyTorch player

This folder owns learning and evaluation. The [Rust module](../rust/src/table/neural)
owns self-play, search and CPU inference alongside the existing rules. The
manual assistant uses Rust A. Practice offers Rust A and published neural
checkpoints. Streamlit can load those checkpoints without PyTorch.
Training and evaluation run locally without game history or remote services.

## Install alongside the app

Run from the repository root with uv 0.14.0 or newer and rustup.
The RL project has its own lock and environment. It builds the local
native package as a wheel without installing the Streamlit app. On
Linux the lock uses PyTorch's official CPU index.

```sh
python_version=$(cat .python-version)
if [ "$(uname -s)-$(uname -m)" = Darwin-x86_64 ]; then
    python_version=3.12.16
fi
uv lock --project rl --python "$python_version" --check
uv sync --project rl --locked --python "$python_version"
uv pip check --python rl/.venv/bin/python
(cd rl && .venv/bin/python -m pytest -q)
```

Intel macOS has [official PyTorch 2.2.2 wheels](https://pypi.org/project/torch/2.2.2/#files)
through CPython 3.12. These need the NumPy 1.x ABI. The lock selects
NumPy 1.26.4 there, and PyTorch 2.16 with NumPy 2.5 on the other
supported platforms. This exception applies only to the RL environment.

Use `rl/.venv/bin/python rl/train.py` from the root as shown. Run interactive
RL imports from inside `rl/` to avoid the app checkout shadowing the wheel.
After native changes, repeat the sync command with
`--reinstall-package wiezen-assistant`. Keep active jobs on their original
environment and build new wheels in a separate worktree.

See [the neural search pilot and follow-up training](RESULTS.md) for measured results.

## Train and evaluate

### Train from the latest weights

Use a fresh output directory for each run. To train a first checkpoint
and then continue from it, run these commands from the repository root.

```sh
D=tournament_results/az-local
RAYON_NUM_THREADS=6 rl/.venv/bin/python rl/train.py --output "$D" --rounds 16 --games 64 --simulations 48
RAYON_NUM_THREADS=6 rl/.venv/bin/python rl/train.py --start "$D" --output "$D-next" --rounds 512 --games 64 --simulations 48 --save-every 64 --lr 0.001
```

With a run directory, `--start` selects the highest numbered, fully written
checkpoint. Pass an exact file to branch from an earlier model. Omit
`--start` to initialize a new network. The default device is CPU.
`--device cuda` or `--device mps` moves gradient updates to the accelerator.
Self-play and inference still run on CPU.

[MuZero Appendix D](https://arxiv.org/pdf/1911.08265#page=13) uses the latest
checkpoint for self-play. We follow that choice here, keeping the known Wiezen
rules and AlphaZero-style search. All four seats share one frozen copy at the
start of each batch. Refresh after each batch of optimizer updates (16 steps
here, compared with 1,000 in the paper). Saving weights to disk is less frequent.
There is no tournament or promotion step in training. The latest network
is a training choice and may be weaker than an earlier version.

The trainer records the parent checkpoint, number of previous deals and
optimizer step used by each batch. By default a continuation of a numbered
run starts at the next deal seed. Use a fresh seed for an independent branch.
SafeTensors stores weights only. AdamW and replay start fresh on each new run.
The in-memory replay buffer stores each encoded example once.

### Choosing bids in self-play

By default the trainer uses `--bid-temperature 0.5`. After each auction
search, sample the bid with probability proportional to its squared visit
count. This includes accepting or declining an unjoined Vraag. A bid
visited once has one hundredth the weight of a bid visited ten times.
Search still explores the full legal set and the policy learns from the
original visit proportions. Cards and exchanges keep temperature 1.
Search and the value target use the acting seat's points. The tournament
player still picks the most visited action without adding root noise.

[MuZero Appendix D, equation 6](https://arxiv.org/pdf/1911.08265#page=13)
gives the visit weight as N^(1/T) for Atari self-play. Wiezen uses a
phase-specific temperature in place of that training schedule.

Use `--bid-temperature 1` for raw-visit sampling. When replaying historical
runs that lack this setting, pass `bid_temperature=1` to the Rust function.
All four Abondance levels have their own policy outputs for each trump suit
(ids 56–71), plus separate targets and settlements. Frequencies are learned.

### Rare-contract practice

Add `--curriculum` to a training command. At 64 normal deals per batch,
Rust adds eight practice deals after a preset auction. From the second
batch onwards, four additional deals start at a freely chosen auction
on earlier hands. This adapts the archive and restart idea in
[Go-Exploit](https://arxiv.org/abs/2302.12359). The choice of archive
entries, practice mix and double opening budget are Wiezen experiments.

- Generate an opening hand with high trumps for Abondance or Solo, or low
  cards for trick avoidance. Vary how many anchors are retained. For
  Solo slim the turned trump stays with the dealer. Reject compulsory calls.
  Use the regular auction transitions and exact settlement rules. The
  initial scripted bids produce no training records.
- For each scripted Abondance or suited Solo, also play the same deal
  with one of the other three suits as trump. Both games start from the
  same simulation seed. Let the actual play decide each payout. This
  provides examples where a very long suit is outside trump. Keep these
  extra starts separate from the main practice table and free auctions.
  Runs with this training option record `paired_trumps` in settings.
- Store up to 2,048 recent opening observation seeds. Sample uniformly,
  independent of success. Resample hidden opponents with the opener's
  cards and revealed turn fixed. Give the first free choice twice the
  usual auction trials, then use ordinary self-play. Passing, overcalls
  and even a redeal remain possible. No payout or bid preference is set.
- Only the opener contributes examples on these extra deals. This avoids
  training opponents on a skewed hidden-hand distribution. The same
  replay, optimizer, score scale and loss apply to all examples. The
  archive starts fresh on a continuation, like the replay buffer.
- Checkpoint numbering and the normal contract tables count random deals
  only. The dashboard reports extra starts, wins, auction revisits and
  search allocation separately. Evaluate on fresh ordinary deals.
  Improvement on a hand that resembles a practice start measures acquisition,
  not generalization.

### Optional bid exploration

`--active-bids` changes the training search only at the root of an auction
decision where Pass is legal. The default uses 25% random Dirichlet noise.
The experiment uses 12.5% noise and spends up to 12.5% on legal alternatives
to Pass in proportion to the network's probabilities for that hand. If the
network gives those alternatives a combined probability below 12.5%, use
that smaller amount and leave the balance on the full learned policy.
Only the prior changes. Search compares returns as before.

This gives more work to promising bids without specifying contract
frequencies. Accepting an unjoined Vraag, playing cards, choosing an
exchange and evaluating frozen models are unchanged. No bid is forced.
The [initial diagnostic](RESULTS.md#exploring-alternatives-to-pass)
found more partnerships but no reduction in total redeals. Rebuild the
isolated wheel before starting a new run.

### Long-running comparisons

Keep matches separate from training. See [evaluation and match examples](../docs/EVALUATION.md)
for the current comparison workflow. Compare a frozen checkpoint with a
previous run at the same budget before spending time on a long match
against Rust A. The evaluator resolves each directory to one published
checkpoint at startup. Use a fresh output path and record the revision.

`rl/evaluate.py` accepts the following players on either side.

| CLI name | Selection |
| --- | --- |
| `neural` | Network-guided search. Pass candidate files or run directories as positional arguments. Use `--reference PATH` for neural opposition. |
| `rust_a` | Current Rust A. This is the default for `--reference live`. |
| `contraction` | Strictly adjacent private ranks only. Rust A also bridges ranks spent in completed tricks. |
| `inference` | Rust search that weights legal hands using observed bids and card choices. |
| `uniform` | Rust search using uniform legal hands. |

For a Rust candidate use `--engine NAME` without any model paths. Choose
a Rust opponent with `--reference live --reference-engine NAME`. Stratified
sampling is available only in the [private position benchmark](../docs/EVALUATION.md#private-position-benchmark).
Archived match logs retain their original player names.

Timed matches default to 102 boards with equal clocks of one second per
card and 15 seconds per bid. The minimum is 100 boards and those clocks.
By default the bid clock is 15 times the card clock, capped at 120 seconds.
Use `--reference-clock CARD_MS BID_MS` to change only the live opponent's
clock. Forced actions skip search. Neural exchanges use the card clock.
Rust exchanges use fixed work. Clocks are targets and may overrun.

Use `--simulations N` for fixed work between two neural players. Matches
and training allocate four trials per bid for each card trial. A trial uses
one compatible deal up to a new decision for that seat or a settlement.
Neural trials and Rust tree visits measure different work.

## Separate match dashboard

Start `rl/.venv/bin/python rl/match_dashboard.py MATCH_DIRECTORY --boards 102`
in another terminal. Match the board count and write the evaluator's output
to `MATCH_DIRECTORY/games.jsonl`. Open the printed HTML file. Use one Rayon
thread per match and `--workers` for concurrent boards. One worker streams
individual games. Parallel workers publish completed boards in seed order.

Each board rotates the two candidates and two references through all four
seats. Their actual partnerships follow bidding. The two candidate scores
can cancel each other. Divide their board total by eight to get points
per candidate seat. The points gap between players is twice that mean.
A six-board cycle balances layouts. Uncertainty intervals resample complete
boards. The dashboard excludes incomplete boards from the totals.

With `--trace`, the match page and overnight report compare each chosen
bid or card's forecast with that seat's final points. Neural forecasts
include leaf estimates. The table excludes exchanges and forced moves.
Several forecasts can share one settlement. Use complete board results
for strength comparisons.

To follow a league, keep one frozen pair per subdirectory and run
`rl/.venv/bin/python rl/league.py LEAGUE_DIRECTORY --long --watch`.
The long-clock Bradley–Terry fit anchors Rust A at 1,500 Elo for the
1,000/15,000 ms clocks. Each complete board contributes one observation
and ties earn half credit. The fit identifies players by mode, checkpoint
digest and both clocks. It rejects duplicate matchups on the same seed
and mixed auction versions. Disconnected players remain unranked.
The approximate ranges use a 350 Elo standard deviation prior and may
understate uncertainty when pairs reuse boards. Keep four-player
tournaments separate from this scale.

## Follow the learning curve

After training starts, run
`uv run --no-sync python rl/progress.py "$D" --until-trained` in another
terminal. Open the printed path in a browser. The page refreshes every ten
seconds and becomes static after the final batch. Use `--watch` instead to
keep watching for match logs, or omit both flags to write a snapshot.
Use `--related PATH` to link to a second run directory. Each page shows
its own temperature and counts, with a link to the other run if supplied.
The page shows the training contract mix, points, relative Elo, uncertainty,
redeal rates and the recommendation for the last checkpoint in each table.
The cost calculator uses an editable example price and local throughput.

In runs with auction diagnostics the dashboard separates bids sampled during
training from the final contracts. Each non-forced bid records the sampled
action, the search favorite under the same noisy prior, how many visits the
sampled action received, and the bidder's eventual points. Rust returns this
trace separately from the training targets. Only batch totals are logged.
New training logs include the mean search visits shown on the dashboard
for Pass, Vraag and Meegaan. Each denominator counts all decisions where
that action was legal, even if it received zero visits.

The Abondance table reports 9, 10, 11 and 12 separately. Each level counts
once per legal decision. Visits sum across suits. Predicted bid counts sum the
individual suit probabilities after applying temperature, including actions
never picked. First choice includes searches where training picked something
else. Compare levels using these columns alongside actual bids and final
contracts. A lower level can lose to a higher bid or a turned-suit raise.
Older logs that pooled bid levels remain explicitly labelled.

The results table splits voluntary contracts by whether the exact bid that
stood was the search favorite. Joined Vraag uses the partner's decision,
and Vraag alone uses the asker's final choice. Every simultaneous declarer
contributes their own result. Compulsory declarations appear in the full
contract table only. Both columns include exploration during search.

The Rust `rl_training_outcomes` function also returns the final declarers'
settlements, separately from bids. This includes compulsory calls, the
winning Abondance level after any overcall and every independent declarer.
Use `rl_self_play` for examples without auction diagnostics.

- Compare the first and latest non-overlapping windows of up to 128
  batches each. Redeals split into four passes and an unjoined asker
  declining. Track payouts per declarer alongside frequency. Avoid treating
  a reduction in redeals on different deals as proof of better bidding.
- Each Vraag is either joined, outbid, declined or accepted alone. A higher
  bid can still replace a joined Vraag. Several players can consider Meegaan.
  Earlier passers can join, pass or raise. The dashboard counts their
  return turns separately and reports the mean settlement of returning
  partners, including deals where the partnership was overbid.
- The favorite column asks how often a **sampled** action was also the one
  search preferred. It does not estimate a win rate. Lower-ranked actions
  can still be sampled.
- Contract counts include games reaching settlement. Success and points
  use individual declarers of the final contract. A partnership counts
  once and shows points per partner. The recent share uses 64 batches.
  The join rate counts each request once. The decline rate divides by
  actual play-alone decisions, excluding raises and all-pass deals.

Older runs can include sampled results in `verified-outcomes.json`.
The dashboard labels these samples and prefers complete results.

Use one directory per training run. Put only its `training.jsonl` and
`evaluate.py` match logs there as JSONL. The dashboard combines disjoint
deal seeds across files for identical checkpoint paths, modes and clocks.
Use consistent paths and fresh blocks of six boards when extending a run.
It ignores unfinished boards and rejects duplicate rotations. Keep identical
seed ranges across candidates to compare their curves on the same deals.
The numbered weights count deals since the start of this run, even when
initializing from other weights.

## What learns

The [AlphaZero](https://arxiv.org/abs/1712.01815) ingredients are a masked
policy, scalar value, prior-guided search, self-play and training on visits
and final returns. Wiezen has four private hands. This prototype adapts
[single-observer information-set search](https://eprints.whiterose.ac.uk/id/eprint/75048/1/CowlingPowleyWhitehouse2012.pdf).
It has no equilibrium or optimality guarantee.

- The 1,024 binary inputs cover the acting hand, public ownership, played
  cards, current trick, voids, bid actions by seat, roles, contract and
  scores in tricks. The representation compresses earlier action order.
  Card and request ids share 0–51. Bids, solo acceptance, decline and
  keeping the turned card use 52–82. Illegal actions are masked.
- A hidden ReLU layer of width H feeds 83 policy logits and a scalar
  value. Parameter count is 1,109 × H + 84. Start at 64 (71,060), then
  test 128 (142,036) and 256 (283,988) under identical clocks. PyTorch
  handles gradients and AdamW. The Rust forward pass sums active input
  columns and computes only legal logits. Tests compare it with PyTorch.
- The observer resamples unknown hands once per trial. Each simulated
  opponent samples the network policy from their own view. Only the
  observer uses tree statistics in that trial. At the real table every
  neural seat gets its own search. At later observer turns, pool by
  observation within that decision, with at most 16,384 additional nodes.
  Auction choices constrain legality but do not reweight hidden hands.
- With `RANK_GROUPING="winning_signals_v2"`, a winning run headed by the
  highest live rank stays separate in second and third hand at the decision
  boundary. Earlier `completed_tricks_v1` always grouped these cards.
  Both versions combine the
  network's legal probabilities for each [private card group](../docs/ARCHITECTURE.md#shared-decision-path)
  before search. PUCT has one edge per group at the root and later observer
  nodes. Use the lowest legal ID internally. Public replies, self-play and
  match actions sample uniformly in the chosen group with separate seeded
  randomness. Keep exchange requests distinct. The exported network,
  `rl_predict`, feature layout and action IDs stay unchanged.
- Use PUCT to select by mean return plus 1.5 × prior × √(visits + 1)
  / (edge visits + 1). Use the node's value for an unvisited edge. At the
  first unseen decision for the same observer, stop and back up that
  seat's predicted value. If the payouts are already fixed, use actual
  seat points divided by 30. A trial can reach settlement before another
  decision, especially late in play. There is no separate rollout after
  evaluating a leaf. Using the same observer avoids treating an opponent's
  gains as the negative of the observer's gains in a four-player auction.
- During training, mix the root prior with 25% Dirichlet noise (parameter
  one per searched option), then sample using the temperature for that phase.
  Matches use the original prior and take the most visited action, breaking
  ties on return. Opponent policy draws and hidden deals remain stochastic.
  Replay divides a group's visit fraction equally across its original
  legal IDs. Training uses masked cross-entropy against those targets and
  mean squared error against the acting seat's final settlement. Forced
  moves produce no examples. A full self-play game still supplies the
  final score for training.
- The [table rules](../docs/RULES.md) govern bidding, forced leads, public
  hands and exact scoring. Like the current tournament, the dealer makes
  at most one exchange request. A co-declarer refuses and the dealer keeps
  the card. Manual play supports further requests. A redeal is one neutral
  training episode. A fresh shuffle starts the next episode.

The search family is called `observer_puct_v1` in the logs. Record
the rank grouping marker and exact build separately. Start a fresh run
when target generation changes. The
[original pilot](PILOT.md) used the retired search with full continuations.
Rebuild the RL wheel after upgrading. Old weights still load, but an
evaluation with a different search is a different player.

## When to add a stronger MCTS opponent

The evaluator reports a recommendation after each checkpoint. The following
screening thresholds are engineering choices. A board counts as a win if the
candidate pair outscores the reference pair over all four rotations.
A high positive-settlement rate alone can reflect easy defense.

1. Complete at least 100 boards in blocks of six, including at least 30
   decisive boards. Ties still count in points and Elo.
2. Require at least 70% wins among decisive boards and a lower endpoint
   above 50% for the two-sided 95% Wilson interval.
3. Require a positive lower endpoint for the 95% paired board bootstrap
   interval on points per seat. For constant differences use that difference.
4. If all checks pass, add an opponent. Compare multiple frozen candidates
   against both references on identical boards. Keep the candidate clocks
   fixed. For neural opponents change `--reference` to a stronger checkpoint.
   For live Rust A, try giving only A more time. Verify it actually makes
   the matchup harder. Confirm on fresh boards before adopting a new baseline.

Use the same boards and fresh output paths for overlapping comparisons.

The program recommends a comparison and never silently increases runtime.
Keep separate rating curves per opponent and budget. A change in reference
can move relative Elo even with identical candidate weights. The overlap
shows how the same checkpoints fared on both scales. Repeated looks on
the same boards are exploratory and do not provide independent validation.

## Training tools

### Continuous local training

To follow a running curriculum experiment and continue after its final
checkpoint, use a fresh destination and leave this process running.

```sh
RAYON_NUM_THREADS=4 rl/.venv/bin/python rl/continuous.py "$D" "$D-continuous"
```

Open the destination's `index.html` to follow the current block. Each new
block trains on 131,072 ordinary deals plus practice, with 48 card trials,
192 bid trials, bid temperature 0.5 and learning rate 0.001. The weights
carry over. The optimizer, replay and start archive restart between blocks.
New deal seeds start at 2⁴⁰ plus the cumulative ordinary deal count. The
runner stops on a failed child or below 5 GiB free before a new block.
Schedule frozen evaluations separately so training never waits for a match.

To reload dashboard code between rule versions, use `--resume` with the
current block as the first argument and its parent as the second. Run one
supervisor per output directory. The active trainer finishes with the rules
it loaded. The following block loads the newly installed wheel.

### Repeatable paired-trump check

```sh
RAYON_NUM_THREADS=1 rl/.venv/bin/python rl/calibration.py "$D" --output "$D-calibration.jsonl"
```

This reuses the 256 fixed practice IDs from the diagnostic in RESULTS.md.
The value is read from the opener's observation before any play, followed
by Rust self-play on the same deal with two trump choices. A positive
estimate on a loss and a missed win are counted separately. These are
realized outcomes from a policy, not labels of optimal play. Keep this
output outside the training log directory. Check on unseen ordinary hands
as well, since repeatedly inspecting this set makes it a development set.

### Widen a frozen network

With `--start`, omitting `--width` keeps the checkpoint width. A larger
value initializes additional hidden units with random input weights and
zero outgoing weights. This preserves the initial legal policy and value
up to rounding. All columns train normally afterward. Shrinking would
discard learned weights and is rejected. Fresh runs default to 64 units.

For example, add `--width 80` when continuing from a 64-unit checkpoint.
Compare both models on independent deals and measure search speed at the
same clock before adopting a wider model.

### Check whether the network can distinguish positions

```sh
RAYON_NUM_THREADS=1 rl/.venv/bin/python rl/activity.py "$D" "$D-next" --output "$D-activity.jsonl"
```

The first model plays the same 512 ordinary deals for every comparison at
48 card trials and 192 bid trials. Each model sees the resulting private
observations. The report groups voluntary decisions by phase, contract and
role, including every independent declarer. Use `--seed` and `--games` for
a fresh sample. Each row counts decisions, not independent boards.
When all hidden units are inactive the value reduces to one constant
and only the biases and legal mask distinguish policy outputs. Search
can still distinguish payouts. Compare mean absolute error in seat
points alongside activity. The first model supplies all target scores.
Treat this as a representation check, separate from playing strength.

### Clockwise self-play and suit augmentation

Training checks the native auction version before opening a run. Every new
bid or turned-suit raise reopens three clockwise responses. Accepting an
invitation uses one response. The relative primary and dealer features
locate the acting seat in the response window. The same Rust table supplies
legal actions, self-play, practice and evaluation. Historical checkpoints
can initialize weights but their results belong to a separate rating pool.

Curriculum runs default to `--suit-augmentation`. On each replay update a
uniform permutation of clubs, diamonds and spades maps every suit-dependent
feature, legal mask and policy target together. The identity has probability
1/6. Hearts stay fixed for Troela. The scalar seat settlement, real game,
network dimensions and inference costs stay unchanged. A separate random
stream keeps replay selection paired with `--no-suit-augmentation` controls.
This is experimental. Watch both policy loss and settlement error on unseen
deals before interpreting the rated results.

### CPU inference and training provenance

Runs record `native_sha256` in settings so an experiment can identify the
loaded PyO3 binary even when an existing worker remains pinned to an earlier
build. Keep the current worker and each rated match on its loaded engine.
The next block can load an updated extension between batches of deals.

For the 64-unit network the Rust forward pass uses a fixed-size stack buffer
for hidden activations. All other widths still use a dynamically sized
buffer. Both paths share the same sparse input accumulation, masked policy
and seat value. The PyTorch parity test covers both widths.

## Residual pilot (offline only)

The trial uses a smaller [AlphaZero-style residual network](https://arxiv.org/pdf/1911.08265#page=14).
It keeps the known rules and the existing observer search. The 4 × 13
grid represents suits and ranks. Thirteen card planes and sixteen broadcast
context channels feed four two-convolution residual blocks of width 40.
Separate heads predict the masked policy and a bounded seat value in
units of 30 points. The value range is ±150 points. Suit augmentation
preserves hearts. A rectangular grid gives suits artificial neighbours,
so check generalization on unseen deals and track the bidding errors.

Start with demonstrations, then train against both the learner and a
frozen player, following [bridge imitation and policy iteration](https://arxiv.org/abs/2011.14124).
Use terminal seat returns as the learning signal, related to
[Monte Carlo training in DouDizhu](https://proceedings.mlr.press/v139/zha21a.html).
The searched archive contains selected actions and payouts. It cannot
provide unrecorded search visit distributions or counterfactual values.
Rust distributes the selected class over equivalent physical cards and
checks the entire legal trace and four final scores. Fresh games supply
learner search distributions at its own turns. Keep hidden cards out of
the network, including during simulated replies.

Run from the root with a new directory. Each line in games.txt is one
synthetic deal seed, four absolute final scores and the physical action
IDs in order. Use the 32/8 mixed-table archive in original order.
Keep each board's four rotations together. The first 306 deals train
the model and the remaining 102 measure transfer. These are development
data from earlier work. Do not select training duration on their results.

```sh
rl/.venv/bin/python rl/hybrid.py games.txt OUTPUT
rl/.venv/bin/python rl/hybrid.py match OUTPUT 24
```

The first checkpoint uses 600 updates of 128 examples. Each of four
subsequent generations freezes its network for eight self-play and
eight mixed games, with 4 trials for cards and 16 for bids. Rust A
uses 16 bidding and 4 play sweeps. Each of 12 updates per generation
takes 64 demonstrations, 32 self-play examples and 32 learner examples
against Rust A. Oversample bid positions within each source. Compare
cross-entropy and absolute seat error on the same held-out observations.
Then pair checkpoints on fresh deals against Rust A. Treat all four
rotations as one observation. Count redeals and report uncertainty.
This pilot tests feasibility. More updates and extra data are confounded,
and model strengths have different search budgets. These checkpoints
require the separate training driver and cannot be loaded by Practice.

### Continuous residual training

From rl/ run `.venv/bin/python residual_league.py games.txt parent.safetensors OUT [stop_after_games]`
with the same synthetic replay as the pilot. Use a fresh directory or resume
the same trusted run with the same code, inputs and native binary. The optional
stop is cumulative, rounded up to 16 games. The worker replaces its model,
AdamW and RNG recovery file together after every 16 games. It starts with
fresh optimizer state at 0.0003. One update batch contains 64 archived
examples, 32 from self-play and 32 from learner seats at mixed tables.
Every 8 self-play and 8 mixed games give 12 updates.

On mixed tables two seats play the network and two play independent Rust
policies. Over 240 games each seat faces a balanced assignment of ordinary
Rust A and biases toward Pass, Vraag, Meegaan and higher contracts. Each
bias chooses the best matching confirmed finalist within 1.5 estimated seat
points of first place. This exploratory tolerance can admit mistakes.
The network sees the public actions without any style label. Counts record
auction decisions, deviations, ask opportunities, asks, join opportunities
and joins per style. This adapts the biased continuation strategies in
[Pluribus](https://noambrown.com/papers/19-Science-Superhuman.pdf#page=4)
to opponent sampling. It does not establish how humans bid.

At 64 training games run a six-deal smoke test per opponent. Every 512 games
save a model and evaluate against Rust A (24 fresh deals) and the ordered
bidder (12 fresh deals, excluded from online training). Compare current and
starting networks with exploration off, identical deals and four rotations.
The point change per neural seat uses a paired bootstrap over deals.
Repeated intervals are descriptive. Keep redeals and inspect raw settlements
in matches-*.jsonl. Rust now uses 32 bid and 8 card sweeps in both mixed training and
evaluation. The learner stays at 16 bid and 4 card simulations. Trials
and sweeps cost different amounts. Start in a new directory with a frozen
network from the earlier run as the parent. The earlier 16/4 Rust run
uses revision 5177351, separate seeds and its own optimizer state. The archived holdout tracks imitation and value error. Neither
it nor these small panels qualify a network for live play. Confirm a frozen
candidate on independent deals at matched clocks first.
