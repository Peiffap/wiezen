# How we improve the Wiezen engine

The goal is to make better decisions with the information available at
the table. Measure the result in seat points under the actual settlement
rules. Keep human partnership behaviour, search speed and forecast
accuracy visible so we can diagnose what changed. A player can predict
hidden cards more accurately and still make worse decisions within a
one-second clock.

## Work in priority order

This snapshot is from 1 January 2027. The live scoreboard and local
work queue carry the changing run status.

| Priority | Work | Evidence that would change the decision | Status |
| --- | --- | --- | --- |
| 1 | **Joint Vraag and Meegaan with auction evidence for every contract.** Carry earlier bids into later bids and card play, even when a bid is overcalled. Use the same joint model to interpret invitations and simulate responses. | Compare the full candidate with the exact live player. Examine seat points across all contracts, calibration of actual asks and joins, results for each partner pairing, and how the auction changes the distribution of hidden cards. Check plausible human styles separately. | **Running.** 96 fresh deals × 4 rotations at 1 second per searched decision. Live `79c21489` vs candidate `6363a63`. Eight smoke games passed. An independent paired card evaluation is queued. |
| 2 | **Plan across tricks.** Search the same actor's later decisions with their then-current private information. | On fresh Abondance, Troel and defender positions, compare starting moves under the current and improved continuations. Measure seat points, contract success, sweeps and the work spent. Confirm at equal clock before changing Play or Review. | **Next.** Private hand reviews identified sensitivity to the continuation. Their lines are development examples. |
| 3 | **Learn from card choices.** Test whether leads, discards and wins tell a partner or defender something about hidden ranks. | Test held-out owner probabilities and actual chosen-card payouts using the same auction evidence on both arms. Vary plausible human card habits and check when grouping cards destroys useful evidence. | **Queued.** Reuse the validated auction model so the trial isolates the signal from the card. |
| 4 | **Use exact endgame search where it earns its cost.** Test private continuations when double dummy ties cards and optimize any accepted endgame path. | Compare private and exact continuations on the same actor views and auction weights. Include ties and unchanged choices. Report points and useful work per second by tricks remaining, team and contract. | **Queued.** The earlier switch at six tricks did not earn promotion. Start with fresh positions that isolate private partner mistakes or ties. |
| 5 | **Save compute without changing play.** Consolidate obsolete code and apply exact search or storage optimizations with measured benefit. | Prove fixed-work parity for exact changes. Measure useful throughput at the same clock, including overhead, memory and work spent on failed shortcuts. | **Opportunistic.** Take small, verified changes when they speed up a higher-priority experiment. |

Neural training stays paused. Keep the highest-priority experiment that can
change a decision moving. Use compatible idle compute for independent fixed-work
jobs or preparation for the next run. Keep simultaneous jobs out of wall-clock
comparisons when they would interfere, and protect the live table.

## The decision graph

```mermaid
flowchart TD
    Q[Pick the highest-priority open decision] --> L[Lock baseline, fresh deals, metrics and budget]
    L --> F[Run the cheapest test that could falsify the idea]
    F --> G{Does it work and fit the turn budget?}
    G -->|No| R[Record the failure and move on or simplify]
    G -->|Yes, exact implementation change| S[Confirm fixed-work parity and useful throughput]
    G -->|Yes, policy changes| P[Score paired decisions at equal clocks]
    P --> H{Is the effect useful and the downside bounded?}
    H -->|Clear harm or negligible upside| R
    H -->|Unclear and more data could decide| N[Run the next bounded batch on fresh deals]
    N --> H
    H -->|Yes| M[Confirm on independent decisions or duplicate games]
    M --> D{Do quality, cost and support justify the switch?}
    S --> D
    D -->|No| R
    D -->|Yes| V[Verify one shared Rust path and release build]
    V --> B[Deploy between hands and verify]
    B --> A[Pin the new reference and archive the result]
    A --> Q
    R --> Q
```

A positive forecast result belongs at the mechanism test. A policy which
changes bidding, play and partner responses needs end-to-end games. For a
narrow change, a representative independent decision panel can carry the
decision if it covers the affected use and limits material harm. This avoids
making every isolated optimization wait for a long tournament.

## How we evaluate

1. **Freeze the question and costs.** Name the live revision, the exact variant
   and the mechanism expected to help. Specify clocks, maximum work and the
   smallest gain or loss that would matter before reading results. Define what
   warrants a follow-up batch and how much additional compute it can use.
2. **Pair the comparisons.** Give both players the same deals and seat coverage.
   At a position, score their choices on the same independently sampled
   layouts and continuations. Keep the actual hidden layout outside the
   acting player's information. Count agreements as zero and include redeals
   in game totals. Resample whole deals for intervals so four seat rotations
   cannot masquerade as four independent deals.
3. **Use three distinct measures.** Decision quality is candidate minus reference
   seat points on the same decisions. Match strength is seat points across
   duplicate games, including changes in which contracts get played. Prediction
   quality is the calibration or error of hidden-card and payout forecasts.
   Effective sample size, visits and wall-clock costs explain why an outcome
   moved. The main measure for a release should match the scope of the change.
4. **Look for fragility.** Inspect the biggest swings, leave-one-deal-out
   results and prespecified contract and role groups. For partnerships, show
   actual ask and join rates, settlements and forecast errors for each pair of
   policies. Treat plausible simulated humans as a robustness check. Claims
   about human bidding accuracy require held-out human observations.

## When we swap the reference

| Result | Decision |
| --- | --- |
| Exact change preserves choices and scores and buys repeatable useful work at the same clock | Adopt it within its verified scope. |
| A policy has a credible points or decision advantage at comparable cost, the evidence rules out the predeclared material loss in the intended use, and independent results support it | Promote even if the global Elo interval includes zero. |
| Forecasts improve and decisions remain unclear | Keep the current player. Run the least expensive paired decision or match test that can resolve the gap. |
| Average is flat with a wide interval, dominated by one hand, or drawn from a subgroup noticed after the run | Keep the current player. Get independent evidence only if a bounded next batch could plausibly change the choice. |
| Clear harm, excessive cost, or no practical upside left to establish | Stop. Save the evidence and its limits, then move to the next item. |

Before swapping, verify the release build and the shared Rust decision path
through Play, Assist and Review. Exercise player-view and actual-deal
Review separately. Deploy under the live hand guard between hands, verify the
running revision and have the previous build ready to restore. Update the
reference pin and retire superseded live paths while keeping reproducible
experiment archives.

## What the agent can do independently

- Each queued experiment records its question, pinned engines, frozen cases,
  command, budget, outcome that advances it, and outcome that stops it. Include the
  scoreboard, result path and next eligible job.
- Rust runs the search. Ordinary scripts schedule, verify and summarize results.
  Use the model for designing a test, interpreting a meaningful result, fixing a
  blocker or reviewing a release. Use the scoreboard for routine progress.
- Prefer deterministic fixed-work checks early. Spend wall-clock comparisons
  on survivors. Freeze choices before expensive scoring, skip replay for exact
  agreements, and allocate more continuation work only where it can change an
  estimate. Count the cost of the screening itself.
  A rare improvement still pays its cost on every affected turn. Estimate how
  often it can change a choice before spending on whole games.
- Start the next ready job when it fits the resource budget. While a job runs,
  reserve time for independent work that will not change its inputs or interfere
  with its measurements. Reuse an existing verified result before running it
  again.
- Report when a result changes the decision, a release completes or a blocker
  needs action. Record why a track is paused and what would reopen it.
  Request input for a change of goal, budget or operational authority.

The scoring and promotion details live in [Comparing Wiezen players](EVALUATION.md).
The product backlog lives in [Current state and priorities](ROADMAP.md).
