"""Freeze, collect and audit capped continuation panels without inspecting losses."""

import argparse
import json
import math
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import groupby
from pathlib import Path

from experiments.ordered_measure import blocks, check, header
from experiments.ordered_study.costs import prices
from experiments.ordered_study.files import position, put, read, revision, run, stamp
from experiments.quiet_pair import LIBRARY
from rl.measurement import digest

from . import volunteer
from .volunteer_checks import priced


@dataclass(frozen=True)
class Design:
    base: int
    deals: int
    limit: int
    repeats: int
    cap: int

    @property
    def jobs(self):
        return volunteer.teachers(self.base)[: self.deals]


PILOT = Design(0xDCC0, 16, 8, 1, 4_000_000_000)
ASSESS = Design(0xDCD0, 144, 64, 3, 36_000_000_000)
PILOT_FREEZE = "0413826efd6f749f1520271ac4ab827129edae6866b3924ba5ee75df0d1d9e5a"
PILOT_LEDGER = "7621d76cb6e5507a53571819a2eef15a1b3fc3e062f016fe65bc830008fe1d9e"
XOR = 0x2FEE8749D38D86B4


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


def exclusions(library, files, design=PILOT):
    check(digest(library) == LIBRARY, "Unexpected position library")
    keys, hashes = historical_keys(files)
    seeds = [row["seed"] for row in read(library)]
    check(len(seeds) == 3048, "Missing historical deals")
    keys.update(seeds)
    check(
        not any(
            design.base <= (k ^ mask) >> 48 < 0xDCE0 for k in keys for mask in (0, XOR)
        ),
        "Reserved stream collision",
    )
    return dict(library=digest(library), files=hashes, distinct=len(keys))


def continuation(c, domain):
    s = volunteer.key(domain, c["cluster"], c["turn"])
    return f"{position(c)} continuation 16 {s} {s ^ XOR} 16 2 2 0.05 0.5"


def requests(offers, design=PILOT):
    if not offers:
        return
    for i, stage in enumerate(("parity", "label-0", "label-1", "label-2")):
        yield stage, [volunteer.selection(c, design.base + 1 + i) for c in offers]
    for k in range(design.repeats):
        yield (
            f"proxy-{k}",
            [volunteer.proxy(c, k, 16, start=design.base) for c in offers],
        )
        yield (
            f"continuation-{k}",
            [continuation(c, design.base + 11 + k) for c in offers],
        )


def assessment(root, pilot, library, files):
    """Reuse only the verified executable and the inventory of past inputs."""
    check(
        digest(pilot / "freeze.json") == PILOT_FREEZE
        and digest(pilot / "ledger.jsonl") == PILOT_LEDGER,
        "Unverified pilot",
    )
    (plan,) = read(pilot / "freeze.json")
    stages = read(pilot / "ledger.jsonl")
    previous = [
        pilot / r["name"] / ("teacher.in" if r["name"] == "auctions" else "bank.in")
        for r in stages
    ]
    check(
        all(
            digest(p) == r["hashes"][p.name]
            for p, r in zip(previous, stages, strict=True)
        ),
        "Changed study inputs",
    )
    excluded = exclusions(library, [*files, *previous], ASSESS)
    required = Counter(plan["excluded"]["files"]) + Counter(digest(p) for p in previous)
    check(not required - Counter(excluded["files"]), "Missing prior inputs")
    excluded.update(pilot=PILOT_FREEZE, ledger=PILOT_LEDGER)
    info = plan["probe"]
    return freeze(
        root, pilot / "probe", info["revision"], info["sha"], excluded, ASSESS
    )


def freeze(root, probe, source, sha, excluded, design=PILOT):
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
        dict(probe=info, excluded=excluded, design=asdict(design), inputs=design.jobs),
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
            and math.isfinite(float(row[2]))
            and float(row[2]) > 0
            and all(math.isfinite(float(x)) for x in row[6:8])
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
    width = len(c["legal"])
    for start in (0, 2 * width):
        normal = rows[start : start + width]
        stand = rows[start + width : start + 2 * width]
        for menu in (normal, stand):
            check(
                math.isclose(sum(float(r[6]) for r in menu), 1.0)
                and all(
                    0 < float(r[6]) < 1 and math.isfinite(float(r[5])) for r in menu
                ),
                "Invalid native distribution",
            )
        for x, y in zip(normal, stand, strict=True):
            check(
                x[3] == y[3] == normal[0][3]
                and 1 - 1e-8 <= float(x[3]) <= 16 + 1e-8
                and (start == 0 or float(x[3]) == 16),
                "Invalid effective sample size",
            )
            check(x[4] == "54" or x[5] == y[5], "Rival price changed")
            check(changed or x[5:] == y[5:], "Unchanged contract changed forecasts")
    return dict(A=a, U=u, shadow=shadow, extra_in_shadow=extra)


def work(name, path, offers, design=PILOT):
    rows = path.read_text().splitlines()
    if name == "auctions":
        games, offers = volunteer.panel(rows, design.jobs, limit=design.limit)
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
    if name.startswith("continuation-"):
        costs = [pair_cost(c, b) for c, b in zip(offers, blocks(rows), strict=True)]
        return (
            [r["A"] + r["U"] + r["shadow"] for r in costs],
            {k: sum(r[k] for r in costs) for k in costs[0]},
            offers,
        )
    if name.startswith("proxy-"):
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


def progress(root, stage, entries, cap):
    used = sum(r["spent"] for r in entries)
    page = root / "index.tmp"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Wiezen · Continuing auction</title>
<style>body{{margin:8% auto;padding:1rem;max-width:42rem;font:17px/1.6 system-ui;color:#18323a}}progress{{width:100%;accent-color:#086859}}td,th{{text-align:right;padding:.25rem 1rem}}td:first-child,th:first-child{{text-align:left}}</style>
<h1>Continuing the auction</h1><p>{stage} · {stamp()}</p>
<progress max="{cap}" value="{used}"></progress><p>{used:,} of {cap:,} visits charged through {len(entries)} completed stages.</p>
<table><tr><th>Stage</th><th>Requests</th><th>Tree visits</th></tr>
{"".join(f"<tr><td>{r['name']}</td><td>{r['rows']}</td><td>{r['spent']:,}</td></tr>" for r in entries)}
</table><p>Each update follows a whole stage. This page shows the budget used, not a projected fraction of runtime. Outcomes stay sealed until verification.</p>
<a href="ledger.jsonl">Download ledger</a>""")
    page.replace(root / "index.html")


def execute(root, pin, *, audit=False):
    check(digest(root / "freeze.json") == pin, "Changed study freeze")
    (plan,) = read(root / "freeze.json")
    info = plan["probe"]
    design = Design(**plan["design"])
    check(
        design in (PILOT, ASSESS)
        and (design == PILOT or plan["excluded"].get("ledger") == PILOT_LEDGER)
        and plan["inputs"] == design.jobs
        and read(root / "probe.json") == [info]
        and digest(root / "probe") == info["sha"]
        and revision() == info["harness"]
        and not subprocess.check_output(["git", "status", "--porcelain"]),
        "Changed study identity",
    )
    ledger = root / "ledger.jsonl"
    check(not (root / "incomplete.json").exists(), "Incomplete study")
    if not audit:
        ledger.touch(exist_ok=False)
    entries = []
    left = design.cap

    def stage(name, commands, offers):
        nonlocal left
        check(left > 0, "Visit cap exhausted")
        kind = "teacher" if name == "auctions" else "bank"
        meter = 0 if name.startswith("proxy-") else None
        folder = root / name
        if not audit:
            progress(root, "Started " + name, entries, design.cap)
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
            "Changed study stage",
        )
        spent = charge(log.read_text(), left)
        costs, detail, offers = work(name, out, offers, design)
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

    try:
        offers = stage("auctions", design.jobs, [])
        for name, commands in requests(offers, design):
            stage(name, commands, offers)
    except BaseException:
        if not audit:
            progress(root, "Incomplete", entries, design.cap)
        raise
    check(
        read(ledger) == entries
        and digest(root / "probe") == info["sha"]
        and digest(root / "freeze.json") == pin,
        "Changed study ledger or pin",
    )
    summary = dict(
        freeze=pin,
        ledger=digest(ledger),
        visits=design.cap - left,
        remaining=left,
        support=entries[0]["detail"],
    )
    if audit:
        check(read(root / "complete.json") == [summary], "Incomplete study")
    else:
        put(root / "complete.json", summary)
        progress(root, "Collected · audit required", entries, design.cap)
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
    b = modes.add_parser("freeze-assessment")
    b.add_argument("root", type=Path)
    b.add_argument("pilot", type=Path)
    b.add_argument("library", type=Path)
    b.add_argument("inputs", nargs="+", type=Path)
    for name in ("run", "audit"):
        b = modes.add_parser(name)
        b.add_argument("root", type=Path)
        b.add_argument("pin")
    args = p.parse_args()
    root = args.root.resolve()
    if args.mode == "freeze-assessment":
        print(assessment(root, args.pilot, args.library, args.inputs))
    elif args.mode == "freeze":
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
