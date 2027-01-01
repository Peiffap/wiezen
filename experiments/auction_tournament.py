"""Rotate two archived Rust policies through identical deals."""

import argparse
import concurrent.futures
import fcntl
import html
import json
import random
import statistics
import subprocess
import time
from pathlib import Path

from rl.rotations import rotations

TEST = "table::tournament::auction_tournament::process"
POLICIES = ("selective_vraag_v2_meegaan_v1", "joint_auction_play_v3")
ASK = 53
JOIN = 54


class Engine:
    def __init__(self, path, policy):
        self.process = subprocess.Popen(
            [path, "--exact", TEST, "--ignored", "--nocapture", "--quiet"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.send = self.process.stdin
        self.receive = self.process.stdout
        for line in self.receive:
            if line.rstrip() == f"ready\t{policy}":
                return
        raise RuntimeError(f"Engine failed its startup handshake for {policy}")

    def command(self, *words):
        print(*words, file=self.send, flush=True)
        row = self.receive.readline().strip().split("\t")
        if row[0] not in ("state", "pick"):
            raise RuntimeError(f"Unexpected engine response: {row}")
        return row

    def close(self):
        try:
            self.send.close()
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
        finally:
            self.receive.close()


def wait_for_table(guard):
    if guard is None:
        return
    while True:
        with guard.open("rb") as gate:
            try:
                fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                pass
        time.sleep(20)


def same_state(left, right, *command):
    a = left.command(*command)
    b = right.command(*command)
    if a != b:
        raise ValueError(f"Engine states diverged following {command}: {a} versus {b}")
    return a


def game(engines, seed, seats, clocks, guard):
    old, candidate = engines
    state = same_state(old, candidate, "new", seed)
    actions = []
    calls = set()
    while state[1] != "done":
        _, phase, seat, primary, _, _, _, *legal = state
        seat, primary = int(seat), int(primary)
        menu = list(map(int, legal))
        side = int(seat in seats)
        visit, micros, estimate, positive = 0, 0, None, None
        if len(menu) == 1:
            action = menu[0]
        else:
            wait_for_table(guard)
            _, action, ticket, visit, micros, estimate, positive = engines[
                side
            ].command("pick", *clocks)
            action, visit, micros = int(action), int(visit), int(micros)
            estimate = None if estimate == "-" else float(estimate)
            positive = None if positive == "-" else float(positive)
            if ticket in calls:
                raise ValueError("Repeated choice stream within a deal")
            calls.add(ticket)
        actions.append(
            dict(
                phase=phase,
                seat=seat,
                side=side,
                primary=primary,
                action=action,
                can_ask=phase == "bid" and ASK in menu,
                can_join=phase == "bid" and JOIN in menu,
                visits=visit,
                micros=micros,
                estimate=estimate,
                positive=positive,
            )
        )
        state = same_state(old, candidate, "step", action)
    _, _, _, primary, partner, contract, _, *results = state
    score = list(map(float, results[:4]))
    won = list(map(int, results[4:]))
    if len(won) != 4 or sum(score) != 0:
        raise ValueError("Invalid settlement")
    return dict(
        seats=seats,
        primary=int(primary),
        partner=int(partner),
        contract=contract,
        score=score,
        tricks=won,
        moves=actions,
    )


def board(args, number):
    engines = []
    try:
        for path, policy in zip(
            (args.reference, args.candidate), POLICIES, strict=True
        ):
            engines.append(Engine(path, policy))
        results = []
        seed = args.seed + number
        for seats in rotations(number):
            wait_for_table(args.guard)
            results.append(
                game(
                    engines, seed, seats[:2], (args.cards_ms, args.bids_ms), args.guard
                )
            )
        return dict(board=number, seed=seed, games=results)
    finally:
        for engine in engines:
            engine.close()


def interval(gaps):
    if len(gaps) < 2:
        return "—"
    random_generator = random.Random(410526)
    means = sorted(
        statistics.mean(random_generator.choices(gaps, k=len(gaps)))
        for _ in range(5000)
    )
    return f"{statistics.mean(gaps):+.2f} [{means[125]:+.2f}, {means[4874]:+.2f}]"


def scoreboard(directory, rows, goal):
    games = [game for row in rows for game in row["games"]]
    gaps = [
        sum(sum(game["score"][p] for p in game["seats"]) for game in row["games"]) / 8
        for row in rows
    ]
    doc = """<!doctype html><meta charset="utf-8"><title>Auction-aware player tournament</title>
<style>body{font:18px system-ui;max-width:900px;margin:3rem auto}
table{border-collapse:collapse}th,td{padding:9px 14px;border-bottom:1px solid #ccc;text-align:right}td:first-child{text-align:left}</style>"""
    if len(rows) < goal:
        doc += '<meta http-equiv="refresh" content="30">'
    doc += f"""<h1>Auction-aware player vs current player</h1>
<p>{len(rows)} of {goal} deals · {len(games)} games scored.</p>
<p>Candidate’s average points per seat per game, with a 95% interval across deals.
<strong>{interval(gaps)}</strong> Zero means an even match.</p>
<p>Each deal rotates both players through all four seats. Partnership rows below
describe the bids actually reached, which may differ between players.</p>
<table><tr><th>Measure</th><th>Current</th><th>Candidate</th></tr>"""

    def cells(label, values):
        return (
            "<tr>"
            + "".join(f"<td>{html.escape(str(x))}</td>" for x in [label, *values])
            + "</tr>"
        )

    for label, action, mask in (
        ("Vraag", ASK, "can_ask"),
        ("Meegaan", JOIN, "can_join"),
    ):
        rate, forecast, settlement, brier = [], [], [], []
        for side in range(2):
            views = [
                (game, move)
                for game in games
                for move in game["moves"]
                if move["side"] == side and move[mask]
            ]
            moves = [(game, move) for game, move in views if move["action"] == action]
            rate.append(f"{len(moves)} / {len(views)}")
            priced = [
                (game, move) for game, move in moves if move["estimate"] is not None
            ]
            forecast.append(
                f"{statistics.mean(m['estimate'] for _, m in priced):+.2f}"
                if priced
                else "—"
            )
            settlement.append(
                f"{statistics.mean(g['score'][m['seat']] for g, m in priced):+.2f}"
                if priced
                else "—"
            )
            errors = [
                (m["positive"] - (g["score"][m["seat"]] > 0)) ** 2
                for g, m in priced
                if m["positive"] is not None
            ]
            brier.append(
                f"{statistics.mean(errors):.3f} ({len(errors)})" if errors else "—"
            )
        doc += cells(label, rate)
        doc += cells(label + " · mean predicted points", forecast)
        doc += cells(label + " · mean actual points", settlement)
        doc += cells(label + " · positive-score probability loss", brier)
    for s, label in enumerate(("Current asks", "Candidate asks")):
        joined = [
            g
            for g in games
            if g["partner"] >= 0
            and "meegaan" in g["contract"].lower()
            and int(g["primary"] in g["seats"]) == s
        ]
        doc += cells(
            label + " · joined Vraag made",
            [
                f"{sum(g['tricks'][g['primary']] + g['tricks'][g['partner']] >= 8 for g in subset)} / {len(subset)}"
                for side in range(2)
                for subset in (
                    [g for g in joined if int(g["partner"] in g["seats"]) == side],
                )
            ],
        )
    target = directory / "index.html"
    draft = target.with_suffix(".tmp")
    draft.write_text(doc + "</table>", encoding="utf-8")
    draft.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "candidate", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--boards", type=int, default=96)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--cards-ms", type=int, default=1000)
    parser.add_argument("--bids-ms", type=int, default=1000)
    parser.add_argument("--guard", type=Path)
    args = parser.parse_args()
    if not (
        0 <= args.seed < 2**64 - args.boards and args.boards > 0 and args.workers > 0
    ):
        parser.error("Choose valid deal seeds and positive board and worker counts")
    args.output.mkdir()
    manifest = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}
    (args.output / "settings.json").write_text(json.dumps(manifest, indent=2))
    rows = []
    scoreboard(args.output, rows, args.boards)
    with (
        (args.output / "boards.jsonl").open("x") as stream,
        concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool,
    ):
        futures = [pool.submit(board, args, index) for index in range(args.boards)]
        try:
            for future in concurrent.futures.as_completed(futures):
                row = future.result()
                print(json.dumps(row, allow_nan=False), file=stream, flush=True)
                rows.append(row)
                scoreboard(args.output, rows, args.boards)
        except BaseException:
            for future in futures:
                future.cancel()
            raise


if __name__ == "__main__":
    main()
