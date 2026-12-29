"""Freeze, collect and audit capped private responder panels without inspecting losses."""

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import (
    CAPPED_DRIVERS,
    position,
    put,
    read,
    revision,
    run,
    stamp,
)
from experiments.quiet_pair import LIBRARY
from rl.measurement import digest

from . import volunteer
from .responder_checks import costs_by_arm


@dataclass(frozen=True)
class Design:
    base: int
    deals: int
    limit: int
    cap: int

    @property
    def jobs(self):
        return volunteer.teachers(self.base)[: self.deals]


PILOT = Design(0xDCE0, 16, 8, 4_000_000_000)
ASSESS = Design(0xDCF0, 144, 64, 36_000_000_000)
PILOT_FREEZE = "9afd01f44b0472d173bfa7229fd2ec60b3f25264fcacbd85cea4850d9903d949"
PILOT_LEDGER = "aeafe59357c260adac34b5e129ff695f96afc91a7596833ce556a1070c3ef1bf"

PREVIOUS = "bfc147f03d81a2f330f72c7deeaf5e91348c7dc821db38ced57e8d5740cc94bc"
LEDGER = "a8ac156ec23cccf365ac4851355a3148afdcdc734280b8a735f8290a6d0df709"
# Smoke and counted inputs cover different batches of the same sampler streams.
SAMPLERS = {
    "outer": (
        "e90f39efcee3cfe78aad171267637c027f36edd148fe1a559d4b0206cd2a25e0",
        "3b90a7f3b0622a223371723ba06ef6aa381df29da17a2ebe9ca827ef3c71209d",
    ),
    "private": (
        "57996b1708dff6beeed832c0bbdb050b6603bfcde37c329f9b6e15980be30721",
        "48a6f491ad469cb5ef785c23d6f5a4909e589b66f34d6956d6460665cddabab8",
    ),
    "picker": (
        "553a6d555474a2d5680e43f285ebc34c31859639704e92e7506d0b95114a9d43",
        "c44824c50e15e7338f38c77a09e08c85ebad38a16b17b31d10a0ad121d47f8d5",
    ),
}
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
            design.base <= (k ^ mask) >> 48 < 0xDD00 for k in keys for mask in (0, XOR)
        ),
        "Reserved stream collision",
    )
    return dict(library=digest(library), files=hashes, distinct=len(keys))


def inventory(previous, samplers, library, files, design=PILOT):
    check(
        digest(previous / "freeze.json") == PREVIOUS
        and digest(previous / "ledger.jsonl") == LEDGER,
        "Wrong prior study",
    )
    (plan,) = read(previous / "freeze.json")
    logs = read(previous / "ledger.jsonl")
    previous_inputs = []
    for entry in logs:
        name = "teacher.in" if entry["name"] == "auctions" else "bank.in"
        path = previous / entry["name"] / name
        check(digest(path) == entry["hashes"][name], "Changed prior input")
        previous_inputs.append(path)
    excluded = exclusions(library, [*files, *previous_inputs], design)
    required = Counter(plan["excluded"]["files"]) + Counter(
        digest(p) for p in previous_inputs
    )
    check(not required - Counter(excluded["files"]), "Missing prior inputs")
    extra = set()
    for pair, folder in zip(SAMPLERS, samplers, strict=True):
        for stage, pin in zip(("smoke", "counts"), SAMPLERS[pair], strict=True):
            path = folder / stage
            check(digest(path / "seal.json") == pin, "Wrong sampler seal")
            meta = json.loads((path / "seal.json").read_text())
            for name, col in (("views", 3), ("micro", 5), ("search", 5)):
                if pair == "picker" and name == "search":
                    continue
                log = path / ("before." + name)
                check(digest(log) == meta["hashes"][log.name], "Changed sampler input")
                extra.update(
                    int(row.split()[col])
                    for row in log.read_text().splitlines()
                    if row.startswith(("view ", "row "))
                )
    # Reserve the complete fixture namespaces, including rejected deals and test seeds.
    check(
        extra and all(0xDC40 <= n >> 48 <= 0xDC4F for n in extra),
        "Unexpected sampler stream",
    )
    check(
        all(
            not (0xDCE0 <= ((domain << 48) ^ XOR) >> 48 <= 0xDCFF)
            for domain in range(0xDC40, 0xDC50)
        ),
        "Sampler companion collision",
    )
    excluded.update(
        previous=PREVIOUS, ledger=LEDGER, samplers=SAMPLERS, sampler_streams=len(extra)
    )
    return excluded


def pilot_inputs(pilot):
    """Reuse only prior requests, binary and file identities. Never load pilot predictions."""
    check(
        digest(pilot / "freeze.json") == PILOT_FREEZE
        and digest(pilot / "ledger.jsonl") == PILOT_LEDGER,
        "Wrong pilot",
    )
    (plan,) = read(pilot / "freeze.json")
    inputs = []
    for entry in read(pilot / "ledger.jsonl"):
        (name,) = [k for k in entry["hashes"] if k.endswith(".in")]
        src = pilot / entry["name"] / name
        check(digest(src) == entry["hashes"][name], "Changed pilot input")
        inputs.append(src)
    check(len(inputs) == 6, "Incomplete pilot")
    return plan, inputs


def assessment(root, pilot, previous, samplers, library, files):
    plan, inputs = pilot_inputs(pilot)
    old = plan["excluded"]
    excluded = inventory(previous, samplers, library, [*files, *inputs], ASSESS)
    required = Counter(old["files"]) + Counter(digest(p) for p in inputs)
    check(not required - Counter(excluded["files"]), "Missing pilot exclusions")
    excluded.update(
        pilot=PILOT_FREEZE, pilot_ledger=PILOT_LEDGER, preflight=old["preflight"]
    )
    probe = plan["probe"]
    return freeze(
        root, pilot / "probe", probe["revision"], probe["sha"], excluded, ASSESS
    )


def requests(offers, design=PILOT):
    if not offers:
        return
    for i, stage in enumerate(("parity", "label-0", "label-1", "label-2")):
        yield stage, [volunteer.selection(c, design.base + 1 + i) for c in offers]
    if design == PILOT:
        yield "replies", reply_requests(offers, design, 0)
    else:
        for i in range(3):
            yield f"replies-{i}", reply_requests(offers, design, i)


def reply_requests(offers, design, repeat):
    rows = []
    for c in offers:
        keys = [
            volunteer.key(design.base + k + repeat, c["cluster"], c["turn"])
            for k in (5, 8, 11)
        ]
        rows.append(" ".join((position(c), *map(str, keys))))
    return rows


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


def attach_openers(rows, offers):
    openers = {
        int(row[1]): int(row[5])
        for line in rows
        if (row := line.split())[0] == "step" and row[2] == "0"
    }
    for offer in offers:
        offer["asker"] = openers[offer["cluster"]]


def preflight(folder):
    """Match the three historical smoke requests to the capped native outputs."""
    inputs = {
        k: (folder / (k + ".in")).read_text().splitlines()
        for k in ("teacher", "replay", "reply")
    }
    check(
        inputs["teacher"] == ["0 500 192 0 256"]
        and inputs["replay"]
        == [f"0 53 paired 192 501 {501 ^ XOR} 4 2 2 0.05 0.5 A select 4 0 0"]
        and inputs["reply"]
        == ["0 53 710 720 730", "0 53,52 711 721 731", "0 53,52,52 712 722 732"],
        "Changed preflight",
    )
    result = {}
    for k in inputs:

        def file(suffix, k=k):
            return folder / (k + "." + suffix)

        check(digest(file("plain")) == digest(file("capped")), "Cap changed outputs")
        plain, short = (file(s + ".log").read_text() for s in ("plain", "short"))
        check(
            "charged " not in plain + short
            and "visit cap exceeded by" in short
            and "1 passed;" in plain,
            "Wrong cap behavior",
        )
        spent = charge(file("capped.log").read_text(), 1_000_000_000)
        rows = file("capped").read_text().splitlines()
        if k == "teacher":
            games, offers = volunteer.panel(rows, inputs[k])
            attach_openers(rows, offers)
            check(len(offers) == 3, "Missing responder views")
            cost = games[0]["visits"]
        elif k == "replay":
            cost = volunteer.validate(offers[:1], rows, True)[0]["visits"]
        else:
            check(
                all(
                    position(c) == " ".join(line.split()[:2])
                    for c, line in zip(offers, inputs[k], strict=True)
                ),
                "Wrong reply prefixes",
            )
            cost = sum(costs_by_arm(offers, rows, inputs[k])[0])
        check(cost == spent, "Unbalanced preflight")
        result[k] = dict(
            visits=cost, output=digest(file("capped")), source=digest(file("in"))
        )
    return result


def work(name, path, offers, design=PILOT):
    rows = path.read_text().splitlines()
    if name == "auctions":
        games, offers = volunteer.panel(rows, design.jobs, limit=design.limit)
        attach_openers(rows, offers)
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

    if name.startswith("replies"):
        repeat = int(name.split("-")[1]) if "-" in name else 0
        return (
            *costs_by_arm(offers, rows, reply_requests(offers, design, repeat)),
            offers,
        )
    return (
        [r["visits"] for r in volunteer.validate(offers, rows, name == "parity")],
        {},
        offers,
    )


def progress(root, stage, entries, cap):
    used = sum(r["spent"] for r in entries)
    page = root / "index.tmp"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Wiezen · Private responder budget</title>
<style>body{{margin:8% auto;padding:1rem;max-width:42rem;font:17px/1.6 system-ui;color:#18323a}}progress{{width:100%;accent-color:#086859}}td,th{{text-align:right;padding:.25rem 1rem}}td:first-child,th:first-child{{text-align:left}}</style>
<h1>Private responder costs</h1><p>{stage} · {stamp()}</p>
<progress max="{cap}" value="{used}"></progress><p>{used:,} of {cap:,} visits charged through {len(entries)} completed stages.</p>
<table><tr><th>Stage</th><th>Requests</th><th>Tree visits</th></tr>
{"".join(f"<tr><td>{r['name']}</td><td>{r['rows']}</td><td>{r['spent']:,}</td></tr>" for r in entries)}
</table><p>Each update follows a whole stage. Only support and work are reported. Labels and forecasts stay separate until verification.</p>
<a href="ledger.jsonl">Download ledger</a>""")
    page.replace(root / "index.html")


def execute(root, pin, *, audit=False):
    check(digest(root / "freeze.json") == pin, "Changed study freeze")
    (plan,) = read(root / "freeze.json")
    info = plan["probe"]
    design = Design(**plan["design"])
    check(
        (
            design == PILOT
            or (
                design == ASSESS
                and plan["excluded"].get("pilot") == PILOT_FREEZE
                and plan["excluded"].get("pilot_ledger") == PILOT_LEDGER
            )
        )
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
        if name.startswith("replies"):
            kind = "replies"
        folder = root / name
        if not audit:
            progress(root, "Started " + name, entries, design.cap)
            folder.mkdir()
            try:
                run(root, folder, kind, commands, cap=left)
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
        driver = CAPPED_DRIVERS[kind]
        check(
            meta["cmd"][0] == str(root / "probe")
            and meta["cmd"][1:]
            == ["--exact", driver, "--ignored", "--test-threads=1", "--show-output"]
            and meta["binary"] == info
            and meta["revision"] == info["harness"]
            and meta["cap"] == left
            and meta["meter"] is None
            and meta["source"] == digest(src)
            and src.read_text().splitlines() == commands
            and done["output"] == digest(out)
            and done["prices"] is None,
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
    modes.add_parser("preflight").add_argument("smoke", type=Path)
    b = modes.add_parser("freeze")
    b.add_argument("root", type=Path)
    b.add_argument("probe", type=Path)
    b.add_argument("source")
    b.add_argument("sha")
    b.add_argument("library", type=Path)
    b.add_argument("smoke", type=Path)
    b.add_argument("previous", type=Path)
    b.add_argument("samplers", nargs=3, type=Path)
    b.add_argument("inputs", nargs="+", type=Path)
    b = modes.add_parser("freeze-assessment")
    b.add_argument("root", type=Path)
    b.add_argument("pilot", type=Path)
    b.add_argument("library", type=Path)
    b.add_argument("previous", type=Path)
    b.add_argument("samplers", nargs=3, type=Path)
    b.add_argument("inputs", nargs="+", type=Path)
    for name in ("run", "audit"):
        b = modes.add_parser(name)
        b.add_argument("root", type=Path)
        b.add_argument("pin")
    args = p.parse_args()
    if args.mode == "preflight":
        print(json.dumps(preflight(args.smoke), indent=2))
        raise SystemExit
    root = args.root.resolve()
    if args.mode == "freeze-assessment":
        print(
            assessment(
                root,
                args.pilot,
                args.previous,
                args.samplers,
                args.library,
                args.inputs,
            )
        )
    elif args.mode == "freeze":
        excluded = inventory(
            args.previous,
            args.samplers,
            args.library,
            [*args.inputs, *args.smoke.glob("*.in")],
        )
        check(
            (args.smoke / "probe.sha256").read_text().split()[0] == args.sha,
            "Wrong preflight probe",
        )
        excluded["preflight"] = preflight(args.smoke)
        print(
            freeze(
                root,
                args.probe,
                args.source,
                args.sha,
                excluded,
            )
        )
    else:
        print(json.dumps(execute(root, args.pin, audit=args.mode == "audit"), indent=2))
