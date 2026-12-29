"""Measure exposure before choosing the size of the held-apart asker study."""

import argparse
from collections import Counter
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import init, lines, put, run
from rl.measurement import digest

from .panel import parse

SOURCE = "a7ccdbcaaf644e27a18ef8f4c1cccdaf8ac515f78115de24243ca4196d736b93"
SHA = "1ddbda9280ad9dc7403c3d6fcd9e8ea73f7099d1eea6072c96ef82eb7585bf2d"


def screen():
    return [
        f"{(0xDC70 << 48) + i} {(0xDC71 << 48) + i * 256} 192 0 1" for i in range(32)
    ]


def openings(text, requests):
    steps = iter(text.splitlines())
    selected = {}
    visits = 0
    for i, request in enumerate(requests):
        row = next(steps, "").split()
        check(
            len(row) == 15
            and row[:4] == ["step", str(i), "0", "Auction"]
            and row[7] == request.split()[1]
            and row[8] in row[13].split(",")
            and row[10] == "192"
            and next(steps, "").split()[:2] == ["end", str(i)],
            "Invalid opening",
        )
        visits += int(row[9])
        if row[8] == "53":
            selected[i] = row[2:]
    check(next(steps, None) is None, "Extra openings")
    return selected, visits


def redraws(selected, requests):
    for i, row in list(selected.items())[:4]:
        base, seed, *_ = requests[i].split()
        for j in range(4):
            k = i * 256 + j
            token = f"{base}@{row[3]}@{(0xDC72 << 48) + k}"
            play = (0xDC73 << 48) + k * 256
            yield dict(
                cluster=i,
                world=j,
                token=token,
                bid=int(seed),
                play=play,
                generator="strong",
                text=f"{token} {seed} 192 4 A 12 256 {play}",
            )


def support(games):
    def responses(g):
        return [s for s in g["steps"] if s["phase"] == "bid" and 54 in s["legal"]]

    standing = [g for g in games if g["contract"] == "Vraag_+_meegaan"]
    return dict(
        games=len(games),
        exits=dict(Counter(g["contract"] for g in games)),
        opportunities=sum(len(responses(g)) for g in games),
        joins=sum(s["choice"] == 54 for g in games for s in responses(g)),
        standing=len(standing),
        askers=len({g["cluster"] for g in standing}),
        voluntary=sum("first" in g["stages"] for g in standing),
        visits=sum(g["visits"] for g in games),
    )


def pilot(probe, root):
    from wiezen_core import _wiezen_core as native

    check(digest(probe) == SHA, "Incorrect study binary")
    init(root, probe, SOURCE, native)
    requests = screen()
    opening = run(root, root, "teacher", requests)
    selected, visits = openings(opening.read_text(), requests)
    jobs = list(redraws(selected, requests))
    games = []
    if jobs:
        path = run(root, root, "mechanism", [r["text"] for r in jobs])
        text = path.read_text()
        games, _ = parse(text, jobs)
        first = [
            x.split()[2:15]
            for x in text.splitlines()
            if x.startswith("step ") and x.split()[2] == "0"
        ]
        check(
            first == [selected[r["cluster"]] for r in jobs], "Opening replay mismatch"
        )
        lines(root / "games.jsonl", games)
    put(
        root / "support.json",
        dict(
            screened=len(requests),
            initial=len(selected),
            screen_visits=visits,
            **support(games),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("probe", type=Path)
    p.add_argument("root", type=Path)
    args = p.parse_args()
    pilot(args.probe.resolve(), args.root.resolve())
