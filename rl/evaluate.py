"""Compare saved networks with a fixed checkpoint or the live Rust player."""

import argparse
import hashlib
import itertools
import json
import math
import os
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import fmean

from checkpoints import checkpoint
from player_names import LABELS, player_name

ENGINES = {
    "neural": "observer_puct_v1",
    "paired": "paired_v1",
    "adaptive": "adaptive_v2",
    "incumbent": "incumbent_v1",
    "auction": "incumbent_v2",
    "contraction": "contract_ranks",
    "inference": "inference",
    "uniform": "uniform",
}
RUST_ONLY = {"incumbent", "auction", "contraction", "inference", "uniform"}
ORDERS = [(0, *others) for others in itertools.permutations((1, 2, 3))]


def rotations(board):
    """Seats of candidate A, candidate B, reference A and reference B.

    Rotating through a different seat order per board avoids playing an
    identical opposite-seat mask twice on a deterministic deal.
    """
    order = ORDERS[board % len(ORDERS)]
    for i in range(4):
        yield order[i:] + order[:i]


def elo_delta(points):
    """Score each board once. One additional draw keeps short sweeps finite."""
    wins = sum(d > 0 for d in points)
    half_draws = (points.count(0) + 1) / 2
    losses = sum(d < 0 for d in points)
    return 400 * math.log10((wins + half_draws) / (losses + half_draws))


def interval(values, statistic, samples=2000):
    """Resample complete paired boards. Flag a degenerate interval explicitly."""
    if len(set(values)) < 2:
        return None
    rng = random.Random(20261228)
    estimates = sorted(
        statistic(rng.choices(values, k=len(values))) for _ in range(samples)
    )
    low, high = estimates[int(samples * 0.025)], estimates[int(samples * 0.975)]
    return (low, high) if low != high else None


def estimate(values, statistic):
    bounds = interval(values, statistic)
    limits = f"{bounds[0]:+.2f}, {bounds[1]:+.2f}" if bounds else "unavailable"
    return f"{statistic(values):+.2f} [{limits}]"


def challenge_status(points, live=True):
    """Decide when to add an opponent. Never infer strength from its clock."""
    decisive = [d for d in points if d]
    if len(points) < 100 or len(points) % 6 or len(decisive) < 30:
        return f"More data needed ({len(points)} boards, {len(decisive)} decisive). Use complete blocks of six, ≥100 boards and ≥30 decisive."
    wins = sum(d > 0 for d in decisive)
    # Wilson lower bound avoids declaring a tiny or perfect sample conclusive.
    n = len(decisive)
    rate = wins / n
    z = 1.96
    lower = (
        rate
        + z * z / (2 * n)
        - z * math.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n))
    ) / (1 + z * z / n)
    bounds = interval(points, fmean)
    floor = bounds[0] if bounds else min(points)
    if rate >= 0.70 and lower > 0.5 and floor > 0:
        challenger = (
            "longer-clock Rust full rollout player"
            if live
            else "stronger frozen MCTS checkpoint"
        )
        decision = f"Add a {challenger} on the same boards. Retain the current opponent for overlap."
    else:
        decision = "Keep the current benchmark."
    return f"{decision} Decisive win rate {rate:.1%}, lower bound {lower:.1%}, points lower bound {floor:+.2f}."


def summarize(candidate, totals, live=False):
    # Each policy occupied eight seats per board, including any redeals.
    left, right = zip(*totals, strict=True)
    differences = [(a - b) / 8 for a, b in totals]
    wins = sum(d > 0 for d in differences)
    ties = differences.count(0)
    losses = len(differences) - wins - ties
    summary = (
        f"{candidate}  points/seat {fmean(left) / 8:+.2f} vs {fmean(right) / 8:+.2f}  "
        f"gap {estimate(differences, fmean)}  boards W/D/L {wins}/{ties}/{losses}  "
        f"ΔElo {estimate(differences, elo_delta)}"
    )
    summary += "\n" + challenge_status(differences, live)
    return summary


def fingerprint(path):
    if path == "live" or not Path(path).is_file():
        return None
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def evaluate(args, candidate, weights, reference, match, stream):
    mode = "policy_only" if args.policy_only else ENGINES[args.engine]
    name = player_name(mode, candidate)
    identity = dict(
        candidate_hash=fingerprint(candidate),
        reference_hash=fingerprint(args.reference),
    )
    duel = args.trace or args.engine != "neural" or args.reference_engine != "neural"

    def play_board(board):
        seed = args.seed + board
        for rotation, seats in enumerate(rotations(board)):
            mask = (1 << seats[0]) | (1 << seats[1])
            params = (
                weights,
                reference,
                seed,
                mask,
                args.card_ms,
                args.bid_ms,
                args.simulations,
                args.policy_only,
                args.reference_clock,
            )
            trace = []
            if duel:
                result, work = match(
                    *params,
                    list(ENGINES).index(args.engine),
                    list(ENGINES).index(args.reference_engine),
                    **({"trace": trace} if args.trace else {}),
                )
            else:
                result, work = match(*params), None
            label, scores, visits, seconds = result
            if (
                not all(len(v) == 4 for v in (scores, visits, seconds))
                or sum(scores) != 0
            ):
                raise ValueError("Expected four seat records and zero-sum settlement")
            yield (
                seats,
                dict(
                    **identity,
                    **(
                        {"trace": trace, "auction_rules": args.auction_rules}
                        if args.trace
                        else {}
                    ),
                    screen=work,
                    candidate=str(candidate),
                    reference=args.reference,
                    candidate_mode=mode,
                    reference_mode="rust_a"
                    if reference is None and args.reference_engine == "neural"
                    else ENGINES[args.reference_engine],
                    reference_card_ms=args.reference_clock[0]
                    if args.reference_clock
                    else args.card_ms,
                    reference_bid_ms=args.reference_clock[1]
                    if args.reference_clock
                    else args.bid_ms,
                    board=board,
                    rotation=rotation,
                    seed=seed,
                    mask=mask,
                    card_ms=args.card_ms,
                    bid_ms=args.bid_ms,
                    simulations=args.simulations,
                    bid_simulations=4 * args.simulations,
                    workers=args.workers,
                    contract=label,
                    scores=scores,
                    visits=visits,
                    seconds=seconds,
                ),
            )

    totals = []
    cumulative = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        # Keep the four rotations together. Only the driver writes output.
        boards = range(args.boards)
        results = (
            map(play_board, boards)
            if args.workers == 1
            else pool.map(lambda i: list(play_board(i)), boards)
        )
        for board, games in enumerate(results):
            left = right = 0
            for rotation, (seats, record) in enumerate(games):
                scores = record["scores"]
                points = sum(scores[p] for p in seats[:2])
                left += points
                cumulative += points
                right += sum(scores[p] for p in seats[2:])
                print(
                    json.dumps(record, separators=(",", ":"), allow_nan=False),
                    file=stream,
                    flush=True,
                )
                print(
                    f"{name}  board {board + 1}/{args.boards}  game {rotation + 1}/4  "
                    f"seats {seats[:2]}  {record['contract']}  {points:+g}  board {left:+g}  total {cumulative:+g}",
                    flush=True,
                )
            totals.append((left, right))
    return summarize(name, totals, live=reference is None)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--engine", "--reference-engine"):
        parser.add_argument(
            flag,
            choices=ENGINES,
            default="neural",
            help="Only neural, paired and adaptive use frozen weights.",
        )
    parser.add_argument("candidates", type=Path, nargs="*")
    parser.add_argument(
        "--reference",
        required=True,
        help="Weights, a run directory (latest checkpoint), or live for the Rust full rollout reference",
    )
    parser.add_argument(
        "--boards",
        type=int,
        default=102,
        help="Use multiples of six for balanced seating",
    )
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Concurrent independent boards (default 1)",
    )
    parser.add_argument(
        "--card-ms", type=int, help="Per card for each player (default 1000)"
    )
    parser.add_argument(
        "--bid-ms",
        type=int,
        help="Per bid for each player (default 15 times card clock)",
    )
    parser.add_argument(
        "--reference-clock",
        nargs=2,
        type=int,
        metavar=("CARD_MS", "BID_MS"),
        help="Override only the reference clock to test a tougher opponent while keeping the candidate fixed.",
    )
    parser.add_argument(
        "--policy-only",
        action="store_true",
        help="Choose the candidate's top legal network action in one pass. Only the reference uses the search budget.",
    )
    parser.add_argument(
        "--simulations",
        type=int,
        default=0,
        help="Fixed simulations per card, four times as many per bid (networks only)",
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="New per-game JSONL file"
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Log public action IDs and seat estimates for offline replay",
    )
    args = parser.parse_args(argv)
    if (args.engine in RUST_ONLY) == bool(args.candidates):
        parser.error("Provide model paths only for neural, paired or adaptive search")
    if args.engine != "neural" or args.reference_engine != "neural":
        if (
            args.simulations
            or args.policy_only
            or (
                args.reference_engine in ("paired", "adaptive")
                and args.reference == "live"
            )
            or (args.reference_engine in RUST_ONLY and args.reference != "live")
            or (
                args.reference_engine in RUST_ONLY
                and args.reference_engine == args.engine
            )
        ):
            parser.error("Rust variants require clocks and a compatible reference")
    if args.workers < 1:
        parser.error("Provide at least one worker")
    if args.boards <= 0 or args.seed < 0 or args.seed + args.boards > 2**64:
        parser.error("Provide a positive board count and unsigned 64-bit deal seeds")
    if args.reference_clock is not None:
        cards, bids = args.reference_clock
        if (
            args.reference != "live"
            or not 1000 <= cards <= 30000
            or not 15000 <= bids <= 120000
        ):
            parser.error(
                "Use --reference-clock with live and valid card and bid milliseconds"
            )
        args.reference_clock = (cards, bids)
    if args.simulations:
        if not 1 <= args.simulations <= 1_000_000 or args.reference == "live":
            parser.error(
                "Fixed simulations require 1 to 1000000 trials and a network reference"
            )
        if args.card_ms is not None or args.bid_ms is not None:
            parser.error("Use either fixed simulations or clocks")
        args.card_ms = args.bid_ms = 0
    else:
        if args.card_ms is None:
            args.card_ms = 1000
        if args.bid_ms is None:
            args.bid_ms = min(120000, args.card_ms * 15)
        if (
            args.boards < 100
            or not 1000 <= args.card_ms <= 30000
            or not 15000 <= args.bid_ms <= 120000
        ):
            parser.error(
                "Use at least 100 boards, 1000–30000 ms per card and 15000–120000 ms per bid"
            )
    return args


def main(argv=None):
    args = parse_args(argv)
    os.environ.setdefault("RAYON_NUM_THREADS", "1")
    from model import load

    from wiezen_core import _wiezen_core as native

    if getattr(native, "RL_SEARCH", None) != "observer_puct_v1":
        raise SystemExit("Rebuild the Wiezen extension with RL support")
    if args.trace:
        args.auction_rules = native.AUCTION_RULES
    # Freeze paths once, even if a separate trainer publishes more weights.
    if args.reference != "live":
        args.reference = str(checkpoint(args.reference))
    args.candidates = [checkpoint(path) for path in args.candidates] or ["live"]
    reference = (
        None if args.reference == "live" else load(Path(args.reference)).export()
    )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    results = []
    with args.output.open("x", encoding="utf-8") as stream:
        budget = (
            f"{args.simulations}/{4 * args.simulations} simulations"
            if args.simulations
            else f"{args.card_ms}/{args.bid_ms} ms"
        )
        mode = (
            "Candidate uses one policy pass · reference only"
            if args.policy_only
            else "Both players search"
        )
        opponent = player_name(
            "rust_a"
            if reference is None and args.reference_engine == "neural"
            else ENGINES[args.reference_engine],
            args.reference,
        )
        if args.reference_clock:
            cards, bids = args.reference_clock
            budget = (
                f"candidate {budget} · reference {cards}/{bids} ms"
                if not args.policy_only
                else f"reference {cards}/{bids} ms"
            )
        print(
            f"Candidate {LABELS['policy_only' if args.policy_only else ENGINES[args.engine]]} · Reference {opponent} · {mode} · card/bid {budget} · {args.boards} boards",
            flush=True,
        )
        for candidate in args.candidates:
            results.append(
                evaluate(
                    args,
                    candidate,
                    None if args.engine in RUST_ONLY else load(candidate).export(),
                    reference,
                    native.rl_duel
                    if args.trace
                    or args.engine != "neural"
                    or args.reference_engine != "neural"
                    else native.rl_match,
                    stream,
                )
            )
    print(
        f"Reference {opponent} · Paired board Elo, half credit for ties and one extra draw."
    )
    print(
        "95% board bootstrap intervals describe this matchup only. Small samples are provisional. "
        "Intervals are unavailable without observed spread."
    )
    if args.boards % len(ORDERS):
        print("Incomplete six-board cycle. Seat layouts are only partially balanced.")
    print(*results, sep="\n")


if __name__ == "__main__":
    main()
