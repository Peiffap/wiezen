# Current state and priorities

The [architecture audit](ARCHITECTURE_AUDIT.md) records the storage profile,
native parity checks, build attribution proposal and safe update procedure.

## Baseline

- The root project is active. The old ZIP archives, nested project and stale
  Git metadata backup were removed. Local score and replay history, tournament output and the
  active virtual environment remain outside Git.
- The extension builds with maturin. CI tests missing-engine behavior, the native
  app and the [isolated CPU training environment](../rl/README.md) separately.
  Archived positions guard seed replay and fixed-work search results.
  Ruff and rustfmt check formatting, and Clippy treats warnings as errors.
  Use the [validation commands](ARCHITECTURE.md).
- Rust checks public auctions and feasible play before recording actions. Checks cover
  ownership, remaining capacities, anonymous declarations, repeated bidding,
  forced leads, exchanges, refusals, exposure and redeals. Simulations retain
  public declaration facts even after an overcall.
- Games use [IWWA scoring plus Piccolo](RULES.md).
  Advice distinguishes the actor's value from the declarer's chance of success.
  Rust handles all live simulations and deep review. Export one game as JSON
  or Markdown. Review and hindsight are separate. The [evaluation guide](EVALUATION.md)
  describes duplicate tournaments and the provisional rating scale.

## What the tests establish

| Area | Evidence | Limit |
| --- | --- | --- |
| Rules and UI | `test_rules.py` and `test_app.py` cover invalid entries, forced leads, exposure, redeals, completed hands, restart and stale writes using temporary logs. | Streamlit AppTest does not exercise browser layout or multi-process file locking. |
| Scoring | `test_strategy_conformance.py` checks independent vectors for 0–13 tricks, seat changes, simultaneous outcomes, malformed inputs and the native scorer. | An independent check derives settlement from every possible distribution of remaining tricks for representative seat assignments. It does not check card reachability. |
| Auctions | `test_auction_tree.py` checks legal prefixes, negative declarations, overcalls, turn order, anonymous Troel, equal Abondance preference and the three-declarer limit. | Inner replies use bounded search and simplify later overcalls. |
| Simulation | Rust unit tests, strategy smoke and conformance tests check conservation, legal plays, void timing, hidden ownership, replay and defender perspective. | They do not prove the sampling distribution for all partial positions. |
| Native bridge | Fake bridge tests check dispatch. A built extension exercises real exports. Rust tests check fixed-hand validation and postgame access. | Matching a fixed set of results cannot establish playing strength. |
| Review | Temporary databases and component tests cover private vs actual hands, forced moves, seat rotation, swaps, interrupted analysis, replay navigation, explicit Play requests, model and build-specific reuse and paired coaching checks. | Unknown hands can prevent actual-deal review. Gaps are estimates. |
| Experiments | Native matches use the same Rust Game and search as practice. Tests cover rotation, observations, duplicate scoring and reports. | Small integration runs cannot rank engines. |

## Current reference

The Rust full-rollout reference runs live advice, postgame analysis and
the default practice seats. Its [search optimizations](SEARCH_PERFORMANCE.md)
include shared work on forced moves and early settlement. The same native
match loop drives comparisons at different clocks and against challengers.
Frozen neural checkpoints remain available as optional practice opponents.
Training is paused.

In the 102-board [comparison league](EXPERIMENTS.md#clockwise-reopening-league),
paired elimination across bidding and play drew 13/76/13 and was retired.
Strict adjacency scored +0.38 points per seat with a 95% interval from
−0.39 to +1.30. Rust A now also bridges completed ranks. Its strength
with randomized execution within a group needs separate evaluation. Assess inference with the
[reference criteria](EVALUATION.md#choosing-the-reference), including
informative and uninformative auctions at comparable total cost. Historical trials are recorded in [the research log](EXPERIMENTS.md).

## Recommended next work

1. **Confirm forecast gaps at longer clocks.** The [forecast audit](FORECAST_AUDIT.md)
   separates sampling noise from uncertainty about a bidder's holding.
   Play new rotations with longer clocks for all seats before tuning.
   Measure the same actions even if either version would pass. Test bid
   inference during play separately from changes to private search effort.
   Preserve unjoined Vraag and overcall diagnostics.
2. **Broaden independent checks.** Enumerate small endgames to verify sampling
   weights and candidate values exactly. Add shared deal fixtures for all
   contracts, seat rotations and the public PyO3 interface. Retain the
   current score vectors as an independent oracle.
3. **Reduce drift.** Native bidding rules, settlement and evidence checks now
   live outside the PyO3 exports. Investigate deriving resolved contracts
   directly from typed bids and validating manual records once on import.
   Keep native replay parity checks for exposed hands, refusals, swaps and
   multi-declarer contracts. Keep ratings anchored to a fixed opponent pool.
4. **Review Piccolo's reward.** Compare opportunities, bid frequencies and
   points per deal with Abondance 9 and 10. Revisit the five-point stake
   only if sustained results suggest it rewards or penalizes Piccolo too much.
5. **Evaluate advice before tuning it.** Measure bidder behavior and calibration
   on independent deals. The simulated asker can decline an
   unjoined Vraag. Compare private search budgets
   and report uncertainty by shuffle before making strategy claims.
6. **Consider storage changes only if needed.** The app is for one local
   server. Concurrent processes, persistent in-progress deals or name changes
   would need explicit identity and storage decisions.

Keep performance tuning and new gameplay variants separate from this baseline.

## Follow-up from the private decision audit

1. Compare closed Miserie forecasts from `auction::Trials::points`
   against `search::play_contract` with the dealer's exchange decision.
   The provisional evaluation can skip the exchange. Isolate that effect
   on private test positions before changing bidding behavior.
2. Guard the shared exchange and exposure transitions in `transitions.rs`.
   Compare `Game::play` and `Evidence::record`
   after every card, especially on voids and public hands. Keep private
   facts out of the shared public state.
3. Check completed and partial manual histories against the same opening
   leader rules. Test trick reconstruction with inferred Troel trump.
   Block both live tables and scoring when the extension is absent.
4. Distinguish exchange actions from card plays by phase in neural
   data processing. Inspect closed Miserie exclusions in
   `rl/overnight.py` before restarting any training.

## Shared public decision replay

Native table tests already compare observations and legal actions after
redrawing opponents (`table/game.rs`), and compare fingerprints and seeded
choices on replayed position cases (`table/positions.rs`). The ordered
auction probe compares historical menus across hidden redraws and auction
suffixes. Python review tests cover exchanges, public exposure, anonymous
partners, seat rotation and the separate fixed view.

The remaining gap is a common Rust cursor for the public history **before**
a selected action. Live advice, replay and a retried position should use
the same observer hand, public auction and play prefix, partial exposures
and legal groups. Extend the existing position and grouping code. Keep the
fixed world separate. Reuse the saved records without adding a serializer.

Verify this across the application boundary with two different legal hidden
deals and continuations. Given the same hand and visible prefix, require
identical observations, ordered legal groups and seeded fixed-work choices.
Then change a visible action to check that the observation can diverge.
Include a rotated observer, a pre-exchange bid, the first public lead and a
partial trick. Check undo and replay against the same prefixes.
