"""Play the same 52 cards four times with each agent in every seat."""

import argparse
import itertools
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import strategy
from experiments import live, ratings
from experiments.tournament_four_player import (
    BASELINES,
    CONFIGS,
    DEFAULT_BID_MULTIPLIER,
    lineup,
    play_game,
)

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


def completed_games(pool, meta):
    """Report errors as they happen. Replay a timed-out rotation once at the same clock."""
    pending = range(4 * meta["boards"])
    failed = []
    for attempt in range(2):
        jobs = {
            pool.submit(rotation, (i, meta["seed"]), meta["players"]): i
            for i in pending
        }
        pending = []
        for future in as_completed(jobs):
            index = jobs[future]
            try:
                game = future.result()
            except Exception as exc:
                retry = (
                    attempt == 0
                    and isinstance(exc, ValueError)
                    and str(exc)
                    in {
                        "card budget expired before a complete comparison",
                        "bid budget expired before a complete comparison",
                    }
                )
                print(
                    f"Game {index + 1} · {exc} · {'retry queued' if retry else 'failed'}",
                    flush=True,
                )
                (pending if retry else failed).append(index)
                continue
            if attempt:
                game["timeout_retry"] = True
            yield game
        if not pending:
            break
    if failed:
        raise RuntimeError(
            f"Incomplete tournament. Failed games {sorted(i + 1 for i in failed)}"
        )


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boards", type=int, default=60)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument(
        "--bid-multiplier",
        type=float,
        default=DEFAULT_BID_MULTIPLIER,
        help="Auction time relative to each card budget, including the unjoined Vraag decision (50–120000 ms).",
    )
    parser.add_argument(
        "--baseline",
        choices=BASELINES,
        default="current",
        help="Default current compares the previous B with settlement tie-breaking. Use rust_a for the prior A/B match or rust for its A/A control.",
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
    dashboard = args.output.with_suffix(".live.html")
    overview = args.output.with_suffix(".report.md")
    steps = args.output.with_suffix(".steps.csv")
    for path in (dashboard, overview, steps):
        if path.exists() or path == args.output:
            parser.error(f"Choose fresh result paths ({path})")
    with (
        args.output.open("x") as stream,
        ProcessPoolExecutor(max_workers=args.workers) as pool,
    ):
        meta = dict(
            schema_version=5,
            baseline=args.baseline,
            bid_multiplier=args.bid_multiplier,
            boards=args.boards,
            seed=args.seed,
            players=configs,
            skip_single_card=["rust"],
            workers=args.workers,
            rayon_threads=1,
        )
        print(json.dumps(meta), file=stream, flush=True)
        finished = []
        live.publish(dashboard, meta, finished)
        print(f"Live results · {dashboard.resolve()}", flush=True)
        for game in completed_games(pool, meta):
            print(json.dumps(game), file=stream, flush=True)
            row = live.summary(game)
            finished.append(row)
            live.publish(dashboard, meta, finished)
            index, name, points, bids, plays, _ = row
            print(
                f"{len(finished)}/{4 * args.boards} · game {index} · {name} · {points} · visits {bids} bid / {plays} play",
                flush=True,
            )

    ratings.summarize(args.output)
    print(f"Overview · {overview.resolve()}\nDecision counts · {steps.resolve()}")


if __name__ == "__main__":
    run()
