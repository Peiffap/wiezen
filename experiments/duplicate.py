"""Play the same 52 cards four times with each agent in every seat."""

import argparse
import itertools
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import strategy
from experiments.tournament_four_player import CONFIGS, lineup, play_game

# Rotate the three other opponents across successive blocks as well.
ORDERS = [(0, *others) for others in itertools.permutations([1, 2, 3])]


def rotation(job, configs=CONFIGS):
    index, seed = job
    order = ORDERS[(index // 4) % len(ORDERS)]
    game = play_game(
        index,
        seed,
        [configs[i] for i in order],
        single_deal=True,
    )
    game["agent_by_seat"] = [order[i] for i in game["agent_by_seat"]]
    # Keep agent-indexed summaries consistent with the final agent IDs.
    for field in (
        "auction_time",
        "auction_samples",
        "card_time",
        "card_samples",
        "card_decisions",
    ):
        if field in game:
            game[field] = [game[field][order.index(i)] for i in range(4)]
    return game


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boards", type=int, default=60)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument(
        "--bid-multiplier",
        type=float,
        default=3.0,
        help="Auction time relative to each card budget, including the unjoined Vraag decision (50–120000 ms).",
    )
    parser.add_argument(
        "--baseline",
        choices=("rust_previous", "rust"),
        default="rust",
        help="Compare a baseline with current Rust. Select rust to test only the time budgets.",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.boards < 1 or args.workers < 1:
        parser.error("Provide positive board and worker counts")
    try:
        configs = lineup(args.baseline, args.bid_multiplier)
    except ValueError as exc:
        parser.error(str(exc))
    os.environ["RAYON_NUM_THREADS"] = "1"
    strategy.require_native()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with (
        args.output.open("x") as stream,
        ProcessPoolExecutor(max_workers=args.workers) as pool,
    ):
        meta = dict(
            schema_version=2,
            bid_multiplier=args.bid_multiplier,
            boards=args.boards,
            seed=args.seed,
            players=configs,
            skip_single_card=["rust"],
            workers=args.workers,
            rayon_threads=1,
        )
        print(json.dumps(meta), file=stream, flush=True)
        jobs = [(i, args.seed) for i in range(4 * args.boards)]
        for game in pool.map(rotation, jobs, itertools.repeat(configs)):
            print(json.dumps(game), file=stream, flush=True)
            if game["game"] % 4 == 0:
                print(
                    f"Completed board {game['shuffle_block'] + 1}/{args.boards}",
                    flush=True,
                )


if __name__ == "__main__":
    run()
