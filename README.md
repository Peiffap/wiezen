# Wiezen Assistant

Record a four-player Wiezen game in Streamlit, get optional Monte Carlo advice
and keep a local leaderboard. You enter your own hand and every public bid
and play. The assistant checks the information available at the table.

## Run locally

Use uv, Python 3.10–3.13 (the checkout selects 3.11) and a stable Rust toolchain.
From the repository root run

```sh
uv sync --locked
uv run streamlit run app.py
```

After editing Rust or pulling a change to the native interface, rebuild with
`uv sync --locked --reinstall-package wiezen-assistant` and restart Streamlit.
The sidebar confirms Rust is ready. Without the extension you can record
and score games and export saved games. The app disables analysis until a
compatible engine is installed. See the [build guide](docs/ARCHITECTURE.md).

## Play against three bots

Choose **Play against bots** at the top or open `/?mode=practice`.
A fresh hand starts with you left of the dealer. In the sidebar, choose
each seat and its card and bid clocks in seconds, then **Deal a new table**.
Choose Rust A, Rust B with rank grouping, either incumbent version or a
frozen network. Defaults are 0.25 seconds per card and 2 seconds per bid
for interactive play. Tournament minimums apply separately.

The app discovers local numbered safetensors checkpoints in training
directories under `tournament_results/`. Search by cumulative deals, round
within the run, or run name. **Refresh checkpoints** includes new files.
Self-play uses a rolling replay buffer without fixed epochs. The app
loads frozen weights into the Rust search and needs no PyTorch installation.

Choose a legal bid and, when needed, a suit. During play, click a legal card.
Cards follow hearts, clubs, diamonds and spades from two through ace.
Off-suit cards that cannot be played remain visible in **View all cards**.
The table shows open hands and the last trick. **Next deal** keeps practice
totals and rotates the dealer. A new table or browser session clears these
totals. Practice never writes your manual game log.

### Learn from practice

Finish a hand or redeal, then choose **Review this deal** → **Analyze this
deal**. **Deal review** also lists older saved deals. You can return to
**Play** during analysis. Rust gets 60 seconds per bid and 10 seconds per
card. Each decision is saved as it finishes. Resume interrupted reviews
from the same screen.

Select a decision to see your hand, the earlier bids and cards, expected
points (EV), probability of a positive settlement and alternative moves.
A difference of at least 0.50 points triggers a second search. **Revisit**
means both searches preferred the same alternative by at least that much.
Forced plays and exchange decisions are excluded. The estimates are noisy
and adding the gaps together will double-count the effects of earlier moves.

**Patterns** groups repeated differences in three or more distinct deals
and links back to the decisions. It can queue up to ten recent unfinished
reviews. The local archive `practice_history.sqlite3` is separate from the
manual log and survives new tables and browser sessions on the same host.
Everyone using this local app shares the practice archive. Hands discarded
before archiving was available cannot be recovered.

## At the table

1. **Enter the deal.** Enter four distinct names clockwise, starting with you.
   Choose the dealer. Enter all 13 cards, for example
   `H9 HJ HA C2 C10 CQ DK D8 S3 S9 SJ SQ SA`. Record the turned card and
   the four Troel declarations in order.
2. **Compare bids.** Record each player's actual bid. On your turn click
   **Analyse auction**, or turn on automatic analysis in the sidebar. Set
   1–120 seconds per decision, initially 30. The top bid has the highest
   average change to your score over simulated auction continuations.
   **Bid stands** counts how often you get to play that bid. **Make if played**
   and **Points if played** condition on those deals. Passing can still pay
   as a defender. You can compare an unjoined Vraag with a redeal separately.
3. **Play the hand.** Identify a surviving Troel partner, record a dealer's
   exchange or enter the hands of all other open Miserie declarers. Your
   hand is reused if you also bid open. Everyone, including simulated
   players, sees the exposed cards from the first lead. Closed Miserie
   requires no hand entry for opponents. Record one card at a time.
   The assistant tracks the lead, legal plays, current trick and trick counts.
   On your turn it compares legal cards automatically, using 9 seconds by
   default (adjustable from 1 to 30). Forced plays skip the search.
   Choose your own card and record it. Each simulated player searches from
   their own information. The search uses observed outcomes to guide later
   choices in the tree. Even high probabilities are estimates.
4. **Save the result.** Once all payouts are fixed, verify the changes and apply
   the score. The sidebar tracks cumulative points. The dealer rotates left
   after scoring, an all-pass auction or a declined Vraag.
5. **Review and export.** Open **Review & export** and select a saved deal.
   **Run deep review** replays your bids and recorded plays using only the facts
   available then. The default is 45 seconds per bid and 15 per play. One
   bid and 13 plays take about four minutes. Every legal alternative stays
   in the comparison. Full-deal hindsight is available only after all 13 tricks.
   Successful reviews replace earlier deep estimates while preserving the
   original live advice. Download the Markdown report for a discussion or
   JSON for programmatic analysis. Both include the rules, payouts, choices,
   estimates, card history and a prompt for another session. Player names
   are included. Nothing is sent to another session automatically.

[Table rules](docs/RULES.md) includes an auction diagram, IWWA scoring and
the local Piccolo extension. Completed games are stored locally in
`wiezen_game_history.json`. Back up this file separately. Standings follow
trimmed, case-insensitive player names across seat changes. A different
spelling can create a separate identity.

## Experiments

The offline tools live in `experiments/`. Run them as modules from the project
root. Use fresh output paths. For a balanced comparison of Rust players
at 100 and 250 ms, use a multiple of six shuffles and run

```sh
uv run python -m experiments.duplicate --boards 60 --workers 4 --output /tmp/wiezen-match.jsonl
```

Open `/tmp/wiezen-match.live.html` in a browser during the match for
game-by-game results and counts of Rust tree visits. A uses the live
policy. B searches one card per run of consecutive private ranks in a
suit, including inside simulated play and bidding. Public cards break runs.
See [search performance](docs/SEARCH_PERFORMANCE.md).
Both use observed bids and independently recheck finalists. The local page
refreshes every three seconds until the final game. Bidding gets 25
times the card budget by default (2.5 and 6.25 seconds).
Set `--bid-multiplier` to change it. Each shuffle is replayed four times.
Every player gets every hand once. Use `--boards 12` for a shorter,
balanced screening run at the same clocks. The runner defaults to up
to four concurrent games. Set `--workers 1` for serial execution.
The command also writes `wiezen-match.report.md` and `wiezen-match.steps.csv`
beside the log. The report checks legality, compares shared bid and card
choices, audits Pass, shows per-trick counts and estimates paired ratings. See [evaluation](docs/EVALUATION.md).

Other local checks include

```sh
uv run python -m experiments.bench_engine --deals 256
uv run python -m experiments.tournament_four_player --games 4 --output /tmp/wiezen-four.json
uv run python -m experiments.tournament --demo --games 2 --output /tmp/wiezen-demo/results.json
uv run python -m experiments.tournament_mc_paired --decks 1 --horizons 0.1 0.25 0.5 1.0 --output /tmp/wiezen-paired.json
uv run python -m experiments.hindsight_audit /tmp/wiezen-paired.json
```

- The benchmark compares scalar and batch Rust results for one fixed contract.
  The four-player runner compares two budgets, including bidding.
  Use `--baseline control` with `experiments.duplicate` to repeat
  the live player at both clocks. All simulation requires the extension.
- The other tournaments isolate Vraag alleen play. The paired experiment
  runs 24 hand permutations per shuffle. Those games share cards and
  should be analyzed as a group.
- Outside `--demo`, `experiments.tournament` sends observations to a model endpoint
  and may incur costs. Check the endpoint, model and credentials first.
- The hindsight script writes a sibling file and uses all hidden
  cards, which were unavailable to players during the game.

See [decisions](docs/DECISIONS.md) and [roadmap](docs/ROADMAP.md) for design
constraints and remaining work.


See [how Rust searches](docs/ARCHITECTURE.md#bounded-private-search) and
the [experiment backlog](docs/EXPERIMENTS.md) for the comparison protocol.

## Reinforcement learning experiment

See the [isolated PyTorch player](rl/README.md) for self-play, checkpoints
and matches against live Rust. Its Rust module is opt-in. The app keeps
its existing engine and dependencies.
