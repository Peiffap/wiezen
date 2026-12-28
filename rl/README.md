# Experimental PyTorch player

This folder owns learning and evaluation. The [Rust module](../rust/src/rl)
owns self-play, search and CPU inference alongside the existing rules. The
manual assistant uses Rust A. Practice shares the tournament policies and
can load frozen networks directly. Streamlit has no PyTorch dependency.
No language model, remote service, game history or cloud account is used.

## Install alongside the app

Run the following from the repository root with uv, Python 3.11 and Rust.
Use a wheel so the experimental extension stays in the isolated environment.

```sh
uv venv --python 3.11 rl/.venv
uv pip install --python rl/.venv/bin/python -r rl/requirements.txt
rl/.venv/bin/maturin build --release --locked --features rl,pyo3/extension-module --interpreter rl/.venv/bin/python -o rl/.venv/wheels
uv pip install --reinstall --no-deps --python rl/.venv/bin/python rl/.venv/wheels/*.whl
(cd rl && .venv/bin/python -m pytest -q)
uv run --no-sync cargo test --release --locked --features rl --manifest-path rust/Cargo.toml
```

The Intel Mac pilot ran PyTorch 2.2.2 with NumPy 1.26.4. Other platforms
can use newer PyTorch. The Rust kernel has no libtorch dependency.
Use `rl/.venv/bin/python rl/train.py` from the root as shown. Running
Python interactively from the root can import the app's extension instead.
Rebuild and reinstall the wheel after native changes.

See [the neural search pilot and follow-up training](RESULTS.md) for measured results.

## Train and evaluate

### Train from the latest weights

Use a fresh output directory for each run. To continue from a run directory,
`--start` selects its highest numbered, fully written checkpoint. Pass an
exact file to branch from a different model. Omit `--start` only to initialize
a new network. The following example continues the first neural search pilot.

```sh
D=tournament_results/az-continuation
RAYON_NUM_THREADS=6 rl/.venv/bin/python rl/train.py --start tournament_results/az-314159 --rounds 512 --games 64 --simulations 48 --save-every 64 --lr 0.001 --output "$D"
```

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

### Evaluate sparingly

Keep evaluation separate from training. After a substantial update, first
compare with the strongest credible previous run at the same budget. Use
`--reference` with that directory to select its latest published weights,
or name an exact checkpoint if a stronger one is known. The evaluator freezes
the weights once for the entire match and logs the resolved filename.
Use fresh output paths. Skip untrained opponents and repeated checks on
every saved file. When an external comparison is warranted, use Rust A.

- `--device cuda` or `mps` moves gradient updates. Self-play and inference
  still run on CPU. Measure end-to-end speed before paying for accelerators.
- Timed matches require at least 100 boards, 1,000 ms per card and
  15,000 ms per bid on each side. Defaults are 102 boards and those
  clocks. By default bidding gets 15 times the card clock, capped at
  120 seconds. For the app clocks use
  `--card-ms 9000 --bid-ms 30000`. Timed evaluations use the same nominal
  clocks on each side by default. Forced actions skip search. Rust A retains its
  normal scheduling reserve, single retry on an empty search and fixed
  exchange routine. Neural exchanges use the card clock. The network
  cancels unfinished trials. Time checks cannot guarantee hard deadlines.
- Fixed-work comparisons are between networks only. Training and fixed-work
  matches allocate four search trials per bid for each trial
  allocated to play. A trial uses one compatible deal until the next
  new decision for the same seat or an exact settlement.
  This unit differs from both CPU time and Rust A's tree visit count.
- Use one Rayon thread per match and `--workers` for concurrent boards.
  Serial mode streams games immediately. Concurrent mode writes complete
  boards in order. Board scores compare the two candidate seats with two
  reference seats, four rotations per deal. These are comparison groups,
  and partnerships still follow the auction. Six boards balance seat orders.
  JSONL stores game scores, clocks and visits. Neural trials and Rust
  tree visits represent different units of work.

## Separate match dashboard

For one frozen neural player against live Rust A with equal clocks, use
a fresh directory. Start the dashboard in a second terminal with the
same directory and board count. Training can continue during the match.
Concurrent training can change the work completed under a fixed clock.

```sh
D=tournament_results/league-1000/neural-19100001
mkdir -p "$D"
git rev-parse HEAD > "$D/revision"
RAYON_NUM_THREADS=1 rl/.venv/bin/python -u rl/evaluate.py --reference live --boards 102 --workers 1 --seed 19100001 --output "$D/games.jsonl" tournament_results/az-625455/0020480.safetensors > "$D/run.log" 2>&1
# In another terminal
rl/.venv/bin/python rl/match_dashboard.py tournament_results/league-1000/neural-19100001 --boards 102
```

Open the printed `index.html`. Complete boards appear in seed order.
Each board rotates all four players through every seat once. The two
neural seats together score the points shown for a game. Partnerships
follow bidding, so the two seats can be on opposite sides and cancel.
Dividing a board's neural total by eight gives mean points per neural
seat. The difference between policies is twice that mean. All intervals
resample entire boards. 102 boards cover 17 complete cycles
of six layouts. The dashboard shows unfinished rotations outside the totals.

With `--trace`, the match page and overnight report compare the forecast
for each chosen bid or card with that seat's final points. For neural
search this is the mean return of completed trials through the selected
root action, converted to points. This includes network leaf estimates.
The table excludes exchanges and forced moves. Missing estimates from
older builds count toward coverage only. Longer games contribute more
decisions, and several decisions can share the same outcome. Use the
paired board results for strength comparisons.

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
`rl_self_play` and `rl_training_batch` retain their existing interfaces.
Rebuild the isolated wheel before training.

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

The active run that began at seed 363311 predates complete settlement
logging. Its `verified-outcomes.json` contains only the missing Troel,
Troela and Abondance statistics from a sample of 64 deals starting at
each saved checkpoint. To reproduce a batch, load its numbered weights,
run `rl_training_outcomes` from the run seed plus the checkpoint's deal
count with the recorded budgets and temperature 1. Sum the four levels
for historical pooled Abondance bid counters. Compare the contract histogram,
number of training decisions and all original auction counters before
including the result. The dashboard labels these samples explicitly.
Complete results take precedence, so no sample is counted twice.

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
- Use PUCT to select by mean return plus 1.5 × prior × √(visits + 1)
  / (edge visits + 1). Use the node's value for an unvisited edge. At the
  first unseen decision for the same observer, stop and back up that
  seat's predicted value. If the payouts are already fixed, use actual
  seat points divided by 30. A trial can reach settlement before another
  decision, especially late in play. There is no separate rollout after
  evaluating a leaf. Using the same observer avoids treating an opponent's
  gains as the negative of the observer's gains in a four-player auction.
- During training, mix the root prior with 25% Dirichlet noise (parameter
  one per legal action), then sample using the temperature for that phase.
  Matches use the original prior and take the most visited action, breaking
  ties on return. Opponent policy draws and hidden deals remain stochastic.
  Replay trains masked cross-entropy against the normalized visits and
  mean squared error against the acting seat's final settlement. Forced
  moves produce no examples. A full self-play game still supplies the
  final score for training.
- The [table rules](../docs/RULES.md) govern bidding, forced leads, public
  hands and exact scoring. Like the current tournament, the dealer makes
  at most one exchange request. A co-declarer refuses and the dealer keeps
  the card. Manual play supports further requests. A redeal is one neutral
  training episode. A fresh shuffle starts the next episode.

The current search is called `observer_puct_v1` in the logs. The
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

For example, to compare the same neural candidate against two Rust clocks,
run both commands with the same seed and fresh output paths.

```sh
M="$D"
rl/.venv/bin/python rl/evaluate.py --reference live --boards 102 --seed 19101001 --output "$D/a1000.jsonl" "$M"
rl/.venv/bin/python rl/evaluate.py --reference live --reference-clock 2000 30000 --boards 102 --seed 19101001 --output "$D/a2000.jsonl" "$M"
```

The program recommends a comparison and never silently increases runtime.
Keep separate rating curves per opponent and budget. A change in reference
can move relative Elo even with identical candidate weights. The overlap
shows how the same checkpoints fared on both scales. Repeated looks on
the same boards are exploratory and do not provide independent validation.

## Playing directly from the learned policy

Use `--policy-only` for a candidate that makes exactly one forward pass
per non-forced decision. It sees the acting seat's features and the legal
actions, picks the highest policy probability and keeps the first legal
action on a tie. No hidden deal is sampled. The value output is unused.
Training and the default search player are unchanged. Rebuild the isolated
wheel before using this flag.

To isolate the effect of search, use the same frozen weights on both sides.
Here only the reference uses 48 trials per card decision and 192 per bid.
With `--reference live`, only Rust A uses its clock. JSONL records both modes
and zero visits for direct decisions.

```sh
M="$D"
rl/.venv/bin/python rl/evaluate.py --policy-only --reference "$M" --simulations 48 --boards 120 --workers 4 --seed 907611 --output /tmp/wiezen-direct.jsonl "$M"
```

Run the example on a completed training directory so the weights stay fixed.

### Continuous local training

To follow a running curriculum experiment and continue after its final
checkpoint, use a fresh destination and leave this process running.

```sh
RAYON_NUM_THREADS=4 rl/.venv/bin/python rl/continuous.py tournament_results/az-practice-703279 tournament_results/az-factory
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

### Rust paired v1

The optional paired player uses the same auction and small or late card
search as Rust A. With at least four legal cards on tricks 1–9, it
records a frozen model's point estimate at the acting seat's next turn
after two tricks. It continues the same private-search trajectory through
settlement. Only full payouts rank the cards.

After eight common deals each estimator protects its top half and any
card whose paired deficit to its leader does not exceed two estimated
standard errors, or has fewer than four unequal outcomes. Only a card
that fails both checks is paused. Every eighth deal tests all cards again
and can restore them. The margin guides work allocation. Repeated looks
and choosing a leader from the same data preclude a 95% guarantee.
A decision with fewer than eight completed draws has no exclusions.

```sh
D=tournament_results/paired-pilot
mkdir "$D"
RAYON_NUM_THREADS=1 rl/.venv/bin/python rl/evaluate.py --engine paired --reference live --boards 102 --workers 1 --seed 19102001 --output "$D/games.jsonl" tournament_results/az-practice-703279/0004096.safetensors > "$D/run.log"
```

Use `rl/match_dashboard.py "$D" --boards 102` with the RL Python to follow
the run. Each row includes weight fingerprints and counts per seat.
Short readings reuse the full trajectory. Skips count evaluations omitted
on accepted deals. A restoration is a formerly paused card admitted again.
Use `--reference-engine paired --reference PATH` for a frozen paired
opponent.

### Rust adaptive v2

Use `--engine adaptive` or `--reference-engine adaptive`. This adds a
third possible allocation between a full continuation and a skipped
card. After four full comparisons, trailing cards can receive only a
two-trick evaluation on alternating draws. The choice to cap depends
on earlier common draws, before seeing the new deal. Leading cards
continue to settlement. Only complete full comparisons contribute to
the paired settlement margin, and only actual settlements enter each
card's final point estimate. Every eighth draw forces a full comparison.

The paired margin is the mean lead in seat points divided by the
estimated standard error of paired differences. V2 uses a threshold
of `sqrt(4 + ln(short_draws / 4) + 8 / full_draws)`, with counts for
common draws only. This exploratory schedule is more conservative than
v1 at small counts and widens with repeated looks. It has no guaranteed
confidence coverage. Compare the number of capped and skipped actions,
restorations, and actual board points on new deals. A high count of
omitted continuations alone cannot establish an improvement.

### Long-running comparisons

Use the separate RL wheel for all experiments, including Rust-only
challengers. For [incumbent v1](../docs/EXPERIMENTS.md#incumbent-v1)
use `--engine incumbent` without weights. Both sides use Rust A bidding.
Use a fresh seed range and a new subdirectory for each matchup. Each
directory holds one frozen pair. Run the two watchers in separate
terminals, with the same D for the match dashboard.

```sh
D=tournament_results/league-1000/incumbent-v1-18000401
mkdir -p "$D"
git rev-parse HEAD > "$D/revision"
RAYON_NUM_THREADS=1 rl/.venv/bin/python -u rl/evaluate.py --engine incumbent --reference live --boards 102 --card-ms 1000 --bid-ms 15000 --workers 1 --seed 18000401 --output "$D/games.jsonl" > "$D/run.log" 2>&1
rl/.venv/bin/python rl/match_dashboard.py "$D" --boards 102
rl/.venv/bin/python rl/league.py tournament_results/league-1000 --long --watch
```

The Bradley–Terry fit gives one observation to a whole four-rotation
board and half credit to a draw. Rust A at 1000/15000 ms anchors 1,500.
The older `tournament_results/league` without `--long` uses Rust A at
100/2500 ms. Its ratings are on a separate scale.
Players are identified by engine version, weight digest when relevant,
and both clocks. Change the mode name when altering a player's policy.
Old logs without a digest require the original file. Equal model weights
in different directories are one identity. The fit rejects a repeated
pair on the same seed, including reversed colors. Use new seeds on
rematches. Sharing boards across different pairs is useful for diagnostic
comparisons but correlates results. The approximate 95% ranges use the
inverse curvature of the fit with a 350 Elo standard deviation prior and
can understate uncertainty. Groups without an anchor path stay unranked.
The comparison table also gives direct point and Elo differences for
each match with 95% bootstrap intervals over complete boards. A match
uses one auction version throughout. Keep logs without a version in a
separate historical pool. The league rejects mixed versions.
Four-different-player tournaments remain separate from this scale.

Reserve most compute for training and development. Leave at least
131,072 ordinary training deals between routine matches and target
less than 15% benchmark CPU time over the long run. Use one worker,
one matchup at a time and fresh boards. Rotate frozen neural and Rust
challengers against the anchor and replay older versions periodically.
Check board points, uncertainty, throughput and forecast calibration
before promoting a player.

### Repeatable paired-trump check

```sh
RAYON_NUM_THREADS=1 rl/.venv/bin/python rl/calibration.py tournament_results/az-practice-703279/0049152.safetensors --output /tmp/wz-check-49152.jsonl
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

For example, to test 80 units against the first 8,192 ordinary deals of
the block starting at 528,384, use the same parent and training seeds.
Keep experiment outputs separate from the controller. Check both models
on independent deals and measure search speed at the same clock before
adopting a wider model.

```sh
RAYON_NUM_THREADS=2 rl/.venv/bin/python rl/train.py --start tournament_results/az-factory/after-397312/0131072.safetensors --output tournament_results/az-width80-528384 --width 80 --rounds 128 --save-every 64 --games 64 --seed 1099512156160 --curriculum --simulations 48 --bid-temperature 0.5 --lr .001
```

### Check whether the network can distinguish positions

```sh
RAYON_NUM_THREADS=1 rl/.venv/bin/python rl/activity.py tournament_results/az-practice-703279/0065536.safetensors tournament_results/az-factory/after-397312/0131072.safetensors --output /tmp/wiezen-activity.jsonl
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

### Isolating bidding in the next comparison

Use `--engine auction --reference live --reference-engine incumbent`
with the long-clock runner and a new seed range to compare v2 against v1.
Neither needs weights. Omit `--reference-engine incumbent` for Rust A.
This comparison holds table play fixed and changes bidding as documented
in [the experiment plan](../docs/EXPERIMENTS.md#incumbent-v2-during-bidding).
Continue the first v1 match to completion before scheduling this one.

### Clockwise self-play and suit augmentation

Training checks the native auction version before opening a run. Every new
bid or turned-suit raise reopens three clockwise responses. Accepting an
invitation uses one response. The relative primary and dealer features
locate the acting seat in the response window. The same Rust table supplies
legal actions, self-play, practice and evaluation. Historical checkpoints
can initialize weights but their results belong to a separate rating pool.

Curriculum runs now try `--suit-augmentation`. On each replay update a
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

Compared with the wheel built from `0318ee8`, alternating one-thread trials
using the same 1.8M weights and seeds produced identical examples and payouts
in both search phases. The first 16 pairs of 32 deals gave median throughput
+6.9% (13 pairs faster). On fresh seeds with reversed starting order, 20
pairs of 64 deals gave +4.9% (16 pairs faster). Each deal used 48 trials per
card and 192 per bid. This measures Rust self-play generation. Optimizer
work, strength under a clock and Elo need separate measurements.

### Rank contraction in the timed league

Use `--engine contraction --reference live` with `--trace` to compare
Rust A with and without contraction. Both are weightless. Use
`--reference-engine contraction --reference live` to put the variant on
the reference side. Mode 5 calls the same Rust A paths as the practice
opponent named `contract_ranks`. It groups consecutive private ranks
within a suit during bidding simulations, exchange search and card play.
Public ranks break runs. Every original legal card remains selectable.

The `grouped_cards` counter totals root cards that reuse another card's
estimate. Completed continuations and eliminated candidates count only
the searched representatives. Inner searches contribute to tree visits.
See [the evaluation design](../docs/EXPERIMENTS.md#rank-contraction-in-the-reopening-league).
