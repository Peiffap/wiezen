"""Collect the registered opening-lead forecasts without label export."""

import argparse
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import (
    CAPPED_DRIVERS,
    put,
    read,
    revision,
    run,
    stamp,
)
from rl.measurement import digest

from . import lead_checks as checks
from . import lead_streams as streams
from .volunteer import panel

LIMIT = 18_000_000_000


def clean():
    check(
        not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty harness"
    )
    return revision()


def freeze(root, probe, source, sha, inventory, pin):
    check(
        re.fullmatch("[0-9a-f]{64}", source) and digest(probe) == sha,
        "Wrong native pin",
    )
    check(digest(inventory) == pin, "Unverified exclusions")
    (excluded,) = read(inventory)
    check(
        excluded["previous"] == streams.PREVIOUS
        and excluded["complete"] == streams.COMPLETE
        and excluded["labels"] == streams.LABELS
        and excluded["library"] == streams.LIBRARY
        and excluded["stopped"] == streams.OLD_STOP
        and excluded["archived"] == streams.OLD_KEYS
        and excluded["archived_requests"] == streams.OLD_LOG
        and excluded["pilot"] == streams.PILOT_DONE
        and excluded["pilot_requests"] == streams.PILOT_LOG
        and excluded["pilot_keys"] == streams.PILOT_KEYS
        and len(excluded["files"]) >= 440
        and excluded["sampler_streams"] == 883
        and excluded["reserved"] == streams.reserve(set()),
        "Unexpected inventory",
    )
    info = dict(
        sha=sha,
        revision=source,
        harness=clean(),
        rust=subprocess.check_output(
            ["git", "rev-parse", source + ":rust"], text=True
        ).strip(),
    )
    root.mkdir()
    target = root / "probe"
    shutil.copy2(probe, target)
    check(digest(target) == sha, "Probe changed")
    put(root / "probe.json", info)
    shutil.copyfile(inventory, root / "inventory.json")
    check(digest(root / "inventory.json") == pin, "Inventory changed")
    put(
        root / "freeze.json",
        dict(probe=info, inventory=pin, cap=LIMIT, inputs=streams.teacher_jobs()),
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
    check(min(spent, left) >= 0 and spent + left == remaining, "Visit balance mismatch")
    return spent


def failure(log, remaining):
    over = re.search(r"visit cap exceeded by (\d+)", log)
    if over:
        return int(over[1])
    if "visit cap exhausted before next call" in log or remaining == 0:
        return 0
    return None


def progress(root, status, entries):
    used = sum(e["spent"] for e in entries)
    page = root / "index.tmp"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="10">
<title>Wiezen · Opening lead assessment</title>
<style>body{{margin:7% auto;padding:1rem;max-width:42rem;font:17px/1.6 system-ui}}progress{{width:100%;accent-color:#086859}}td,th{{text-align:right;padding:.25rem 1rem}}td:first-child,th:first-child{{text-align:left}}</style>
<h1>Opening lead assessment</h1><p>{status} · {stamp()}</p>
<progress max="{LIMIT}" value="{used}"></progress><p>{used:,} of {LIMIT:,} visits through {len(entries)} completed stages.</p>
<p>Only completed pairs count as matched. A stopped stage is reported separately.</p>
<table><tr><th>Stage</th><th>Requests</th><th>Tree visits</th></tr>
{"".join(f"<tr><td>{r['name']}</td><td>{r['rows']}</td><td>{r['spent']:,}</td></tr>" for r in entries)}
</table><a href="ledger.jsonl">Download ledger</a>""")
    page.replace(root / "index.html")


def matched(entries):
    banks = [e for e in entries if e["kind"] == "lead_bank"]
    return dict(
        banks=len(banks),
        pairs=len(banks) // 2,
        complete_deals=len(banks) // 4,
        unmatched=banks[-1]["name"] if len(banks) % 2 else None,
    )


def coverage(entries):
    """Report all complete deals without applying pilot selection thresholds."""
    exits = entries[0]["detail"]["exits"]
    play = exits.get("Play", 0)
    check(
        sum(exits.values()) == streams.DEALS and matched(entries)["banks"] == 4 * play,
        "Incomplete opening coverage",
    )
    opened = entries[1]["detail"] if play else dict(forced=0, coincident=0)
    voluntary = play - opened["forced"]
    distinct = play - opened["coincident"]
    check(0 <= distinct <= voluntary <= play, "Inconsistent control coverage")
    return dict(
        **entries[0]["detail"],
        voluntary=voluntary,
        different=distinct,
        forced=play - voluntary,
        coincident=play - distinct,
    )


class Ledger:
    def __init__(self, root, pin, audit, generator=None):
        self.reader = clean()
        check(audit or generator is None, "Only audits may supply a generation pin")
        self.root = root
        self.pin = pin
        self.audit = audit
        self.entries = []
        self.remaining = LIMIT
        self.ledger = root / "ledger.jsonl"
        check(digest(root / "freeze.json") == pin, "Changed freeze")
        (plan,) = read(root / "freeze.json")
        self.info = plan["probe"]
        self.inventory = plan["inventory"]
        check(
            plan["cap"] == LIMIT
            and plan["inputs"] == streams.teacher_jobs()
            and digest(root / "inventory.json") == plan["inventory"]
            and read(root / "probe.json") == [self.info]
            and digest(root / "probe") == self.info["sha"]
            and self.info["harness"] == (generator or self.reader),
            "Study identity",
        )
        check(not (root / "incomplete.json").exists(), "Incomplete study")
        if not audit:
            check(not (root / "complete.json").exists(), "Completed study")
            self.ledger.touch(exist_ok=False)

    def stage(self, name, kind, commands, parse, *, identical=False):
        folder = self.root / name
        log = folder / (kind + ".log")
        try:
            if not self.audit:
                progress(self.root, "Started " + name, self.entries)
                folder.mkdir()
                run(self.root, folder, kind, commands, cap=self.remaining)
            src = folder / (kind + ".in")
            out = folder / (kind + ".out")
            (meta,) = read(folder / (kind + ".manifest"))
            (done,) = read(folder / (kind + ".done"))
            check(
                meta["cmd"]
                == [
                    str(self.root / "probe"),
                    "--exact",
                    CAPPED_DRIVERS[kind],
                    "--ignored",
                    "--test-threads=1",
                    "--show-output",
                ]
                and meta["binary"] == self.info
                and meta["revision"] == self.info["harness"]
                and meta["cap"] == self.remaining
                and meta["meter"] is None
                and meta["source"] == digest(src)
                and src.read_text() == "".join(cmd + "\n" for cmd in commands)
                and done["output"] == digest(out)
                and done["prices"] is None,
                "Changed stage",
            )
            spent = charge(log.read_text(), self.remaining)
            data, detail = parse(out.read_text().splitlines())
            costs = [r["visits"] for r in data]
            check(
                len(costs) == len(commands) and min(costs) >= 0 and sum(costs) == spent,
                "Unbalanced work",
            )
            entry = dict(
                name=name,
                kind=kind,
                rows=len(costs),
                max_visits=max(costs),
                before=self.remaining,
                spent=spent,
                remaining=self.remaining - spent,
                detail=detail,
                hashes={p.name: digest(p) for p in sorted(folder.iterdir())},
            )
            if identical:
                check(
                    self.entries[-1]["hashes"]["lead_bank.out"]
                    == entry["hashes"]["lead_bank.out"],
                    "Identical lead changed bank",
                )
            if not self.audit:
                with self.ledger.open("a") as f:
                    print(json.dumps(entry), file=f)
                print(
                    name,
                    len(costs),
                    "requests",
                    spent,
                    "visits",
                    entry["remaining"],
                    "remaining",
                    flush=True,
                )
            self.entries.append(entry)
            self.remaining -= spent
            return data
        except BaseException:
            if not self.audit:
                over = failure(log.read_text() if log.exists() else "", self.remaining)
                put(
                    self.root / "incomplete.json",
                    dict(
                        stage=name,
                        before=self.remaining,
                        completed_cost=LIMIT - self.remaining,
                        overshoot=over,
                        total_cost=LIMIT + over if over is not None else None,
                        **matched(self.entries),
                    ),
                )
                progress(self.root, "Incomplete at " + name, self.entries)
            raise

    def finish(self):
        check(
            read(self.ledger) == self.entries
            and clean() == self.reader
            and digest(self.root / "probe") == self.info["sha"]
            and digest(self.root / "freeze.json") == self.pin
            and digest(self.root / "inventory.json") == self.inventory
            and read(self.root / "probe.json") == [self.info]
            and all(
                entry["hashes"]
                == {p.name: digest(p) for p in (self.root / entry["name"]).iterdir()}
                for entry in self.entries
            ),
            "Changed study ledger or pin",
        )
        summary = dict(
            freeze=self.pin,
            ledger=digest(self.ledger),
            visits=LIMIT - self.remaining,
            remaining=self.remaining,
            coverage=coverage(self.entries),
            **matched(self.entries),
        )
        if self.audit:
            check(read(self.root / "complete.json") == [summary], "Incomplete study")
        else:
            put(self.root / "complete.json", summary)
            progress(self.root, "Collected · audit required", self.entries)
        return summary


def execute(root, pin, audit=False, *, generator=None):
    book = Ledger(root, pin, audit, generator)
    inputs = streams.teacher_jobs()

    def auctions(lines):
        rows, _ = panel(lines, inputs)
        return rows, dict(
            exits=dict(Counter(g["end"] for g in rows)),
            exchanges=sum(g["exchanges"] for g in rows),
        )

    games = book.stage("auctions", "teacher", inputs, auctions)
    active = [g for g in games if g["end"] == "Play"]
    if active:

        def openings(lines):
            rows = checks.pairs(active, lines)
            return rows, dict(
                forced=sum(p["forced"] for p in rows),
                coincident=sum(p["teacher"] == p["uniform"] for p in rows),
                draws=sum(p["draws"] for p in rows),
                private=sum(p["private"] for p in rows),
            )

        pairs = book.stage(
            "openings", "lead_pair", [checks.pair_request(g) for g in active], openings
        )
        for name, view, keys, request in checks.jobs(pairs):

            def parse(lines, view=view, keys=keys):
                detail = checks.check_bank(view, keys, lines)
                return [detail], detail

            book.stage(
                name,
                "lead_bank",
                [request],
                parse,
                identical=name.endswith("-uniform")
                and view["teacher"] == view["uniform"],
            )
    return book.finish()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    f = modes.add_parser("freeze")
    for item in ("root", "probe", "source", "sha", "inventory", "pin"):
        f.add_argument(
            item, type=Path if item in ("root", "probe", "inventory") else str
        )
    for mode in ("run", "audit"):
        cmd = modes.add_parser(mode)
        cmd.add_argument("root", type=Path)
        cmd.add_argument("pin")
    args = vars(p.parse_args())
    mode = args.pop("mode")
    if mode == "freeze":
        print(freeze(**args))
    else:
        print(json.dumps(execute(**args, audit=mode == "audit"), indent=2))
