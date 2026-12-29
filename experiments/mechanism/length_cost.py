"""Collect matched forecasts and charges. Truth and scoring are separate."""

import argparse
import json
import re
import shutil
import subprocess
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

from . import length_checks as checks
from . import length_history as history
from . import length_panel as panel

LIMIT = panel.LIMIT
CONTROL_INPUTS = {
    "teacher": "9856ef6fe034cec5e5c8280a9de1316fd5ccfabac2d6fa1b59108cf8aa52bd0b",
    "half": "d1725904c627a5797e09708cd02272520b4f8fe07bb2992296efa346ebcae0b7",
    "one": "a51bd56d8e859e5e573c6818cb3003b3feba7407b23b88caee1054ba6460326b",
}


def teacher_jobs():
    return [r["text"] for r in panel.designs()]


def clean():
    check(
        not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty harness"
    )
    return revision()


def preflight(smoke):
    """Verify the #198 synthetic control pack, outside the assessment budget."""
    manifest = smoke.parent / "files.sha256"
    files = {
        name: h for h, name in (r.split() for r in manifest.read_text().splitlines())
    }
    check(
        len(files) == 28
        and files == {p.name: digest(p) for p in smoke.iterdir()}
        and all(files[f"{k}.in"] == v for k, v in CONTROL_INPUTS.items()),
        "Changed synthetic controls",
    )
    check(
        "test result: ok. 6 passed; 0 failed;" in (smoke / "synthetic.log").read_text(),
        "Missing native controls",
    )
    rows = (smoke / "teacher.capped").read_text().splitlines()
    check(
        [r for r in rows if r.startswith("observer ")]
        == ["observer 0 1 3 38 - -", "observer 1 3 3 38 - -"],
        "Changed relative seats",
    )
    teacher = sum(int(r.split()[9]) for r in rows if r.startswith("step "))
    half = (smoke / "half.capped").read_text()
    paired = checks.preflight(half, (smoke / "one.capped").read_text())
    bids = sum(int(r.split()[8]) for r in half.splitlines() if r.startswith("world "))
    meter = (smoke / "half.capped.prices").read_text().splitlines()[1:]
    check(
        len(meter) == 220 and sum(int(r.split()[9]) for r in meter) == bids,
        "Meter cost mismatch",
    )
    for name in CONTROL_INPUTS:
        total = teacher if name == "teacher" else paired
        short = (smoke / f"{name}.short.log").read_text()
        plain = (smoke / f"{name}.plain.log").read_text()
        check(
            files[f"{name}.capped"] == files[f"{name}.plain"]
            and charge((smoke / f"{name}.capped.log").read_text(), total) == total
            and "test result: ok. 1 passed; 0 failed;" in plain
            and "charged " not in plain
            and failure(short, total - 1) == 1
            and "charged " not in short
            and "test result: FAILED." in short,
            "Synthetic debit mismatch",
        )
        if name != "teacher":
            check(
                files[f"{name}.plain.prices"]
                == files[f"{name}.capped.prices"]
                == files["half.capped.prices"],
                "Changed pricing trace",
            )
    return dict(
        manifest=digest(manifest),
        teacher=teacher,
        per_bank=paired,
        bid_visits=bids,
        meter_rows=len(meter),
    )


def freeze(root, probe, source, sha, inventory, pin):
    check(
        source == history.SOURCE and digest(probe) == sha == history.PROBE,
        "Wrong native pin",
    )
    check(digest(inventory) == pin, "Unverified exclusions")
    (excluded,) = read(inventory)
    check(
        excluded["previous"] == history.INVENTORY
        and excluded["complete"] == history.COMPLETE
        and excluded["labels"] == history.LABELS
        and excluded["library"] == history.LIBRARY
        and len(excluded["files"]) >= 740
        and excluded["pilot"] == history.PILOT_COMPLETE
        and excluded["pilot_slots"] == history.PILOT_KEYS
        and all(h in excluded["files"] for h in CONTROL_INPUTS.values())
        and excluded["lead_slots"] == 599379
        and excluded["sampler_streams"] == 883
        and excluded["reserved"] == history.record(panel.reservation(), set()),
        "Unexpected inventory",
    )
    controls = preflight(probe.parent / "smoke")
    info = dict(
        sha=sha,
        revision=source,
        harness=clean(),
        rust=subprocess.check_output(
            ["git", "rev-parse", source + ":rust"], text=True
        ).strip(),
    )
    check(
        root.is_absolute() and not root.resolve().is_relative_to(Path.cwd()),
        "Use an absolute output path outside the checkout",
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
        dict(
            probe=info,
            inventory=pin,
            cap=LIMIT,
            inputs=teacher_jobs(),
            design=panel.STUDY._asdict(),
            controls=controls,
        ),
    )
    return digest(root / "freeze.json")


def charge(log, remaining):
    rows = [
        line.split() for line in log.splitlines() if line.split()[:1] == ["charged"]
    ]
    check(
        len(rows) == 1
        and len(rows[0]) == 3
        and re.search(r"(?m)^test result: ok\. 1 passed; 0 failed;", log),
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


def interrupted(log, remaining):
    over = failure(log, remaining)
    if over is not None:
        return dict(overshoot=over, total_cost=LIMIT + over)
    reported = re.search(r" after (\d+) visits", log)
    if reported and int(reported[1]) <= remaining:
        return dict(overshoot=None, total_cost=LIMIT - remaining + int(reported[1]))
    # A successful native call can still fail the independent output audit.
    try:
        spent = charge(log, remaining)
    except ValueError:
        return dict(overshoot=None, total_cost=None)
    return dict(overshoot=None, total_cost=LIMIT - remaining + spent)


def progress(root, status, entries):
    used = sum(e["spent"] for e in entries)
    page = root / "index.tmp"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="10">
<title>Wiezen · Auction history assessment</title>
<style>body{{margin:7% auto;padding:1rem;max-width:42rem;font:17px/1.6 system-ui}}progress{{width:100%;accent-color:#086859}}td,th{{text-align:right;padding:.25rem 1rem}}td:first-child,th:first-child{{text-align:left}}</style>
<h1>Auction history assessment</h1><p>{status} · {stamp()}</p>
<progress max="{LIMIT}" value="{used}"></progress><p>{used:,} of {LIMIT:,} visits through {len(entries)} completed stages.</p>
<p>One shared budget for generators, all banks and controls. Incomplete stages are retained separately.</p>
<table><tr><th>Stage</th><th>Requests</th><th>Tree visits</th></tr>
{"".join(f"<tr><td>{r['name']}</td><td>{r['rows']}</td><td>{r['spent']:,}</td></tr>" for r in entries)}
</table><a href="ledger.jsonl">Download ledger</a>""")
    page.replace(root / "index.html")


def matched(entries):
    return dict(pairs=sum(e["detail"].get("pairs", 0) for e in entries))


class Ledger:
    def __init__(self, root, pin, audit):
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
            and plan["design"] == panel.STUDY._asdict()
            and self.info["sha"] == history.PROBE
            and self.info["revision"] == history.SOURCE
            and plan["inputs"] == teacher_jobs()
            and digest(root / "inventory.json") == plan["inventory"]
            and read(root / "probe.json") == [self.info]
            and digest(root / "probe") == self.info["sha"]
            and clean() == self.info["harness"],
            "Study identity",
        )
        check(not (root / "incomplete.json").exists(), "Incomplete study")
        if not audit:
            check(not (root / "complete.json").exists(), "Completed study")
            self.ledger.touch(exist_ok=False)

    def stage(self, name, kind, commands, parse):
        folder = self.root / name
        log = folder / (kind + ".log")
        try:
            if not self.audit:
                check(
                    clean() == self.info["harness"]
                    and digest(self.root / "freeze.json") == self.pin
                    and read(self.root / "probe.json") == [self.info]
                    and digest(self.root / "inventory.json") == self.inventory,
                    "Changed registration",
                )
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
                and meta["event_keys"] == (kind == "bank")
                and meta["source"] == digest(src)
                and src.read_text() == "".join(cmd + "\n" for cmd in commands)
                and done["output"] == digest(out)
                and done["prices"] is None,
                "Changed stage",
            )
            spent = charge(log.read_text(), self.remaining)
            with out.open() as f:
                data, detail = parse(f)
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
                failed = interrupted(
                    log.read_text() if log.exists() else "", self.remaining
                )
                put(
                    self.root / "incomplete.json",
                    dict(
                        stage=name,
                        before=self.remaining,
                        completed_cost=LIMIT - self.remaining,
                        **failed,
                        **matched(self.entries),
                    ),
                )
                progress(self.root, "Incomplete at " + name, self.entries)
            raise

    def finish(self):
        check(
            read(self.ledger) == self.entries
            and clean() == self.info["harness"]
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
            coverage=self.entries[0]["detail"],
            **matched(self.entries),
        )
        if self.audit:
            check(read(self.root / "complete.json") == [summary], "Incomplete study")
        else:
            put(self.root / "complete.json", summary)
            progress(self.root, "Collected · audit required", self.entries)
        return summary


def execute(root, pin, audit=False):
    book = Ledger(root, pin, audit)
    inputs = teacher_jobs()

    views = []
    first_bank = {}

    def trajectories(f):
        games, selected, detail = panel.trajectories(f.read())
        views.extend(selected)
        return games, detail

    book.stage("teachers", "mechanism", inputs, trajectories)
    for rep in range(5):
        commands = list(panel.requests(views, rep))
        if commands:

            def parse(f, rep=rep):
                return checks.paired_work(
                    views, rep, (line.removesuffix("\n") for line in f), first_bank
                )

            book.stage(f"banks-{rep}", "bank", commands, parse)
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
