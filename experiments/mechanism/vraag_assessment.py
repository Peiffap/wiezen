"""Register, collect or independently recheck the paired Vraag forecasts."""

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

from experiments import vraag_history as history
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

from . import vraag_checks as checks
from . import vraag_controls as controls
from . import vraag_panel as panel

# Require separate review of the native build, control pack and exclusions.
# No source-only checkout can freeze a study or invoke the probe.
SOURCE = "c75d564920ddf5c29000a7a3f59cebac1c52ea57c0c8c56c8baeb489196df747"
PROBE = "2a9dfffdf7cc2d2727396bcc9826fee56704ff74c449aa2b8b8ca8a8e27bfbd6"
EXCLUSIONS = None
LIMIT = panel.LIMIT
COMPILER = "07d48ab705248172ffbfbfbfafb9df9197454d36f22940158cb6ab38a0b6788b"


def clean():
    check(
        not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty harness"
    )
    return revision()


def inputs():
    return [job["text"] for job in panel.designs()]


def freeze(root, probe, inventory, pin):
    check(
        digest(probe) == PROBE
        and digest(inventory) == pin == EXCLUSIONS
        and digest(probe.parent / "compiler.txt") == COMPILER,
        "Unverified probe or exclusions",
    )
    control = controls.preflight(probe.parent / "smoke")
    (prior,) = read(inventory)
    check(
        control["manifest"] == controls.MANIFEST
        and prior["pilot"] == history.PILOT_COMPLETE
        and prior["pilot_inventory"] == history.PILOT_INVENTORY
        and prior["dd60"] == history.PILOT_KEYS
        and prior["previous"] == history.INVENTORY
        and prior["complete"] == history.COMPLETE
        and prior["labels"] == history.LABELS
        and prior["added"][-1] == history.REPLAY
        and len(prior["files"]) == 759
        and prior["controls"] == control["inputs"]
        and prior["reserved"] == history.reservation_id(panel.STUDY.reservation())
        and prior["dd40"]["count"] == 325296
        and prior["dd50"]["count"] == 3903456
        and prior["lead_slots"] == 599379
        and prior["sampler_streams"] == 883,
        "Incomplete exclusions",
    )
    info = dict(
        sha=PROBE,
        compiler=COMPILER,
        revision=SOURCE,
        harness=clean(),
        rust=subprocess.check_output(
            ["git", "rev-parse", SOURCE + ":rust"], text=True
        ).strip(),
    )
    check(
        root.is_absolute() and not root.resolve().is_relative_to(Path.cwd()),
        "Use an external output path",
    )
    root.mkdir()
    shutil.copy2(probe, root / "probe")
    shutil.copyfile(inventory, root / "inventory.json")
    check(
        digest(root / "probe") == PROBE and digest(root / "inventory.json") == pin,
        "Changed registration",
    )
    put(root / "probe.json", info)
    put(
        root / "freeze.json",
        dict(probe=info, inventory=pin, controls=control, inputs=inputs(), cap=LIMIT),
    )
    return digest(root / "freeze.json")


def failure(log, remaining):
    """Report known failed work, preserving an unknown cost on an abrupt exit."""
    loc = re.search(r"case (\d+) ordinal (\d+) arm ([AICB]) used (\d+)", log)
    over = re.search(r"visit cap exceeded by (\d+)", log)
    error = re.search(r"after (\d+) visits", log)
    result = {}
    if loc:
        case = int(loc[1])
        result.update(
            case=case, repeat=case % panel.REPEATS, proposal=int(loc[2]), arm=loc[3]
        )
    if over:
        used = remaining + int(over[1])
    elif "visit cap exhausted before next call" in log or remaining == 0:
        used = remaining
    elif loc or error:
        used = int(loc[4] if loc else error[1])
    else:
        try:
            used = controls.charge(log, remaining)
        except ValueError:
            used = None
    return dict(
        result,
        partial=used,
        total=None if used is None else LIMIT - remaining + used,
        overshoot=None if used is None else max(0, used - remaining),
    )


def progress(root, status, entries):
    used = sum(e["spent"] for e in entries)
    page = root / "index.tmp"
    page.write_text(f"""<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="10">
<title>Wiezen · Vraag forecast assessment</title>
<style>body{{margin:7% auto;padding:1rem;max-width:42rem;font:17px/1.6 system-ui}}progress{{width:100%;accent-color:#086859}}</style>
<h1>Vraag forecast assessment</h1><p>{status} · {stamp()}</p>
<progress max="{LIMIT}" value="{used}"></progress><p>{used:,} of {LIMIT:,} visits through {len(entries)} completed stages.</p>
<p>One shared budget for 576 trajectories and all paired pricing calls. Partial stages are recorded separately.</p>
<a href="ledger.jsonl">Download ledger</a>""")
    page.replace(root / "index.html")


def files(folder):
    return {p.name: digest(p) for p in sorted(folder.iterdir())}


def verify_stage(folder, kind, info, commands, remaining):
    src = folder / (kind + ".in")
    out = folder / (kind + ".out")
    (meta,) = read(folder / (kind + ".manifest"))
    (done,) = read(folder / (kind + ".done"))
    check(
        {p.name for p in folder.iterdir()}
        == {kind + "." + ext for ext in ("in", "out", "manifest", "log", "done")}
        and meta["cmd"]
        == [
            str(folder.parent / "probe"),
            "--exact",
            CAPPED_DRIVERS[kind],
            "--ignored",
            "--test-threads=1",
            "--show-output",
        ]
        and meta["binary"] == info
        and meta["revision"] == info["harness"]
        and meta["cap"] == remaining
        and meta["meter"] is None
        and meta["source"] == digest(src)
        and src.read_bytes() == "".join(cmd + "\n" for cmd in commands).encode()
        and done["output"] == digest(out)
        and done["prices"] is None,
        "Changed stage",
    )
    return controls.charge((folder / (kind + ".log")).read_text(), remaining)


def execute(root, pin, audit):
    check(digest(root / "freeze.json") == pin, "Changed freeze")
    (plan,) = read(root / "freeze.json")
    info = plan["probe"]
    ledger = root / "ledger.jsonl"
    entries = []
    remaining = LIMIT

    def verify():
        check(
            clean() == info["harness"]
            and digest(root / "freeze.json") == pin
            and digest(root / "inventory.json") == plan["inventory"] == EXCLUSIONS
            and read(root / "probe.json") == [info]
            and info["sha"] == digest(root / "probe") == PROBE
            and info["revision"] == SOURCE
            and info["compiler"] == COMPILER
            and plan["controls"]["manifest"] == controls.MANIFEST
            and plan["cap"] == LIMIT
            and plan["inputs"] == inputs()
            and not (root / "incomplete.json").exists(),
            "Changed assessment registration",
        )

    verify()
    if not audit:
        check(not (root / "complete.json").exists(), "Already collected")
        ledger.touch(exist_ok=False)
    views = []
    report = checks.summarize([], [])
    for kind in ("mechanism", "bank"):
        commands = inputs() if kind == "mechanism" else list(panel.requests(views))
        if not commands:
            break
        folder = root / kind
        log = folder / (kind + ".log")
        try:
            if not audit:
                verify()
                progress(root, "Started " + kind, entries)
                folder.mkdir()
                check(remaining > 0, "No budget left for pending work")
                run(root, folder, kind, commands, cap=remaining)
            spent = verify_stage(folder, kind, info, commands, remaining)
            with (folder / (kind + ".out")).open() as f:
                if kind == "mechanism":
                    data, views, detail = panel.trajectories(f.read())
                else:
                    data, report = checks.read_banks(f, views)
                    detail = {
                        a: sum(d["stats"][a + "_visits"] for d in data)
                        for a in checks.ARMS
                    }
                    check(sum(detail.values()) == spent, "Unbalanced arm visits")
            check(
                len(data) == len(commands) and sum(r["visits"] for r in data) == spent,
                "Unbalanced work",
            )
            entry = dict(
                kind=kind,
                rows=len(data),
                before=remaining,
                spent=spent,
                remaining=remaining - spent,
                detail=detail,
                hashes=files(folder),
                output_bytes=(folder / (kind + ".out")).stat().st_size,
            )
            if not audit:
                with ledger.open("a") as out:
                    print(json.dumps(entry), file=out)
                print(kind, len(data), spent, remaining - spent, flush=True)
            entries.append(entry)
            remaining -= spent
        except BaseException:
            if not audit:
                failed = failure(log.read_text() if log.exists() else "", remaining)
                put(
                    root / "incomplete.json",
                    dict(
                        stage=kind,
                        before=remaining,
                        completed=LIMIT - remaining,
                        hashes=files(folder) if folder.is_dir() else {},
                        **failed,
                    ),
                )
                progress(root, "Incomplete · see incomplete.json", entries)
            raise
    verify()
    check(
        read(ledger) == entries
        and all(e["hashes"] == files(root / e["kind"]) for e in entries),
        "Changed assessment ledger",
    )
    summary = dict(
        freeze=pin,
        ledger=digest(ledger),
        visits=LIMIT - remaining,
        remaining=remaining,
        coverage=entries[0]["detail"],
        **report,
    )
    if audit:
        check(read(root / "complete.json") == [summary], "Incomplete assessment")
    else:
        put(root / "complete.json", summary)
        progress(root, "Collected · independent audit required", entries)
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    pre = modes.add_parser("controls")
    pre.add_argument("smoke", type=Path)
    f = modes.add_parser("freeze")
    for item in ("root", "probe", "inventory", "pin"):
        f.add_argument(item, type=str if item == "pin" else Path)
    for mode in ("run", "audit"):
        cmd = modes.add_parser(mode)
        cmd.add_argument("root", type=Path)
        cmd.add_argument("pin")
    args = vars(p.parse_args())
    mode = args.pop("mode")
    if mode == "controls":
        print(json.dumps(controls.preflight(**args), sort_keys=True))
    elif mode == "freeze":
        print(freeze(**args))
    else:
        print(json.dumps(execute(**args, audit=mode == "audit"), indent=2))
