"""Descriptive joined Vraag trick counts on frozen synthetic duplicate blocks."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

import strategy
from experiments.duel_report import trace_rows
from rl.duel import completed
from rl.measurement import digest

# Four already audited, non-neural blocks, in seed order.
BLOCKS = {
    "v2-31010000": "f4a422b8de20619ff2f3edcf045dae386f1884acf128fa129c82733cf7be3515",
    "contraction-31030000": "dd0bb1b66578cdf93c39f0f9e6dde334eb0c576e906edc36a30b91a523608523",
    "inference-uniform-31040000": "8827e9a5bd3a99a3f4c247255c00e546bde9347c9e45edd62a1d6dcdd12766e4",
    "inference-anchor-31050000": "ae4c0031b839cbe2b418ff2b3b07aa425fb21f93ff77a4ee972968ae170b1222",
}
FORECASTS = "f701730f53359be768b682b620da3c4c1a48019059d8dc432bead51379d3eaba"


def bid_forecast(lines, actor, action, stage=0):
    """One joined probe case. Condition on this actor's bid standing.

    Pool all possible volunteers before seeing the realized partnership.
    """
    if action not in (53, 54) or stage not in (0, 1) or actor not in range(4):
        raise ValueError("Expected a Vraag or Meegaan decision")
    seen = set()
    cases = 0
    n = 0
    mass = squares = ask = join = 0.0
    for line in lines:
        if line.startswith("case "):
            cases += 1
            if cases > 1:
                raise ValueError("Expected one forecast case")
        if not line.startswith("joined "):
            continue
        _, bid, step, seat, a, j, standing, count, w, w2, *totals = line.split()
        if (int(bid), int(step)) != (action, stage) or standing == "0":
            continue
        a, j, count = int(a), int(j), int(count)
        w, w2 = float(w), float(w2)
        t = list(map(float, totals))
        if (
            standing != "1"
            or int(seat) != actor
            or actor != (a if action == 53 else j)
            or a == j
            or a not in range(4)
            or j not in range(4)
            or (a, j) in seen
            or (action == 54 and bool(seen))
            or count < 1
            or not 0 < w < math.inf
            or not 0 < w2 < math.inf
            or not 1 - 1e-9 <= w * w / w2 <= count + 1e-9
            or len(t) != 4
            or any(x < 0 for x in t)
            or not math.isclose(sum(t), 13 * w)
        ):
            raise ValueError("Invalid standing joined forecast")
        seen.add((a, j))
        n += count
        mass += w
        squares += w2
        ask += t[a]
        join += t[j]
    if not n:
        return None
    return dict(
        n=n,
        weight=mass,
        ess=mass * mass / squares,
        asker=ask / mass,
        volunteer=join / mass,
    )


def possible_splits(game):
    """The next leader identifies each of the first twelve winners."""
    trace = list(trace_rows(game))
    bids = {action: seat for seat, action, *_ in trace if action in (53, 54)}
    plays = [
        (seat, strategy.DECK[action])
        for seat, action, *_, phase, _ in trace
        if phase == "play"
    ]
    if (
        len(set(bids.values())) != 2
        or len(plays) != 52
        or len({c for _, c in plays}) != 52
    ):
        raise ValueError("Invalid joined Vraag")
    asker, volunteer = bids[53], bids[54]
    splits = {}
    for suit in strategy.SUITS:
        wins = [strategy.trick_winner(plays[i : i + 4], suit) for i in range(0, 52, 4)]
        if wins[:-1] != [p for p, _ in plays[4::4]]:
            continue
        won = [wins.count(p) for p in range(4)]
        outcome = strategy.score_game(game["contract"], 8, won, asker, volunteer)
        if list(outcome["score_changes"]) == game["scores"]:
            splits[suit] = (won[asker], won[volunteer])
    return splits


def joined(board):
    """The turned suit was omitted but must be identical across rotations."""
    rotations = {
        g["rotation"]: possible_splits(g)
        for g in board
        if g["contract"] == "Vraag + meegaan"
    }
    if not rotations:
        return {}
    suits = set(strategy.SUITS).intersection(*rotations.values())
    result = {}
    for r, choices in rotations.items():
        pairs = {choices[s] for s in suits}
        if len(pairs) != 1:
            raise ValueError("Ambiguous or inconsistent trick split")
        result[board[0]["seed"], r] = pairs.pop()
    return result


def estimate(rows):
    """Average eligible rotations within deal and resample whole deals."""
    by_deal = {}
    for (seed, _), values in sorted(rows.items()):
        by_deal.setdefault(seed, []).append(values)
    deals = np.array([np.mean(group, axis=0) for group in by_deal.values()])
    if not len(deals):
        return None
    if len(deals) == 1:
        return [[round(float(value), 3), None, None] for value in deals[0]]
    ids = np.random.default_rng(20261228).integers(len(deals), size=(10000, len(deals)))
    samples = deals[ids].mean(axis=1)
    return (
        np.column_stack(
            (deals.mean(axis=0), *np.quantile(samples, [0.025, 0.975], axis=0))
        )
        .round(3)
        .tolist()
    )


def summarize(pairs):
    return dict(
        deals=len({k[0] for k in pairs}),
        games=len(pairs),
        losses=sum(a + b < 8 for a, b in pairs.values()),
        asker_volunteer_made=estimate(
            {k: (a, b, a + b >= 8) for k, (a, b) in pairs.items()}
        ),
    )


def archive(folder):
    path = folder / "games.jsonl"
    if digest(path) != BLOCKS[folder.name]:
        raise ValueError(f"Unexpected archive for {folder.name}")
    boards = completed(list(map(json.loads, path.read_text().splitlines())), 102)
    return boards


def compare_forecasts(pairs, lines, leaders):
    """The archived diagnostic has two first-turn views and 256 draws each."""
    views = [{}, {}]
    for line in lines:
        seed, rotation, role, ask, join, made = map(int, line.split())
        key = seed, rotation
        if (
            role not in (0, 1)
            or key not in pairs
            or key in views[role]
            or min(ask, join, made) < 0
            or made > 256
            or ask + join > 13 * 256
        ):
            raise ValueError("Invalid first-turn forecast")
        a, j = pairs[key]
        x, y = ask / 256, join / 256
        views[role][key] = (x, y, x - a, y - j, made / 256)
    if any(v.keys() != pairs.keys() for v in views):
        raise ValueError("Incomplete first-turn forecasts")
    results = {}
    for role, name in enumerate(("asker", "volunteer")):
        view = views[role]
        lead = {k: v + pairs[k] for k, v in view.items() if leaders.get(k) == role}
        results[name] = dict(
            first_turn=estimate(view),
            leads=len(lead),
            lead_deals=len({k[0] for k in lead}),
            before_lead=estimate(lead),
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("league", type=Path)
    parser.add_argument(
        "--forecasts", type=Path, help="Archived first-turn diagnostic from ab63a23"
    )
    args = parser.parse_args()
    pairs, leaders = {}, {}
    for name in BLOCKS:
        boards = archive(args.league / name)
        block = {k: v for board in boards for k, v in joined(board).items()}
        for board in boards:
            for g in board:
                key = g["seed"], g["rotation"]
                if key in block:
                    first = g["trace"][-52][0]
                    for seat, bid, *_ in g["trace"][:-52]:
                        if bid in (53, 54) and seat == first:
                            leaders[key] = bid - 53
        print(name, json.dumps(summarize(block)))
        pairs.update(block)
    print("Historical mix", json.dumps(summarize(pairs)))
    if args.forecasts:
        if digest(args.forecasts) != FORECASTS:
            raise ValueError("Expected frozen ab63a23 first-turn forecasts")
        print(
            "First-turn estimates (asker, volunteer, errors, made, plus actuals on leads)",
            json.dumps(
                compare_forecasts(
                    pairs, args.forecasts.read_text().splitlines(), leaders
                )
            ),
        )


if __name__ == "__main__":
    main()
