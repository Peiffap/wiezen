"""Measure hidden-layer activity and settlement error on shared self-play decisions."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import torch
from checkpoints import checkpoint
from model import load
from train import tensors

from wiezen_core import _wiezen_core as native


def group(contract, features):
    # Game::features uses 928 + phase and seat-relative role flags.
    if 931 not in features:
        return "Exchange" if 930 in features else "Auction"
    declaring = any(i in features for i in (908, 912, 916))
    return contract + (" declaring" if declaring else " defending")


@torch.no_grad()
def measure(models, seed, games):
    """Only the first model generates decisions. Every model sees the same rows."""
    source = models[0].export()
    totals = [defaultdict(lambda: [0, 0, 0, 0.0]) for _ in models]
    for offset in range(0, games, 64):
        episodes = native.rl_self_play(
            source, seed + offset, min(64, games - offset), 48
        )
        groups = defaultdict(list)
        for contract, records in episodes:
            for record in records:
                groups[group(contract, record[0])].append(record)
        for name, records in groups.items():
            x, _, _, target = tensors(records)
            for net, stats in zip(models, totals, strict=True):
                hidden = net.hidden(x).relu()
                active = hidden.count_nonzero(dim=1)
                value = net.head(hidden)[:, -1]
                row = stats[name]
                row[0] += len(records)
                row[1] += int(active.sum())
                row[2] += int((active == 0).sum())
                row[3] += float((value - target).abs().sum()) * 30
    return [
        {
            name: dict(decisions=n, mean_active=units / n, inactive=zero, mae=err / n)
            for name, (n, units, zero, err) in sorted(stats.items())
        }
        for stats in totals
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "models", nargs="+", type=Path, help="First model generates play"
    )
    parser.add_argument("--seed", type=int, default=730010000)
    parser.add_argument("--games", type=int, default=512)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.games < 1 or args.seed < 0 or args.seed + args.games > 2**64:
        parser.error("Use positive games and unsigned 64-bit deal seeds")
    torch.set_num_threads(1)
    paths = [checkpoint(path) for path in args.models]
    with args.output.open("x") as stream:
        results = measure([load(path) for path in paths], args.seed, args.games)
        for path, report in zip(paths, results, strict=True):
            row = dict(
                source=str(paths[0]),
                model=str(path),
                seed=args.seed,
                games=args.games,
                report=report,
            )
            print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
