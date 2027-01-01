# Current state and priorities

The [original audit](ARCHITECTURE_AUDIT.md) records the API 14 baseline.
Use the [current architecture](ARCHITECTURE.md) and
[release checks](PARALLEL_WORK.md#check-for-unfinished-hands-before-a-local-release)
for changes to a running table.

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

[Private rollouts](PLAYER_MODELS.md) uses the longer-trained Vraag bidder
and the jointly trained Meegaan responder. Their current choices can
differ from the highest estimated payout. See the [decision record](DECISIONS.md#reference-for-invitations-and-replies).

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

The [research workflow](RESEARCH_WORKFLOW.md) lists the active order, evaluation
and release decisions, and which work the agent can run independently.

1. **Plan across tricks and check Review grades.** A lead or ruff can look
   poor if the same player mishandles the next lead in simulation. On fresh
   Abondance deals compare ordinary continuations with a fresh private
   search on later turns. Test trump removal, side-suit development and
   keeping an entry. For Troel compare cashing more known winners with
   switching suits. Report expected seat points, contract success and
   the chance of a sweep separately. Include other contracts and defenders.
   Flag grades that reverse under equally plausible continuations for study.
2. **Price bids using partner behaviour.** Model likely asks, joins, passes,
   overcalls, solo decisions and redeals inside each simulated auction.
   Check the recommendation against the estimated seat points. At the
   transition to play, compare estimates on identical information first,
   then add the rest of the auction and the opening lead separately.
   Check held-out human decisions, including declined offers and all-pass
   deals. Report opportunity counts, predicted and observed frequencies
   and outcomes by role. See the [forecast audit](FORECAST_AUDIT.md).
3. **Validate both changes.** Pair by original deal under equal clocks,
   including unchanged decisions. Preserve each actor's information and
   the same outer deal throughout a trajectory. Keep exploratory lines
   separate from held-out tests and report uncertainty and adverse cases.
   Use [paired seat points](EVALUATION.md#default-score-for-card-decisions)
   and the [reference criteria](EVALUATION.md#choosing-the-reference)
   before promotion.
4. **Broaden independent checks.** Enumerate small endgames to verify sampling
   weights and candidate values exactly. Add shared deal fixtures for all
   contracts, seat rotations and the public PyO3 interface. Retain the
   current score vectors as an independent oracle.
5. **Reduce drift.** Native bidding rules, settlement and evidence checks now
   live outside the PyO3 exports. Investigate deriving resolved contracts
   directly from typed bids and validating manual records once on import.
   Keep native replay parity checks for exposed hands, refusals, swaps and
   multi-declarer contracts. Keep ratings anchored to a fixed opponent pool.
6. **Review Piccolo's reward.** Compare opportunities, bid frequencies and
   points per deal with Abondance 9 and 10. Revisit the five-point stake
   only if sustained results suggest it rewards or penalizes Piccolo too much.
7. **Consider storage changes only if needed.** The app is for one local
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

Keep the [review cursor](ARCHITECTURE.md#automatic-review) aligned across
live advice, replay and individual retries. The boundary checks cover
different failure modes.

- `table/positions.rs` replays 28 synthetic scenarios, redraws private
  opponents and compares the observer fingerprint, legal menu and seeded
  choice. For play it checks the cursor's visible hands, trick totals and
  representative groups against the native table.
- `test_public_cursor_hides_changed_opponents_until_their_play` swaps
  two unseen cards. The first two public decisions and live menu stay
  identical. The fixed views differ, and the public record diverges only
  once the changed cards appear. This fixture uses a settled payout.
- `test_auto_review.py` also covers seat rotation and pre-exchange bidding
  hands. `test_rust_bridge.py` checks trick boundaries and malformed seats.
- `test_unsettled_replay_matches_first_native_sweep` follows seat 0 through
  two unsettled Piccolo decisions before S5 and S4 reveal different owners.
  Live advice and both replays match the native table's legal groups, estimates
  and visits on the first shared draw. The Rust test
  `two_observer_choices_survive_a_hidden_swap_until_disclosure` also compares
  both fixed-work choices on the actual deals. Later clock-dependent sweeps
  are outside this comparison.
