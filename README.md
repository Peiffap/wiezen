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

For Python-only play in a fresh checkout without a compiled extension, use

```sh
uv sync --locked --no-install-project
uv run --no-sync streamlit run app.py
```

After editing Rust, rebuild with
`uv sync --locked --reinstall-package wiezen-assistant`. A stale local binary
can otherwise survive an ordinary sync. See the [build and test guide](docs/ARCHITECTURE.md).

## At the table

1. Enter four distinct names clockwise, starting with yourself. Select the dealer
   and enter your 13 cards, for example `HA C10 SQ` for three of them.
2. Reveal the dealer's last card, then record the compulsory declaration round.
   Record bids clockwise. Pass is final. Displaced bidders can respond again.
   Identify the Troel partner only if the declaration survives bidding.
3. Before the opening lead, record any closed Miserie exchange or expose all
   open Miserie hands. Enter every play. Follow suit when possible. Advice
   estimates how the deal might finish under heuristic play. It can be wrong.
4. Review the four changes and apply the score. The next dealer sits to the
   left. All-pass and declined Vraag redeals also rotate without scoring.

[Table rules](docs/RULES.md) includes an auction diagram, IWWA scoring and
the local Piccolo extension. Completed games are stored locally in
`wiezen_game_history.json`. Back up this file separately. Standings follow
trimmed, case-insensitive player names across seat changes. A different
spelling can create a separate identity.

## Experiments

Use fresh output paths. The following commands run locally.

```sh
uv run python bench_engine.py --deals 256
uv run python tournament_four_player.py --games 4 --output /tmp/wiezen-four.json
uv run python tournament.py --demo --games 2 --output /tmp/wiezen-demo/results.json
uv run python tournament_mc.py --games 4 --horizons 0.001 0.002 0.004 0.008 --output /tmp/wiezen-mc.json
uv run python tournament_mc_paired.py --decks 1 --horizons 0.001 0.002 0.004 0.008 --output /tmp/wiezen-paired.json
uv run python hindsight_audit.py /tmp/wiezen-paired.json
```

- The benchmark compares deterministic trick totals for one fixed contract.
  The four-player runner compares two time budgets per engine, including
  bidding. Use `--python-only` for a mechanics check without Rust.
- The other tournaments isolate Vraag alleen play. The paired experiment
  runs 24 hand permutations per shuffle. Those games share cards and
  should be analyzed as a group.
- Outside `--demo`, `tournament.py` sends observations to a model endpoint
  and may incur costs. Check the endpoint, model and credentials first.
- `tournament_mc.py --audit-existing` updates the file passed to `--output`
  in place. The hindsight script writes a sibling file and uses all hidden
  cards, which were unavailable to players during the game.

See [decisions](docs/DECISIONS.md) and [roadmap](docs/ROADMAP.md) for design
constraints and remaining work.
