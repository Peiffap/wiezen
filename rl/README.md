# Experimental PyTorch player

This folder owns learning and evaluation. The optional [Rust module](../rust/src/rl)
owns self-play, search and CPU inference alongside the existing rules. The
Streamlit application continues to use Rust A. It has no PyTorch dependency.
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

## Train and evaluate

Each run needs a fresh output directory and each evaluation a fresh log.
Training reports one line per update round. For the larger pilot set
`--rounds 256 --save-every 32`. The commands below run the short pilot.

```sh
D=tournament_results/rl-example
RAYON_NUM_THREADS=5 rl/.venv/bin/python rl/train.py --rounds 32 --games 64 --simulations 24 --save-every 4 --output "$D"
rl/.venv/bin/python rl/evaluate.py --reference "$D/0000000.safetensors" --boards 60 --seed 800101 --simulations 48 --output "$D/curve.jsonl" "$D/0000256.safetensors" "$D/0000512.safetensors" "$D/0001024.safetensors" "$D/0002048.safetensors"
rl/.venv/bin/python rl/evaluate.py --reference live --workers 4 --boards 6 --seed 807925 --card-ms 100 --output "$D/live.jsonl" "$D/0002048.safetensors"
```

- `--start PATH` initializes from weights. Use fresh seeds. AdamW state
  and replay start empty. SafeTensors stores weights only.
- `--device cuda` or `mps` moves gradient updates. Self-play and inference
  still run on CPU. Measure end-to-end speed before paying for accelerators.
- `--card-ms 250` gives 6.25 s per bid. For the app clocks use
  `--card-ms 9000 --bid-ms 30000`. Timed evaluations use the same nominal
  clocks on each side. Forced actions skip search. Rust A retains its
  normal scheduling reserve, single retry on an empty search and fixed
  exchange routine. Neural exchanges use the card clock. The network
  cancels unfinished trials. Time checks cannot guarantee hard deadlines.
- Fixed-work comparisons are between networks only. Training and fixed-work
  matches allocate four search trials per bid for each trial
  allocated to play. A trial follows one compatible deal until settlement.
  This unit differs from both CPU time and Rust A's tree visit count.
- Use one Rayon thread per match and `--workers` for concurrent boards.
  Serial mode streams games immediately. Concurrent mode writes complete
  boards in order. Board scores compare the two candidate seats with two
  reference seats, four rotations per deal. These are comparison groups,
  and partnerships still follow the auction. Six boards balance seat orders.
  JSONL stores game-level scores, clocks and neural trial counts. A zero
  trial count for live A means its different work unit is omitted.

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
- Probe unvisited actions first, then select by mean return plus
  1.5 × prior × √(visits + 1) / (edge visits + 1). At a new observer
  node, blend its value at 25% with 75% of a full policy continuation.
  Use the exact payout when the game ends first. There is no sign flip
  between seats. Each observer optimizes their own points divided by 30.
- Training samples the visit distribution after subtracting one initial
  probe per action. If all visits are probes, use the best available
  result. Matches take the most visited action, breaking ties on return.
  Replay trains masked cross-entropy and mean squared error against
  the acting seat's final settlement. Forced moves produce no examples.
- The [table rules](../docs/RULES.md) govern bidding, forced leads, public
  hands and exact scoring. Like the current tournament, the dealer makes
  at most one exchange request. A co-declarer refuses and the dealer keeps
  the card. Manual play supports further requests. A redeal is one neutral
  training episode. A fresh shuffle starts the next episode.

See the [pilot results](PILOT.md) for the learning curve, contract coverage,
measured throughput, cost assumptions and limits of the strength estimate.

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
M=tournament_results/rl-example/0016384.safetensors
rl/.venv/bin/python rl/evaluate.py --policy-only --reference "$M" --simulations 48 --boards 120 --workers 4 --seed 907611 --output /tmp/wiezen-direct.jsonl "$M"
```

This example uses the larger pilot's 16,384-deal checkpoint. For the short
run above, substitute `0002048.safetensors`.
