"""Measure seat-point changes from pruning and reinvestment on recorded Rust scores."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np


def selections(samples, budget):
    """Compare exhaustive, pruned at equal draws, and pruned at equal cost.

    One unit pays for one completed card continuation. Never spend a
    partial sweep, and never touch assessment rows during selection.
    """
    trials, limit, cards = samples.shape
    if not 0 < budget <= limit or cards < 2:
        raise ValueError("Need at least two cards and enough selection draws")
    rows = np.arange(trials)
    active = np.ones((trials, cards), dtype=bool)
    leader = np.zeros(trials, dtype=int)
    remaining = np.full(trials, budget * cards)
    draws = np.zeros(trials, dtype=int)
    totals = np.zeros((trials, cards))
    squares = np.zeros((trials, cards, cards))
    unequal = np.zeros_like(squares, dtype=int)
    for k in range(1, limit + 1):
        widths = active.sum(1)
        running = (widths > 1) & (remaining >= widths)
        if k > budget and not running.any():
            break
        remaining[running] -= widths[running]
        draws += running
        x = samples[:, k - 1]
        # All surviving cards share the same prefix. Inactive columns are
        # retained only for the exhaustive control and never re-enter.
        totals += x
        delta = x[:, :, None] - x[:, None, :]
        squares += delta * delta
        unequal += delta != 0
        new = np.where(active, totals, -np.inf).argmax(1)
        if k >= 8:
            for j in (leader, new):
                gap = totals[rows, j, None] - totals
                margin = (2.75**2 + np.log(k / 8)) * (k * squares[rows, j] - gap**2)
                drop = (gap > 0) & (unequal[rows, j] >= 6) & ((k - 1) * gap**2 > margin)
                active &= ~(running[:, None] & drop)
        leader[running] = new[running]
        if k == budget:
            full = totals.argmax(1)
            fixed = leader.copy()
    widths = active.sum(1)
    capped = (widths > 1) & (remaining >= widths)
    return full, fixed, leader, draws, capped


def audit(values, budget, rng, trials=256, reserve=32):
    if reserve <= 0 or len(values) <= reserve + budget:
        raise ValueError("Leave room for both extra samples and assessment")
    shuffled = values[rng.random((trials, len(values))).argsort(axis=1)]
    full, fixed, final, draws, capped = selections(shuffled[:, :-reserve], budget)
    assessment = shuffled[:, -reserve:].mean(1)
    a, b, c = (assessment[np.arange(trials), pick] for pick in (full, fixed, final))
    result = {
        "extra_draws_rate": (draws > budget).mean(),
        "extra_draws_mean": np.maximum(draws - budget, 0).mean(),
        "capped": capped.mean(),
        "changed": (full != final).mean(),
        "baseline_points": a.mean(),
        "final_points": c.mean(),
    }
    for stage, delta in (("pruning", b - a), ("reinvestment", c - b), ("net", c - a)):
        result.update(
            {
                stage + "_better": (delta > 0).mean(),
                stage + "_worse": (delta < 0).mean(),
                stage + "_gain": np.maximum(delta, 0).mean(),
                stage + "_loss": np.minimum(delta, 0).mean(),
                stage + "_points": delta.mean(),
            }
        )
    return result


def summarize(path, budget):
    rng = np.random.default_rng(116812)
    boards = defaultdict(list)
    for line in path.read_text().splitlines():
        if "DATA " not in line:
            continue
        game, _, depth, _, raw = line.split("DATA ")[-1].split(maxsplit=4)
        if depth == "0":
            boards[game].append(audit(np.asarray(json.loads(raw)), budget, rng))
    # These fixtures contain one game per original board. Resample boards,
    # never positions or permutations of reused data.
    if len(boards) < 2:
        raise ValueError("Expected multiple boards with complete Rust scores")
    keys = list(next(iter(boards.values()))[0])
    data = np.stack(
        [
            np.mean([list(v.values()) for v in group], axis=0)
            for group in boards.values()
        ]
    )
    idx = rng.integers(len(data), size=(10000, len(data)))
    net = data[:, keys.index("net_points")]
    return {
        "source": str(path),
        "budget": budget,
        "boards": len(data),
        "positions": sum(map(len, boards.values())),
        **dict(zip(keys, data.mean(0), strict=True)),
        "net_interval": np.quantile(net[idx].mean(1), [0.025, 0.975]).tolist(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--budget", type=int, default=32)
    args = parser.parse_args()
    print(json.dumps(summarize(args.path, args.budget), indent=2))
