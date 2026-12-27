# Wiezen architecture

## Manual entry and persistence

The Streamlit entry point is `app.py`. Session state holds the active deal.
The [auction diagram](RULES.md#auction-state-diagram) follows the live
phases. Reveal the dealer's last card before declarations. Before play,
resolve the surviving contract's partner, exchange or exposed hands.
After trick 13 the user reviews and applies the settlement. `live_advice.py`
renders the ranked bids and legal plays. `game_review.py` selects a completed
record, replays decisions and exports Markdown and JSON locally. A completed
deep run stores `posthoc_auction`, `posthoc_analysis` and `review_settings`.
The original `auction_log` and `decision_log` remain available.

`rules.py` supplies priorities, targets, legal actions, speaker order, contract
resolution and validation against public information. Before recording a
play the app selects the expected seat and checks ownership, duplicate cards,
forced openings and follow-suit evidence. The validator checks remaining
capacities against every subset of seats, accounting for possible ace owners.
A feasible hidden deal means the available evidence permits that play.
An opponent's revoke may become detectable only after a later play.

`game_history.py` reads a JSON list beside the app. It checks the prior
contents before saving, serializes writes within a process and replaces the
file from a temporary sibling. This is local single-process storage. In-flight
deals and unscored redeals live in session state. On restart the app uses the
last saved table and the next dealer. Totals follow trimmed, case-folded names.
`strategy.cumulative_scores` uses recorded deltas where present and applies
the [current table](RULES.md#scoring) to complete unscored results.

## Auction state

Python derives the standing group from ordered bids in `rules._standing`.
Rust's `AuctionState` stores the cursor, passed seats, standing seats, primary
bidder and winning bid. Both skip passed seats permanently. A raise frees all
displaced seats. A match adds one standing seat. An equal Abondance can only
improve to the turned suit once per level. Because passes are final, ranks
are bounded and groups have a fixed maximum size, the simulation terminates
without a fixed number of rounds. Troel sets a floor before ordinary bids.
Each compatible sampled deal provides its own partner if Troel survives.

## Decision flow

- `strategy.auction_tree_advice` analyzes seat 0. Callers rotate seats for a
  different actor. It validates a legal bid prefix, samples hidden deals and
  compares legal root actions through searched auction replies and card play.
  `expected_score` estimates actual seat points. Positive settlement counts
  as success. All-pass has value zero. The final `ask_alone` decision
  compares playing an unjoined Vraag with a zero-point redeal. Simulated
  askers make this decision on their own private draws. `stands_probability`
  tracks survival of the original bid through the auction. The conditional
  `contract_probability` and `contract_expected_score` use only those draws.
  A later bid by a displaced player cannot count as survival.
- `strategy.recommend` accepts the acting seat, complete remaining hand, all
  public plays, current trick, trick counts, voids, contract and public facts.
  All active candidates share each sampled deal.
  Advice reports actor-signed contract
  units and declaring-side success probability. Simultaneous contracts use
  personal points and probability of positive settlement. Candidates removed
  early retain their measured statistics. The display uses `expected_score`
  and `positive_probability` for the actor, including the threefold multiplier
  for a sole declarer. Wall-clock budgets and minimum
  sample counts mean timing and results can vary.
- `strategy.score_game` returns four seat deltas. For simultaneous Piccolo
  or either Miserie, `miserie_players` contains the two or three declarers,
  first bidder first, and `utility_per_opponent` is null.
- `strategy.analyse_recorded_game` verifies a complete record and rebuilds
  the public position at each user decision. Open hands are public from the
  opening lead. The separately labelled hindsight ranking uses actual
  remaining hands. Deep review uses `exhaust_candidates=True` to disable
  card pruning. Bid review reconstructs the bidding hand before any swap,
  strips the future partner and takes only the bids preceding each choice.

## Bounded private search

One simulation samples a legal outer deal. Each root action starts with a
copy of it. Only public plays and actual card transfers change that deal.
For every future choice, the actor compares its own expected seat points
using its own hand and a separate set of possible hidden hands. A private
trial can never replace the hands at the table. The choice and any resulting
public information are the only effects on the outer game.

- **Auction.** In `rust/src/auction.rs`, each responding seat compares every
  legal action on eight private deals. At this inner limit a candidate stands
  after the remaining players pass. This avoids recursively expanding every
  possible overcall. The outer simulation continues through all real rounds.
  A bidder reuses its private deals and values of equivalent standing groups.
  Within an outer deal, identical resolved contracts share one play result.
- **Play.** In `rust/src/search.rs`, each actor with a choice compares legal
  cards on four private deals using the current partial trick and totals.
  Actions share random numbers at corresponding play positions. Ties among
  the best inner cards are randomized. A forced move needs no search.
- **Recursion boundary.** The private trials finish by sampling legal cards
  uniformly. There are no contract-specific tactical rankings at this level.
  More wall time buys additional outer trials. Inner counts stay fixed.
  This finite approximation can still miss a defense a live player finds.
- **Settlement.** Stop score searches when all payouts are invariant, including
  failed Solo, decided Abondance, or all independent declarers exceeding their
  targets. Reaching a partnership target still leaves overtricks. If a caller
  needs final trick counts, finish any score-irrelevant suffix with legal
  random cards. The live table always records the full hand.
- **Review.** Hindsight fixes the actual outer deal. Its actors still receive
  only the evidence available at their turn. It shows a single continuation
  per candidate, separately from the public forecast over many possible deals.

Before the first lead in open Miserie, enter all other open declarers' hands.
The app reuses your own hand if you declare. All simulations expose those
hands only after the auction closes. `Evidence` removes played public cards
and records newly revealed voids. A Troel partner is identified only when
the declaration stands. Closed Miserie and Piccolo never expose hands.

## Hidden cards

`deal_sampling.py` and `rust/src/sampling.rs` partition possible deals by
forced opening or by ace locations when the table denied Troel. Already played
cards count towards original ownership. A suit shown void constrains remaining
cards and later plays. Earlier cards of that suit are legal. A declaration
continues to constrain ownership after an overcall.

Python counts assignments of restricted cards with memoization. Rust counts
per-suit allocations with multinomial weights. Each branch is chosen in
proportion to its number of completions. The unconstrained sampling helpers
also support synthetic positions where no declaration phase took place.
The current Rust search gives each compatible
deal equal weight. Only the comparison players apply hand-strength weights
to ordinary bids. The new search uses bid history for legality and contract
resolution. Learning a bidder's likely holdings remains open.

The private three-hidden-hand sampler groups cards by eligible seats and
counts subsets with a binomial lookup table. Impossible suit allocations get
zero mass. An ordinary draw can reject incompatible ace counts up to eight
times before falling back to exact ace enumeration. The public declaration
branches handle anonymous and identified Troel and Troela in both samplers.

An exchange fixes both destinations. Refusals establish ownership. Restore
original ownership for the ace constraints. A Rust dealer compares keeping
with requesting each missing card using private samples. In simulations a
co-declarer refuses and the dealer keeps the card after refusal. The live
UI allows further requests and withdrawal.

## Native boundary

Maturin builds `rust/Cargo.toml` as `wiezen_core._wiezen_core`. Only the
extension build enables PyO3's extension-module feature, allowing standalone
Cargo tests to link the interpreter. `wiezen_core/__init__.py` returns
`None` if no extension is present. A broken installed binary raises its import
error. `strategy.require_native()` checks API version 6 and its entry points.
The Streamlit app requires this check before all simulation work. A missing
or stale engine leaves manual entry, scoring and exports available.

The interface uses zero-based seats, cards such as `H10`, optional suit
letters, ordered `(seat, card)` plays, seat-keyed hands and voids, and four
integer trick counts. A declaration is `(contract, declarer, partner)`.
During bidding and after an overcall the declaration partner is null.
Auction bids cross as `(seat, action, joins, trump)`. Live advice uses
`(seat, action, trump)` for bidding evidence. Rust checks and converts
inputs to typed cards, hands and contracts. Bulk operations release the GIL
and use Rayon. Python maps result tuples back to display dictionaries.

| Rust exports in `rust/src/lib.rs` | Purpose |
| --- | --- |
| `legal_cards_fast`, `trick_winner_fast` | Trick primitives |
| `sample_deals_fast`, `evaluate_candidates_fast` | Standalone constrained draws and continuation batches |
| `rollout_fast`, `rollouts_for_deal_fast`, `rollouts_batch_fast` | Previous deterministic policy for benchmark batches |
| `contract_utility_fast`, `score_game_fast` | Contract units and individual seat settlements |
| `auction_outcomes_fast`, `auction_tree_advice_fast` | Conditional and overall bid results from `auction.rs`, with a six-field compatibility wrapper |
| `exchange_request_fast` | Tournament dealer search using the dealer hand and public declarations |
| `recommend_fast` | Card rankings including independent declarers, exposed hands, swaps and refusals |

The Rust engine handles all interactive simulation, including simultaneous
declarers and hindsight. Scoring uses `score_game_fast` when compatible.
Offline Python simulation supports regression tests and the comparison
player. The optional previous Rust policy is confined to comparison tools. The runner temporarily switches the engine pointer and restores it
on exit. Run experiments in their own processes. See [evaluation](EVALUATION.md).

## Build and verification

Run from the root with a supported Python, uv and stable Rust with rustfmt
and Clippy. Use the project interpreter for PyO3.

```sh
uv sync --locked --reinstall-package wiezen-assistant
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
cargo fmt --manifest-path rust/Cargo.toml -- --check
uv run --no-sync cargo check --locked --manifest-path rust/Cargo.toml --release --all-targets
uv run --no-sync cargo test --locked --manifest-path rust/Cargo.toml --release
uv run --no-sync cargo clippy --locked --manifest-path rust/Cargo.toml --release --all-targets -- -D warnings
uv run --no-sync python -m experiments.bench_engine --deals 256
uv run pytest -q
uv run --no-sync python -m experiments.tournament_four_player --games 4 --output /tmp/wiezen-four-smoke.json
```

The [CI workflow](../.github/workflows/native-engine.yml) also runs a fresh
checkout without the binary. Use `uv sync --locked --no-install-project`
followed by `uv run --no-sync python -m pytest -q` there. A binary already
present in the source directory remains importable even without installing the
project. See [coverage and limitations](ROADMAP.md) and the [experiment
commands](../README.md).
