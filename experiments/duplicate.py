"""Rotate four clocks through the same deals using the native match engine."""

import argparse
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import strategy
from experiments import live, ratings
from rl.measurement import provenance, valid_scores
from rl.rotations import rotations


def clocks_for(cards, multiplier):
    if len(set(cards)) != 4 or any(not 1 <= c <= 30000 for c in cards):
        raise ValueError("Provide four different card clocks from 1 to 30000 ms")
    if not math.isfinite(multiplier) or any(
        not 50 <= c * multiplier <= 120000 for c in cards
    ):
        raise ValueError("Each scaled bid clock must be between 50 and 120000 ms")
    return [(c, round(c * multiplier)) for c in cards]


def rotation(match, meta, board, index, seats):
    seed = meta["seed"] + board
    by_seat = [seats.index(p) for p in range(4)]
    clocks = [meta["clocks"][i] for i in by_seat]
    (contract, scores, visits, seconds), work, trace = match(seed, clocks)
    if not valid_scores(contract, scores):
        raise ValueError(f"Invalid settlement on seed {seed}")
    return dict(
        game=board * 4 + index + 1,
        seed=seed,
        agent_by_seat=by_seat,
        contract=contract,
        scores=scores,
        visits=visits,
        seconds=seconds,
        work=work,
        trace=trace,
    )


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boards", type=int, default=102)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--bid-multiplier", type=float, default=15)
    parser.add_argument(
        "--clocks-ms", nargs=4, type=int, default=[1000, 1500, 2000, 4000]
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if min(args.boards, args.workers) < 1 or not 0 <= args.seed <= 2**64 - args.boards:
        parser.error("Provide positive board and worker counts and a valid seed range")
    try:
        clocks = clocks_for(args.clocks_ms, args.bid_multiplier)
    except ValueError as exc:
        parser.error(str(exc))
    os.environ["RAYON_NUM_THREADS"] = "1"
    native = strategy.require_native()
    meta = dict(
        schema_version=8,
        build=provenance(native),
        engine="rust_a",
        auction_rules=native.AUCTION_RULES,
        seed=args.seed,
        boards=args.boards,
        clocks=clocks,
        workers=args.workers,
    )
    path = args.output
    path.parent.mkdir(exist_ok=True, parents=True)
    dashboard = path.with_suffix(".live.html")
    for sibling in (
        dashboard,
        path.with_suffix(".report.md"),
        path.with_suffix(".steps.csv"),
    ):
        if sibling.exists() or path == sibling:
            parser.error(f"Choose fresh result paths ({sibling})")
    finished = []
    with path.open("x") as stream, ThreadPoolExecutor(max_workers=args.workers) as pool:
        print(json.dumps(meta), file=stream, flush=True)
        live.publish(dashboard, meta, finished)
        print(f"Live results · {dashboard.resolve()}", flush=True)
        jobs = [
            pool.submit(rotation, native.four_clock_match, meta, board, index, seats)
            for board in range(args.boards)
            for index, seats in enumerate(rotations(board))
        ]
        try:
            for future in as_completed(jobs):
                game = future.result()
                print(json.dumps(game, allow_nan=False), file=stream, flush=True)
                row = live.summary(game)
                finished.append(row)
                live.publish(dashboard, meta, finished)
                index, name, points, bids, plays, _ = row
                print(
                    f"{len(finished)}/{len(jobs)} · game {index} · {name} · {points} · visits {bids} bid / {plays} play",
                    flush=True,
                )
        except BaseException:
            for job in jobs:
                job.cancel()
            raise
    ratings.summarize(path)


if __name__ == "__main__":
    run()
