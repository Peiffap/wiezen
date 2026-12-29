"""One bounded support and work pilot. No outcome scores or partial retries."""

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from itertools import groupby
from pathlib import Path

from experiments.ordered_measure import blocks, check, header
from experiments.ordered_study.costs import prices
from experiments.ordered_study.files import position, put, read, revision, run
from experiments.quiet_pair import LIBRARY
from rl.measurement import digest

from . import volunteer
from .volunteer_checks import priced

CAP = 4_000_000_000
BASE = 0xDCC0
XOR = 0x2FEE8749D38D86B4
JOBS = volunteer.teachers(BASE)[:16]


def historical_keys(files):
    keys = set()
    hashes = []
    for path in files:
        hashes.append(digest(path))
        if path.name == "games.jsonl":
            keys.update(row["seed"] for row in read(path))
        else:
            for token in re.findall(
                r"(?<!\w)(?:0[xX][a-fA-F0-9]{16}|[0-9]{15,20})(?!\w)", path.read_text()
            ):
                value = int(token, 16 if token[:2].lower() == "0x" else 10)
                if value < 2**64:
                    keys.add(value)
    check(hashes and keys, "Missing exclusion inputs")
    return keys, sorted(hashes)


def exclusions(library, files):
    check(digest(library) == LIBRARY, "Unexpected position library")
    keys, hashes = historical_keys(files)
    seeds = [row["seed"] for row in read(library)]
    check(len(seeds) == 3048, "Missing historical deals")
    keys.update(seeds)
    check(
        not any(BASE <= (k ^ mask) >> 48 < 0xDCE0 for k in keys for mask in (0, XOR)),
        "Reserved stream collision",
    )
    return dict(library=digest(library), files=hashes, distinct=len(keys))


def continuation(c):
    s = volunteer.key(BASE + 11, c["cluster"], c["turn"])
    return f"{position(c)} continuation 16 {s} {s ^ XOR} 16 2 2 0.05 0.5"


def requests(offers):
    if not offers:
        return
    for i, stage in enumerate(("parity", "label-0", "label-1", "label-2")):
        yield stage, [volunteer.selection(c, BASE + 1 + i) for c in offers]
    yield "proxy", [volunteer.proxy(c, 0, 16, start=BASE) for c in offers]
    yield "continuation", [continuation(c) for c in offers]


def freeze(root, probe, source, sha, excluded):
    check(
        re.fullmatch("[0-9a-f]{64}", source) and digest(probe) == sha,
        "Wrong native pin",
    )
    check(
        not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty harness"
    )
    root.mkdir()
    target = root / "probe"
    shutil.copy2(probe, target)
    check(digest(target) == sha, "Probe changed")
    rust = subprocess.check_output(
        ["git", "rev-parse", source + ":rust"], text=True
    ).strip()
    info = dict(sha=sha, revision=source, rust=rust, harness=revision())
    put(root / "probe.json", info)
    put(
        root / "freeze.json",
        dict(probe=info, excluded=excluded, cap=CAP, inputs=JOBS, limit=8),
    )
    return digest(root / "freeze.json")


def charge(log, remaining):
    rows = [
        line.split() for line in log.splitlines() if line.split()[:1] == ["charged"]
    ]
    check(
        len(rows) == 1 and len(rows[0]) == 3 and "1 passed;" in log,
        "Missing or duplicate charge",
    )
    spent, left = map(int, rows[0][1:])
    check(
        spent >= 0 and left >= 0 and spent + left == remaining, "Visit balance mismatch"
    )
    return spent


def pair_cost(c, block):
    header(c, block)
    tag, *values = block[1]
    actor, n, a, u, shadow, extra, displaced, changed, reused, added = map(int, values)
    check(
        tag == "continuation"
        and actor == c["actor"]
        and n == 16
        and min(a, u, extra) >= 0
        and shadow == a + extra,
        "Invalid comparison work",
    )
    counter = Counter()
    for i, row in enumerate(block[2 : 2 + n]):
        name, index, _, stands, same, reuse, _, _, cost = row
        check(
            name == "join"
            and int(index) == i
            and all(x in ("0", "1") for x in (stands, same, reuse))
            and int(cost) >= 0
            and (reuse == "0" or int(cost) == 0)
            and (stands == "0" or same == "1")
            and (same == "0" or (reuse == "1" and row[6] == row[7])),
            "Invalid paired draw",
        )
        counter.update(
            displaced=1 - int(stands),
            changed=1 - int(same),
            reused=int(reuse),
            extra=int(cost),
        )
    check(
        counter
        == Counter(displaced=displaced, changed=changed, reused=reused, extra=extra)
        and reused + added == n,
        "Incomplete paired draws",
    )
    expected = [
        ["forecast", arm, branch, str(action)]
        for arm in ("A", "U")
        for branch in ("continue", "stand")
        for action in c["legal"]
    ]
    rows = block[2 + n :]
    check(
        all(len(r) == 7 for r in rows) and [r[:3] + [r[4]] for r in rows] == expected,
        "Incomplete forecast menu",
    )
    return dict(A=a, U=u, shadow=shadow, extra_in_shadow=extra)


def work(name, path, offers):
    rows = path.read_text().splitlines()
    if name == "auctions":
        games, offers = volunteer.panel(rows, JOBS, limit=8)
        return (
            [g["visits"] for g in games],
            dict(
                deals=len(games),
                openers=sum(g["retained"] for g in games),
                offers=len(offers),
                exchanges=sum(g["exchanges"] for g in games),
                exits=dict(Counter(g["end"] for g in games)),
            ),
            offers,
        )
    if name == "continuation":
        costs = [pair_cost(c, b) for c, b in zip(offers, blocks(rows), strict=True)]
        return (
            [r["A"] + r["U"] + r["shadow"] for r in costs],
            {k: sum(r[k] for r in costs) for k in costs[0]},
            offers,
        )
    if name == "proxy":
        groups = groupby(prices(path.parent / "prices"), lambda r: int(r["case"]))
        costs = []
        for i, (c, b, (j, meter)) in enumerate(
            zip(offers, blocks(rows), groups, strict=True)
        ):
            check(i == j, "Wrong meter index")
            costs.append(priced(c, b, list(meter), 16)["visits"])
    else:
        costs = [
            r["visits"] for r in volunteer.validate(offers, rows, name == "parity")
        ]
    return costs, {}, offers


def execute(root, pin, *, audit=False):
    check(digest(root / "freeze.json") == pin, "Changed pilot freeze")
    (plan,) = read(root / "freeze.json")
    info = plan["probe"]
    check(
        plan["cap"] == CAP
        and plan["inputs"] == JOBS
        and plan["limit"] == 8
        and read(root / "probe.json") == [info]
        and digest(root / "probe") == info["sha"]
        and revision() == info["harness"]
        and not subprocess.check_output(["git", "status", "--porcelain"]),
        "Changed pilot identity",
    )
    ledger = root / "ledger.jsonl"
    check(not (root / "incomplete.json").exists(), "Incomplete pilot")
    if not audit:
        ledger.touch(exist_ok=False)
    entries = []
    left = CAP

    def stage(name, commands, offers):
        nonlocal left
        check(left > 0, "Visit cap exhausted")
        kind = "teacher" if name == "auctions" else "bank"
        meter = 0 if name == "proxy" else None
        folder = root / name
        if not audit:
            folder.mkdir()
            try:
                run(root, folder, kind, commands, meter=meter, cap=left)
            except subprocess.CalledProcessError:
                log = (folder / (kind + ".log")).read_text()
                over = re.search(r"visit cap exceeded by (\d+)", log)
                put(
                    root / "incomplete.json",
                    dict(
                        stage=name,
                        before=left,
                        overshoot=int(over[1]) if over else None,
                    ),
                )
                raise
        src = folder / (kind + ".in")
        out = folder / (kind + ".out")
        log = folder / (kind + ".log")
        (meta,) = read(folder / (kind + ".manifest"))
        (done,) = read(folder / (kind + ".done"))
        driver = (
            "table::ordered_fixtures::ordered_teacher"
            if kind == "teacher"
            else "table::ordered_probe::ordered_bank"
        )
        check(
            meta["cmd"][1:]
            == ["--exact", driver, "--ignored", "--test-threads=1", "--show-output"]
            and meta["binary"] == info
            and meta["revision"] == info["harness"]
            and meta["cap"] == left
            and meta["meter"] == meter
            and meta["source"] == digest(src)
            and src.read_text().splitlines() == commands
            and done["output"] == digest(out)
            and done["prices"]
            == (digest(folder / "prices") if meter is not None else None),
            "Changed pilot stage",
        )
        spent = charge(log.read_text(), left)
        costs, detail, offers = work(name, out, offers)
        check(
            len(costs) == len(commands) and min(costs) >= 0 and sum(costs) == spent,
            "Unreconciled native work",
        )
        entry = dict(
            name=name,
            rows=len(costs),
            max_visits=max(costs),
            before=left,
            spent=spent,
            remaining=left - spent,
            detail=detail,
            hashes={p.name: digest(p) for p in sorted(folder.iterdir())},
        )
        left -= spent
        entries.append(entry)
        if not audit:
            with ledger.open("a") as f:
                print(json.dumps(entry), file=f)
            print(
                name,
                len(costs),
                "requests",
                spent,
                "visits",
                left,
                "remaining",
                flush=True,
            )
        return offers

    offers = stage("auctions", JOBS, [])
    for name, commands in requests(offers):
        stage(name, commands, offers)
    check(
        read(ledger) == entries
        and digest(root / "probe") == info["sha"]
        and digest(root / "freeze.json") == pin,
        "Changed pilot ledger or pin",
    )
    summary = dict(
        freeze=pin,
        ledger=digest(ledger),
        visits=CAP - left,
        remaining=left,
        support=entries[0]["detail"],
    )
    if audit:
        check(read(root / "complete.json") == [summary], "Incomplete pilot")
    else:
        put(root / "complete.json", summary)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    b = modes.add_parser("freeze")
    b.add_argument("root", type=Path)
    b.add_argument("probe", type=Path)
    b.add_argument("source")
    b.add_argument("sha")
    b.add_argument("library", type=Path)
    b.add_argument("inputs", nargs="+", type=Path)
    for name in ("run", "audit"):
        b = modes.add_parser(name)
        b.add_argument("root", type=Path)
        b.add_argument("pin")
    args = p.parse_args()
    root = args.root.resolve()
    if args.mode == "freeze":
        print(
            freeze(
                root,
                args.probe,
                args.source,
                args.sha,
                exclusions(args.library, args.inputs),
            )
        )
    else:
        print(json.dumps(execute(root, args.pin, audit=args.mode == "audit"), indent=2))
