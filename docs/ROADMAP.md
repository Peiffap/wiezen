# Current state and priorities

## Baseline

- The root project is active. The old ZIP archives, nested project and stale
  Git metadata backup were removed. Local history, tournament output and the
  active virtual environment remain outside Git.
- The extension builds with maturin. Python-only and native CI jobs are
  independent. Ruff and rustfmt check formatting, and Clippy treats warnings
  as errors. Use the [validation commands](ARCHITECTURE.md).
- Public auction and play checks now run before recording actions. They cover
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
| Scoring | `test_strategy_conformance.py` checks independent vectors for 0–13 tricks, seat changes, simultaneous outcomes, malformed inputs and both engine paths. | Native auction settlement has separate Rust tests. |
| Auctions | `test_auction_tree.py` checks legal prefixes, negative declarations, overcalls, turn order, anonymous Troel, equal Abondance preference and the three-declarer limit. | Inner replies use bounded search and simplify later overcalls. |
| Simulation | Rust unit tests, strategy smoke and conformance tests check conservation, legal plays, void timing, hidden ownership, replay and defender perspective. | They do not prove the sampling distribution for all partial positions. |
| Native bridge | Fake bridge tests check dispatch. A built extension exercises real exports. The benchmark compares 256 fixed-seed Vraag partnership rollouts. | Scalar/batch parity for a fixed contract cannot establish playing strength. |
| Experiments | Tournament tests check observations, schedules, legality, score conservation, redeals and audit mechanics. A four-agent smoke run exercises auction and play. | Small runs cannot rank engines. No live model service is required. |

## First duplicate tournament

The 60-shuffle match at 100 and 250 ms used 240 auction rotations. Rust
sampled more hands at both budgets. It scored positively more often at
100 ms and less often at 250 ms. Both paired 95% intervals for differences
in positive rates include zero. These are historical results. Python players have since been retired.

The biggest observed problem was auction calibration. Among independent
declarers whose bids stood, open Miserie averaged 72.2% predicted success
and made 29 of 111 attempts. Piccolo averaged 68.3% and made 29 of 85.
These short-budget matches share boards. Do not apply a numerical correction
to live probabilities based on them.

The open Miserie rollout now uses exposed hands at every simulated turn.
The [replay diagnostic](EVALUATION.md#diagnosing-a-forecast-gap) records
the original baseline. Keep comparisons of later policies on those hands
separate from validation on held-out deals.

## Recommended next work

The [settlement audit](SETTLEMENT_AUDIT.md) bidder with rechecking and
opponent evidence is now A and remains the live policy. The
[rare contract investigation](RARE_CONTRACTS.md) found that simulated
defenders often assign identical payouts to all cards. The experimental B
broke ties using settlement timing. It bid high contracts half as often
but showed no clear scoring advantage on 60 boards at 25× bidding time.
Live and simulated seats now share the same points ranking. The timing
experiment has been retired. A includes the [Rust speedups](SEARCH_PERFORMANCE.md)
and B adds consecutive rank grouping.
Use the [evaluation guide](EVALUATION.md) for balanced short runs and
the [backlog](EXPERIMENTS.md) for separate optimization experiments.

1. **Confirm forecast gaps at longer clocks.** The [forecast audit](FORECAST_AUDIT.md)
   separates sampling noise from uncertainty about a bidder's holding.
   Play new rotations with longer clocks for all seats before tuning.
   Measure the same actions even if either version would pass. Test bid
   inference during play separately from changes to private search effort.
   Preserve unjoined Vraag and overcall diagnostics.
2. **Broaden independent checks.** Enumerate small endgames to verify sampling
   weights and candidate values exactly. Add shared deal fixtures for all
   contracts, seat rotations and public PyO3 batch functions. Retain the
   current score vectors as an independent oracle.
3. **Reduce drift.** Separate remaining auction, contract and policy code from
   PyO3 exports. Introduce validated record types at the Python boundary.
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
2. Share exchange and exposure transitions between the table and
   simulated continuations. Compare `Game::play` and `Evidence::record`
   after every card, especially on voids and public hands. Keep private
   facts out of the shared public state.
3. Check completed and partial manual histories against the same opening
   leader rules. Test trick reconstruction with inferred Troel trump.
   Preserve manual scoring and validation when the extension is absent.
4. Distinguish exchange actions from card plays by phase in neural
   data processing. Inspect closed Miserie exclusions in
   `rl/overnight.py` before restarting any training.
