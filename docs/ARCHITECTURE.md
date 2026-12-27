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
  compares legal root actions through heuristic responses and complete play.
  `expected_score` estimates actual seat points. Positive settlement counts
  as success. All-pass has value zero. The initial estimate assumes an unjoined
  Vraag will be played. A final `ask_alone` query compares acceptance with
  a zero-point redeal after all other seats have passed. `stands_probability`
  tracks survival of the original bid through the auction. The conditional
  `contract_probability` and `contract_expected_score` use only those draws.
  A later bid by a displaced player cannot count as survival.
- `strategy.recommend` accepts the acting seat, complete remaining hand, all
  public plays, current trick, trick counts, voids, contract and public facts.
  All active candidates share each sampled deal. The policy finishes the
  current trick and plays out the hand. Advice reports actor-signed contract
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

## Open Miserie information

Before the first card, the app requests exactly 13 cards for each other
open declarer. If the user is a declarer, the app automatically includes
their entered hand. It validates the whole table before starting play.
With only the user declaring, there is nothing more to enter.

In live advice the sampler fixes every exposed hand. In an auction rollout,
only after the simulated auction resolves to open Miserie does each sampled
declarer's hand become visible. In both paths, the native policy in
`rust/src/open_miserie.rs` receives its own hand, the trick, public trick
totals and the remaining cards of all open declarers. The visibility mask
excludes other defenders' hands. Rebuild that view after every play.

The policy tries to leave an undefeated declarer winning or lead below an
exposed minimum that forces them to follow higher. A declarer tries to shed
high cards safely and can also target another open declarer. These are
heuristics. The live search evaluates all initial legal actions, but the
simulated players do not repeat that search at every future turn. Closed
Miserie and Piccolo use no exposed-hand information.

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
Suit-aware bids supply soft weights for advice. The policy estimates tricks
using high-card points, trump length and honours, and evaluates no-trump
holdings for Piccolo and Miserie. Passing after an overcall does not mark
an earlier bidder as too weak to ask.

For an exchange, `hand` is the hand used during play. The tuple
`(turned card, requested card, original holder)` fixes both destinations.
Refusals fix the requested card's owner. Ace-count checks and bid likelihoods
use pre-exchange ownership. Auction simulations request a lower missing card
in the same suit for a high turned card. They assume a co-declarer refuses,
then keep the original card. The UI supports further requests in any suit.

## Native boundary

Maturin builds `rust/Cargo.toml` as `wiezen_core._wiezen_core`. Only the
extension build enables PyO3's extension-module feature, allowing standalone
Cargo tests to link the interpreter. `wiezen_core/__init__.py` returns
`None` if no extension is present. A broken installed binary raises its import
error. `strategy.require_native()` checks API version 5 and its entry points.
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
| `rollout_fast`, `rollouts_for_deal_fast`, `rollouts_batch_fast` | Complete deals and benchmark batches |
| `contract_utility_fast`, `score_game_fast` | Contract units and individual seat settlements |
| `auction_outcomes_fast`, `auction_tree_advice_fast` | Conditional and overall bid results from `auction.rs`, with a six-field compatibility wrapper |
| `recommend_fast` | Card rankings including independent declarers, exposed hands, swaps and refusals |

The Rust engine handles all interactive simulation, including simultaneous
declarers and hindsight. Scoring uses `score_game_fast` when compatible.
Offline Python simulation supports regression tests and the comparison
player. The runner temporarily switches the engine pointer and restores it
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
