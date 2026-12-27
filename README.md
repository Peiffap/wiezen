# Wiezen Assistant

A simple Streamlit app for tracking a family Wiezen game. The interface follows the table sequence:

1. Enter four player names, starting with yourself and moving left.
2. Select the dealer (defaults to you). After a completed game the dealer rotates one seat left.
3. Enter your 13 cards.
4. Record Troel/Troela declarations in clockwise order starting left of dealer; confirm the partner.
5. If there is no Troel/Troela, enter the dealer's turned-up card to set trump.
6. Record bidding in order, then enter cards as they are played.
7. Complete the score and rotate dealer. Abandon/redeal keeps the same dealer and applies no points.

## Run with uv

The simulation engine is being migrated incrementally to Rust. Install the stable
Rust toolchain first (for example with `rustup`), then build the Python environment
and native extension:

```bash
rustup toolchain install stable
uv sync
uv run streamlit run app.py
```

`uv sync` builds the PyO3 extension in release mode through maturin. The app keeps
a Python reference/fallback implementation, so a source checkout can still run
without the extension, but it will not get the Rust rollout speedup. Run Rust unit
tests with `cargo test --manifest-path rust/Cargo.toml --release`.

## Rust decision engine

The intended architecture is now Python for the Streamlit interface, persistence,
input validation and display; Rust owns the computational decision engine when the
native extension is installed. Python implementations remain available as a reference
baseline and fallback.

The native crate uses PyO3 for one coarse-grained call per decision and Rayon for
parallel independent samples. CPU-heavy native calls release the Python GIL.

### Native computation

- Typed `Suit`, `Rank`, validated `Card`, bounded `PlayerId`, 52-bit `Hand`,
  complete `Deal`, and four-play `Trick` types.
- Closed `AuctionPhase` and `BidAction` vocabularies, a validated `AuctionState`
  whose order must be the clockwise four-seat cycle from left of dealer, and a
  `ContractSpec` that rejects inconsistent partner, target, trump and forced-lead
  combinations before any terminal rollout.
- Closed `ContractKind` types; unknown contract labels are rejected at the Python/Rust
  boundary instead of silently falling through to a generic policy.
- Exact constrained hidden-deal sampling. A suit-allocation dynamic program counts
  valid completions and samples suit allocations proportional to their multinomial
  number of card assignments. This replaces randomized backtracking plus a finite
  MCMC burn-in; samples are uniform over deals satisfying the encoded hand-capacity
  and void constraints.
- Complete card recommendation pipeline (`recommend_fast`): hidden-deal sampling,
  bidding-history likelihood weights, candidate-to-end trick rollouts, weighted
  statistics, effective sample sizes and confidence-bound elimination.
- Complete auction decision pipeline (`auction_tree_advice_fast`): legal root actions,
  sampled opponent responses, first- and second-chance Vraag joining, terminal contract
  resolution, complete-game rollouts, zero-sum settlement and successive elimination.
- Contract settlement (`score_game_fast`) and contract utility are implemented in Rust.
- The auction search uses best-arm identification / successive elimination, not
  alpha-beta pruning. It shares sampled deals across actions and removes an action only
  when its upper confidence bound falls below the best remaining lower bound.
- The turned-up card is treated as known to the dealer during auction and card-play
  hidden-hand sampling. Known void suits and played cards are hard constraints.

The opponent bidding and card-play policies are still approximate behavioural models;
Rust makes their simulation faster, not optimal. The auction's confidence intervals
quantify Monte Carlo noise under those models, not real-world calibration error.

**Known rule-model gap:** the hidden-deal sampler does not yet fully condition on the
public card-composition implications of Troel/Troela declarations, and the auction
rollout does not yet enforce the partner's forced opening card in those contracts.
The live four-player tournament harness does enforce the forced card in actual play,
but the Troel/Troela decision estimates should be treated as provisional until that
conditioning is implemented and tested. This is a correctness task, not a speed task.

### Build and validate

Install stable Rust and `uv`, then run:

```bash
uv sync
cargo fmt --manifest-path rust/Cargo.toml -- --check
cargo check --manifest-path rust/Cargo.toml --release --all-targets
cargo test --manifest-path rust/Cargo.toml --release
cargo clippy --manifest-path rust/Cargo.toml --release --all-targets
uv run pytest -q
```

A GitHub Actions workflow runs these checks and a native four-player integration smoke
test on pushes and pull requests. The current development container does not include
`rustc`/`cargo` and has no access to the Rust distribution servers, so the new Rust
code has **not yet been compiled in this session**. Do not treat the CI workflow as a
passing build until it has actually run.

### Four-player Python-versus-Rust tournament

The tournament seats four agents in every game:

- Python, 100 ms per decision
- Python, 250 ms per decision
- Rust, 100 ms per decision
- Rust, 250 ms per decision

All four agents participate in the bidding phase as well as all card-play decisions.
Dealer/seat assignments rotate, and every configuration sees the same deal in each
game. Results include points, auction/card runtime and simulation counts.

After `uv sync`, run:

```bash
uv run python tournament_four_player.py --games 100 --output tournament_four_player_results.json
```

For a game-flow smoke test without Rust:

```bash
uv run python tournament_four_player.py --games 1 --python-only
```

A single game is not meaningful performance evidence. Use at least several hundred
paired games, inspect seat/dealer balance, and compare mean points with uncertainty
intervals before concluding that Rust is strategically stronger. At equal wall-clock
budgets, Rust should get more samples; whether that translates into better results is
an empirical question, not an assumption.

### Adaptive contract selection

During your auction turn, the **Monte Carlo contract selection** panel can spend up
to 30 seconds comparing the contracts you can legally overcall. It samples
complete hidden deals and plays each candidate to the end using the same
rollout engine as live card advice. Candidates share each sampled deal, making
their expected-score comparisons less noisy. It uses successive elimination:
after an initial batch, contracts whose 95% upper confidence bound is below
the best candidate's lower bound stop receiving compute. Promising contracts
continue receiving simulations until the decision is clear or the time budget
expires.

Trump handling follows the game rules: Vraag is evaluated only with the
already revealed turned-up trump and is never tested in four hypothetical
suits. Abondance and Solo are evaluated across their selectable suits.
Solo slim is considered only when a turned-up card is available and retains
that card's suit. Miserie, Miserie op tafel and Piccolo are evaluated without
trump. If Troel/Troela has already been declared, the adviser instead evaluates
only the higher contracts that can overcall it; it does not invent the still
unknown forced trump. The adviser assumes you declare alone and does not model
whether another player will join your Vraag. Its confidence intervals quantify
simulation noise under the current heuristic, not real-world certainty.

### Auction-informed recommendations

The Monte Carlo adviser now conditions sampled hidden hands on the recorded auction.
A Vraag makes a hand with around five or more expected tricks more likely;
a Meegaan makes a hand with around three or more expected tricks more likely.
The likelihood curves are deliberately soft, so these rules of thumb never
exclude a deal outright. The adviser reports an effective sample size because
very uneven likelihood weights can make the nominal simulation count misleading.
This remains an approximate opponent model, not a solved Wiezen strategy.

### Strategy simulation budget

Card analysis uses a wall-clock budget of approximately 9 seconds. It continues
sampling valid hidden deals after its initial minimum sample count until that
budget is reached. Every candidate card is evaluated against the same sampled
deal, reducing comparison noise. All four simulated seats use the same
information-limited tactical rollout policy: it follows suit, recognises when a
partner is already winning, spends the cheapest useful winning card, and treats
Miserie/Piccolo differently from trick-taking contracts. This is a practical
heuristic opponent model, not a mathematically solved optimal Wiezen player.
The recommendation output reports the number of simulations and elapsed time.

Each candidate is evaluated over the **entire remainder of the hand**, not just
the current trick. The engine completes the current trick, then simulates every
subsequent trick until all cards are exhausted, and scores the resulting final
trick totals under the contract. A locally winning card can therefore rank lower
if its consequences damage the declaring side's eventual result. A regression
test asserts that every candidate evaluation accounts for all 13 tricks.

### Simulation performance

The rollout hot path uses precomputed card-rank/suit lookups and a single-pass
trick-winner comparison, rather than repeatedly allocating comparison tuples.
Candidate winning-card checks compare directly against the current winning card,
and each simulated hand precomputes its partnership/contract policy context once.
In a fixed-seed, 0.75-second mid-hand benchmark on the development runtime, this
increased sampled deals from an average of about 469 to 556 (+19%), while
returning the same top-ranked card in all three paired runs. This is a local
benchmark, not a guarantee of the same speedup on every machine or position.

### Expanded bidding and game review

- After the first complete bidding circuit, if someone asked and nobody joined,
  the app offers a second chance to players who passed. The second chance cycles
  clockwise from the asker, including players who passed before the asker spoke.
  If nobody joins, the asker explicitly confirms Vraag alone.
- During bidding, the native auction search compares Pass, Vraag, Meegaan and
  legal higher contracts. It samples hidden deals conditioned on the known hand,
  dealer's turned-up card and recorded Pass/Vraag/Meegaan decisions; then models
  future opponent responses, first- and second-chance joining, terminal contracts
  and full-game score. Opponent policies remain probabilistic heuristics, not
  empirically calibrated player models. The Python fallback is retained as a
  reference implementation and is less complete than the native path.
- **Game log & explanations** records completed games, the auction, played cards,
  final trick totals, bidding estimates and any card recommendations you analysed
  before playing. For each analysed decision it compares your chosen card with
  the highest-ranked alternatives and preserves the estimates from that moment.
- Game history is saved in `wiezen_game_history.json` beside `app.py`, so it
  survives app restarts on the same machine. Keep that file if you move the project.

### Interpreting the advice values

- **Expected utility** is the average contract settlement value across sampled
  hidden deals, in points per opponent under the app's current contract scoring
  model. It is not a probability or your total leaderboard change. For example,
  Vraag alone is worth +2 per opponent at exactly five tricks, +3 at six, and
  -2 at four; the simulation averages those outcomes, so fractional values are
  normal.
- **Success probability** is the weighted proportion of sampled deals where the
  declaring side fulfils the contract (positive utility). For a Misérie contract
  that means taking zero tricks; for Piccolo it means exactly one. It is not the
  chance of winning the current trick.
- These numbers are estimates from sampled deals and heuristic simulated players,
  not exact probabilities or solved optimal play.


## Live and post-game analysis

When it becomes the user's turn, the app automatically analyses the legal cards for up to 9 seconds. It reuses the result for that exact position rather than restarting on ordinary Streamlit reruns. A manual refresh is available if desired. Candidate evaluation uses shared sampled deals; after at least 120 paired deals, a card can be pruned from further evaluation only when a conservative empirical uncertainty interval places it clearly below another candidate. All legal cards remain visible in the results, including those pruned early.

The Game log offers a post-game analysis of every user decision. It reconstructs the timeline from the original user hand and all 52 recorded plays, then re-runs the information-set analysis using only information that was available at each decision. It also includes a separate hindsight diagnostic using the revealed deal to compare legal choices under the same heuristic rollout policy. Hindsight results are not fair-play recommendations: the exact opponents' cards were not knowable during the game, and the rollout policy is not a solved optimal player.

### Automatic scoring and persistent leaderboard

After the thirteenth trick, the app calculates the settlement automatically. It
uses the declaring side's combined trick total for partnership contracts and
the declarer's own trick total for solo contracts, then distributes the points
across all four seats using the family's scoring table. The score preview shows
each player's points for the game and projected cumulative total; there is no
manual points field. The game log stores each game's exact four-seat score
changes. On startup, the leaderboard is rebuilt from that log, including
backward compatibility with earlier records that stored `points_per_opponent`.
Malformed or incomplete historical entries are skipped rather than silently
changing the totals.

## Agent tournament benchmark

`tournament.py` runs a reproducible 100-game card-play tournament with three
independent LLM seats against one seat using the app's Monte Carlo recommender.
It rotates the Monte Carlo seat, rotates the three LLM identities across the
other seats, balances the declarer seat, and cycles the trump suit. Each agent
sees only its own hand and public play; no hidden hands are included in an LLM
prompt.

The benchmark deliberately fixes the contract to **Vraag alone** (declarer
needs at least five tricks) to isolate card-play quality. It does not evaluate
the bidding system or the full range of contracts. Results include per-agent
points, declarer/defender splits, all played cards, model-call latency, Monte
Carlo decision time, and any illegal/failed LLM calls that required a legal
fallback. A result with any LLM fallback is flagged as not fully clean.

The harness uses the OpenAI Responses API and requests JSON-only card choices. For the real LLM benchmark, set an API key and run:

```bash
export OPENAI_API_KEY="your-api-key"
uv run python tournament.py --games 100
```

Defaults are `gpt-6-luna` with minimal reasoning effort, a 2-second hard HTTP timeout per LLM decision,
40 maximum output tokens, and a 24-sample / 0.08-second Monte Carlo budget per
Monte Carlo decision. The HTTP timeout is a request deadline, not a guarantee
of the model's internal compute time. Adjust with `--model`, `--llm-timeout`,
`--max-tokens`, `--mc-samples`, and `--mc-seconds`.

Detailed JSON and CSV results are written to `tournament_results/`. A quick
harness-only test (not an LLM result) can be run with:

```bash
uv run python tournament.py --demo --games 2 --output /tmp/wiezen-demo/results.json
```

The demo mode uses a deterministic legal-card baseline, not a language model;
never use its scores to compare LLM and Monte Carlo strength.


## Monte Carlo self-play compute-budget experiment

The separate `tournament_mc.py` runner compares four otherwise identical Monte
Carlo agents. They differ only in the per-decision wall-clock budget. The
benchmark uses a fixed `Vraag alleen` contract (five-trick target) to isolate
card-play decisions from bidding. Agent identities rotate through all four
seats and declarer positions. Every game is zero-sum and stores the complete
52-move decision record.

Run 100 games:

```bash
uv run python tournament_mc.py --games 100 --horizons 0.001 0.002 0.004 0.008 \
  --output tournament_results/mc_selfplay_100.json
```

Run the independent post-game reference audit (it re-evaluates every decision
from the information available at that moment, with a larger 10 ms budget):

```bash
uv run python tournament_mc.py --audit-existing --audit-seconds 0.01 \
  --audit-start-game 1 --audit-game-count 100 \
  --output tournament_results/mc_selfplay_100.json
```

The audit records its best alternative, the estimated utility gap versus the
played card, and a review flag when the estimated gap exceeds 0.75 points per
opponent. These are review candidates, not proven mistakes: estimates are
Monte Carlo and can be noisy. The current benchmark is deliberately limited
to `Vraag alleen`; it does not test bidding, partnership contracts, or the
full range of Wiezen scoring.

The strategy scoring table uses the Wikipedia values for Miserie (7) and
Miserie op tafel (14) points per opponent.

Contract utility now normalizes the full bid label (for example `Abondance 9`)
for live recommendations and hindsight analysis. Unknown contract labels and
unsupported Abondance targets raise errors rather than falling through to a
generic trick-count formula. Troel also applies its special 20-point-per-opponent
settlement when the partnership takes all 13 tricks.

## Paired Monte Carlo self-play with full hand permutations

`tournament_mc_paired.py` is the stronger controlled benchmark. For each deck,
it shuffles once and partitions the deck into four fixed 13-card hands. It then
plays **all 24 permutations** of those four hands across the four seats. Thus
all compute-budget agents encounter the same exact deal in every game, and
each original hand partition occupies each seat six times per deck. A balanced orthogonal assignment additionally ensures each budget agent receives
each physical seat and each original hand partition exactly six times per deck.

The default budgets are 50 ms, 200 ms, 750 ms, and 2 seconds per decision.
The completed controlled run used one shuffled deck and all 24 permutations:

```bash
uv run python tournament_mc_paired.py --decks 1 --seed 20261227 \
  --horizons 0.05 0.2 0.75 2.0 --audit --audit-seconds 0.08 \
  --output tournament_results/paired_extended_budget.json
```

A multi-deck extension repeats the complete 24-permutation schedule for each
independently shuffled deck. This takes proportionally longer, but is the right
next step for estimating performance across more than one deal partition.

The post-game critic re-evaluates every decision independently using only the
information available at that decision. Its estimated regret is a diagnostic,
not ground truth: it uses the same rollout policy and remains subject to Monte
Carlo noise. Compare agents using paired game-level score differences, not
only raw averages. The benchmark fixes `Vraag alleen` and its five-trick target
so it measures card play, not bidding or other contracts.

For an additional **revealed-deal hindsight diagnostic** after a tournament, run:

```bash
uv run python hindsight_audit.py tournament_results/paired_extended_budget.json
```

This reconstructs the actual remaining cards at every decision and evaluates
all legal candidate cards against that known deal using the same rollout
policy. It is intentionally labelled hindsight: it uses information players
did not have and is not a fair live-decision benchmark or a proof of optimality.
It complements the information-set critic recorded by the tournament runner.

## Troel/Troela simulation invariants

The native auction evaluator now conditions hidden deals on the publicly declared
Troel/Troela contract and confirmed partner. It uses rejection sampling from the
exact constrained-deal sampler, which preserves the conditional distribution.
Troel requires exactly three aces with the confirmed partner holding the fourth;
the fourth ace is the forced opening card and its suit is trump. Troela requires
all four aces with the declarer; the confirmed partner must hold the highest
heart outside the declarer's hand, and that heart is the forced opening card
with hearts as trump. The rollout carries this as a typed `ForcedOpening` value
and rejects missing or inconsistent forced leads.
