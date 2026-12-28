"""Audit duplicate logs without loading a player or changing a running match."""

import json
import math
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from statistics import fmean

from experiments.position_report import METHODS, action_name
from rl.duel import completed, elo_delta, estimate, net, nomination
from rl.player_names import LABELS


def trace_rows(game):
    """Decode six-field archives and phase-aware records. Never count a swap as play."""
    visits = [0] * 4
    played = 0
    for step, row in enumerate(game["trace"]):
        seat, action, legal, us, count, ev, *extra = row
        if not (
            seat in range(4)
            and action in range(83)
            and 1 <= legal <= 40
            and us >= 0
            and count >= 0
            and (ev is None or math.isfinite(ev))
        ):
            raise ValueError(f"Bad trace on {game['seed']} step {step}")
        if action == 82 or (action < 52 and legal > 13):
            phase = "exchange"
        elif action < 52:
            phase = "play"
        elif action in (80, 81):
            phase = "alone"
        else:
            phase = "auction"
        positive = None
        if extra:
            recorded, positive = extra
            if recorded != phase or (positive is not None and not 0 <= positive <= 1):
                raise ValueError("Inconsistent phase or probability")
        visits[seat] += count
        stage = {
            "auction": "Opening" if not step else "Response",
            "alone": "Unjoined Vraag",
            "play": f"Trick {played // 4 + 1:02}",
            "exchange": "Exchange",
        }[phase]
        yield seat, action, legal, us, count, ev, positive, phase, stage
        played += phase == "play"
    if (
        visits != game["visits"]
        or played % 4
        or played > 52
        or (played == 0) != (game["contract"] == "Redeal")
    ):
        raise ValueError(f"Inconsistent trace totals on {game['seed']}")


def replay(game, native):
    """Optional offline compatibility check. Replay the prefix, never search."""
    prefix = []
    for seat, action, legal, *_, phase, _ in trace_rows(game):
        _, actor, menu, kind, contract, _, _ = native.position_view(
            game["seed"], prefix
        )
        if (
            actor != seat
            or len(menu) != legal
            or action not in menu
            or kind != ("bid" if phase == "auction" else phase)
            or (phase == "play" and contract != game["contract"])
        ):
            raise ValueError(f"Replay mismatch on {game['seed']} step {len(prefix)}")
        prefix.append(action)
    try:
        native.position_view(game["seed"], prefix)
    except ValueError as exc:
        if str(exc) != "finished replay":
            raise
    else:
        raise ValueError("Trace ended before settlement")


def diagnostics(boards):
    work = defaultdict(Counter)
    changes = []
    bids = [Counter(), Counter()]
    contracts = Counter()
    positive = [0, 0]
    for board in boards:
        common = defaultdict(lambda: ([], []))
        for game in board:
            contracts[game["contract"]] += 1
            for seat, score in enumerate(game["scores"]):
                positive[int(not game["mask"] & (1 << seat))] += score > 0
            prefix = []
            if "trace" not in game:
                continue
            for seat, action, legal, us, visits, ev, prob, phase, stage in trace_rows(
                game
            ):
                side = int(not game["mask"] & (1 << seat))
                group = work[stage, side]
                if legal == 1:
                    group["forced"] += 1
                elif phase != "exchange":
                    key = "card_ms" if phase == "play" else "bid_ms"
                    clock = game[("reference_" if side else "") + key]
                    group.update(
                        choices=1, micros=us, visits=visits, over=int(us > 1000 * clock)
                    )
                    actual = game["scores"][seat]
                    if ev is not None:
                        group.update(
                            predictions=1,
                            expected=ev,
                            actual=actual,
                            error=abs(ev - actual),
                        )
                    if prob is not None:
                        group.update(
                            probabilities=1,
                            predicted=prob,
                            gained=int(actual > 0),
                            brier=(prob - (actual > 0)) ** 2,
                        )
                    if phase != "play":
                        bids[side][action_name(action, phase)] += 1
                    # Within a single seed the actor and full prefix fix the observation.
                    common[tuple(prefix), seat, stage, legal][side].append(
                        (action, ev, actual, game["rotation"])
                    )
                prefix.append(action)
        for (prefix, seat, stage, legal), (left, right) in common.items():
            if not left or not right:
                continue
            pairs = list(product(left, right))
            diff = sum(a[0] != b[0] for a, b in pairs)

            def choices(rows):
                return [
                    dict(move=action_name(a, stage), ev=ev, points=pts, rotation=r)
                    for a, ev, pts, r in rows
                ]

            changes.append(
                dict(
                    seed=str(board[0]["seed"]),
                    seat=seat,
                    stage=stage,
                    legal=legal,
                    prefix=prefix,
                    different=diff,
                    pairs=len(pairs),
                    candidate=choices(left),
                    reference=choices(right),
                )
            )
    return dict(
        positive=positive,
        contracts=contracts,
        bids=bids,
        changes=changes,
        work=[dict(stage=k, side=s, **v) for (k, s), v in work.items()],
    )


def audit(directory, target, native=None):
    path = directory / "games.jsonl"
    with path.open("rb") as stream:
        games = [json.loads(line) for line in stream if line.endswith(b"\n")]
    if not games:
        return None
    first = games[0]
    metadata = directory / "build.json"
    build = json.loads(metadata.read_text()) if metadata.exists() else {}
    revision = directory / "revision"
    if revision.exists():
        source = revision.read_text().strip()
        if build.get("revision", source) != source:
            raise ValueError("Revision mismatch")
        build["revision"] = source
    for k, expected in (
        ("workers", first.get("workers")),
        ("opponent", first["reference_mode"]),
        ("seed", first["seed"]),
        ("boards", target),
    ):
        if build.get(k, expected) != expected:
            raise ValueError(f"Manifest mismatch for {k}")
    if first.get("planned_boards", target) != target:
        raise ValueError("Endpoint differs from the planned board count")
    if "build" in first:
        embedded = first["build"]
        if (
            embedded["auction"] != first["auction_rules"]
            or build.get("sha256", embedded["native"]) != embedded["native"]
        ):
            raise ValueError("Inconsistent build metadata")
        build["harness"] = embedded
    boards = completed(games, target)
    if not boards:
        return None
    if len({"trace" in g for g in games}) != 1:
        raise ValueError("Missing trace in traced match")
    if native is not None:
        if native.AUCTION_RULES != first["auction_rules"]:
            raise ValueError("Different replay rules")
        for board in boards:
            for g in board:
                replay(g, native)
    gaps = [sum(map(net, b)) / 4 for b in boards]
    clocks = [(first[p + "card_ms"], first[p + "bid_ms"]) for p in ("", "reference_")]
    modes = [first[k + "_mode"] for k in ("candidate", "reference")]
    details = diagnostics(boards)
    total = sum(gaps) * 4
    return dict(
        name=directory.name,
        build=build,
        rules=first.get("auction_rules"),
        clocks=clocks,
        workers=first.get("workers"),
        seed=str(first["seed"]),
        hashes=[first.get(k + "_hash") for k in ("candidate", "reference")],
        labels=[LABELS[k] for k in modes],
        descriptions=[
            METHODS.get(k, ("", "See the frozen player record."))[1] for k in modes
        ],
        n=len(boards),
        target=target,
        total=total,
        seconds=sum(sum(g["seconds"]) for b in boards for g in b),
        extra=len(games) % 4,
        wdl=[sum(x > 0 for x in gaps), gaps.count(0), sum(x < 0 for x in gaps)],
        points=estimate(gaps, fmean),
        elo=estimate(gaps, elo_delta),
        verdict=nomination(gaps, target, *clocks[0], clocks[1], modes[1]),
        **details,
    )


def render(result):
    template = Path(__file__).with_suffix(".html").read_text()
    return template.replace(
        "__DATA__", json.dumps(result, allow_nan=False).replace("<", r"\u003c")
    )
