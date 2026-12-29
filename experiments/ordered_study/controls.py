"""Measure response to scripted prefixes, keeping physical deals fixed."""

import argparse
import json
from pathlib import Path
from statistics import mean

from experiments.ordered_measure import bank, blocks, check, estimate, labels
from experiments.ordered_panel import FIELDS
from rl.measurement import digest

from .files import init, lines, position, put, run, stream

SUFFIX = [52, 52, 72, 52, 52, 52, 39, 1, 5, 3, 0, 23, 7, 17, 21, 18, 9, 13, 15, 32, 29]
PAIRS = {
    "opening": [[]],
    "reopened": [[53, 54, 52, 52], [52, 53, 52, 52, 54]],
    "displaced": [[72, 64, 52, 52, 52], [52, 64, 52, 52, 52]],
    "previous_pass": [[52, 53, 54, 52, 52], [52, 52, 53, 52, 52, 54]],
    "swap_void": [[52, *SUFFIX], [53, *SUFFIX]],
}


BLOCKS = {"opening": 0, "reopened": 1, "displaced": 2, "previous_pass": 4}


def fixtures(native, only=None):
    for name, prefixes in PAIRS.items():
        if only and only != name:
            continue
        i = BLOCKS.get(name)
        quota = 1 if name == "swap_void" else 16
        seeds = (
            [15866181487226585088]
            if name == "swap_void"
            else range((0xDC10 << 48) + i * 256, (0xDC10 << 48) + (i + 1) * 256)
        )
        used = 0
        for seed in seeds:
            try:
                views = [native.position_view(seed, p) for p in prefixes]
            except ValueError:
                continue
            if len(views[0][2]) < (27 if name == "opening" else 2) or any(
                v[1:6] != views[0][1:6] for v in views
            ):
                continue
            if name != "opening" and views[0][3] != "play":
                continue
            for view in views:
                yield dict(
                    zip(FIELDS, view, strict=True),
                    seed=seed,
                    id=f"{name}-{seed}",
                    group=name,
                )
            used += 1
            if used == quota:
                break


def validate(group, rows):
    left = rows[0]
    if group == "swap_void":
        check(any(left["voids"]), "Missing public void")
    roles = ("primary", "partner")
    for row in rows[1:]:
        check(
            all(
                row[k] == left[k]
                for k in (
                    "truth",
                    "known",
                    "feasible",
                    "voids",
                    "turned",
                    "declaration",
                    "caller",
                )
            ),
            "Changed physical deal",
        )
        a, b = [tuple(r[k] for k in roles) for r in (left, row)]
        if group in ("reopened", "previous_pass"):
            check(a == b[::-1] and a[0] != a[1], "Expected exchanged partnership roles")
        else:
            check(a == b, "Changed contract roles")


def variation(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / 2


def compare(x, y):
    check(x["keys"] == y["keys"], "Different proposal banks")
    check(x["owners"]["U"] == y["owners"]["U"], "Changed uniform probabilities")
    p, q = x["owners"]["B"], y["owners"]["B"]
    return variation(x["weights"]["B"], y["weights"]["B"]), mean(
        variation(p[c], q[c]) for c in p
    )


def requests(cases):
    for c in cases:
        for i in range(2):
            for j in range(2):
                yield f"{position(c)} outer 128 {stream(c, 0xDC11, i)} {stream(c, 0xDC12, 2 * i + j)} 4 2 2 0.05 0.5"


def analyze(cases, raw):
    grouped = {}
    for c in cases:
        banks = []
        for _ in range(4):
            r = bank(c, next(raw), 128)
            check(r["weights"]["A"] == r["weights"]["U"], "A changed")
            if c["group"] == "opening":
                check(r["weights"]["B"] == r["weights"]["U"], "Evidence on opening")
            banks.append(r)
        grouped.setdefault(c["id"], []).append(banks)
    check(next(raw, None) is None, "Excess outputs")
    for key, pair in grouped.items():
        first, last = pair[0], pair[-1]
        effect = [compare(x, y) for x, y in zip(first, last, strict=True)]
        noise = [compare(a[i], a[i + 1]) for a in pair for i in (0, 2)]
        yield dict(
            id=key,
            history_tv=mean(v[0] for v in effect),
            repeat_tv=mean(v[0] for v in noise),
            owner_tv=mean(v[1] for v in effect),
            repeat_owner_tv=mean(v[1] for v in noise),
            ess=mean(x["mass"]["B"][4] for a in pair for x in a),
        )


def launch(study, dest, only=None):
    from wiezen_core import _wiezen_core as native

    info = json.loads((study / "probe.json").read_text())
    check(
        digest(native.__file__) == info["bridge"]
        and digest(study / "probe") == info["sha"],
        "Mismatched study executable",
    )
    init(dest, study / "probe", info["revision"], native)
    cases = list(fixtures(native, only))
    check(cases, "No eligible fixtures")
    lines(dest / "panel.jsonl", cases)
    path = run(dest, dest, "labels", map(position, cases))
    matched = {}
    with path.open() as f:
        for c, b in zip(cases, blocks(f), strict=True):
            matched.setdefault(c["id"], []).append(labels(c, b))
    for key, rows in matched.items():
        name = key.split("-")[0]
        check(len(rows) == len(PAIRS[name]), "Partial history pair")
        validate(name, rows)
    path = run(dest, dest, "bank", requests(cases))
    with path.open() as f:
        rows = list(analyze(cases, blocks(f)))
    lines(dest / "pairs.jsonl", rows)
    put(
        dest / "summary.json",
        {
            group: {
                k: estimate(
                    (r["id"], r[k]) for r in rows if r["id"].startswith(group + "-")
                )
                for k in rows[0]
                if k != "id"
            }
            for group in PAIRS
            if not only or group == only
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--group", choices=list(PAIRS))
    args = p.parse_args()
    launch(args.study, args.destination, args.group)
