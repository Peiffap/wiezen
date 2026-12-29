"""One isolated af769ac extension, two serial policies, exact #152 parity."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

from experiments import fixed_build, fixed_pair, quiet_pair, reply_panel
from experiments.fixed_build import capture
from experiments.reply_audit import (
    DRAWS,
    POLICIES,
    REFERENCE,
    ROUNDS,
    analyze,
    validate_round,
)
from rl.measurement import digest

TREE = "fc9724be7514eb3302e4628dbb8a2773f4182aeb14d0ed91173377d5f85cd57e"
RUST = "b31a8823340dd034ca05544361a4ace814c70baab337cd3277d739e5499604e8"
ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def inputs(root, pin):
    manifest = root / "native.json"
    cases = root / "panel/cases.jsonl"
    if digest(manifest) != pin or digest(cases) != reply_panel.CASES:
        raise ValueError("Changed build manifest or panel")
    meta = json.loads(manifest.read_text())
    binary = root / meta["path"]
    checkout = root / "native"
    if (
        (meta["source"], meta["tree"], meta["rust_tree"])
        != (reply_panel.SOURCE, TREE, RUST)
        or meta["dirty"] is not False
        or capture("git", "-C", checkout, "rev-parse", "HEAD") != reply_panel.SOURCE
        or capture("git", "-C", checkout, "status", "--porcelain")
        or binary.resolve().parent != root / "binary-native"
        or digest(binary) != meta["sha"]
        or digest(checkout / "wiezen_core" / binary.name) != meta["sha"]
        or capture("git", "-C", ROOT, "status", "--porcelain")
    ):
        raise ValueError("Unexpected binary, source or dirty checkout")
    return (
        binary,
        read(cases),
        dict(
            build=meta,
            manifest=pin,
            panel=reply_panel.CASES,
            policies=POLICIES,
            draws=DRAWS,
            trace=-1,
            warmup=[0, 1],
            rounds=ROUNDS,
            reference=REFERENCE,
            harness=capture("git", "-C", ROOT, "rev-parse", "HEAD"),
        ),
    )


def identity(workers, plan):
    m = workers["A"]
    if m != workers["B"] or any(
        m.get(k) != v
        for k, v in dict(
            native=plan["build"]["sha"],
            api=14,
            python="3.15.3",
            rayon="1",
            auction="clockwise_reopen_v1",
            rust_a_auction="paired_screen_v2",
            rank_grouping="completed_tricks_v1",
            paired_review=1,
            dirty=False,
            checkout=plan["harness"],
        ).items()
    ):
        raise ValueError("Unexpected policy build or runtime")


def collect(root, pin, out):
    binary, cases, plan = inputs(root, pin)
    folder = out / "pair"
    folder.mkdir()
    with ExitStack() as stack:
        channels = {
            arm: stack.enter_context(fixed_pair.build(binary, name))
            for arm, name in POLICIES.items()
        }
        workers = {arm: fixed_pair.receive(c) for arm, c in channels.items()}
        identity(workers, plan)
        (folder / "settings.json").write_text(
            json.dumps(dict(plan, workers=workers), indent=2)
        )
        with (folder / "pairs.jsonl").open("x") as f:
            rows = []
            for row in fixed_pair.compare(
                channels, cases, DRAWS, ROUNDS, trace_first=True
            ):
                print(json.dumps(row, allow_nan=False), file=f, flush=True)
                rows.append(row)
                if len(rows) == len(cases):
                    validate_round(rows, cases, row["repeat"])
                    rows.clear()


def hashes(out):
    return {
        f: digest(out / f)
        for f in ("load.jsonl", "pair/settings.json", "pair/pairs.jsonl")
    }


def check_saved(out, plan):
    settings = json.loads((out / "pair/settings.json").read_text())
    identity(settings.pop("workers"), plan)
    if settings != plan:
        raise ValueError("Runner identity changed")
    samples = read(out / "load.jsonl")
    if len(samples) < 5 or any(
        not (0 <= s["max_cpu"] < 25 and s["max_cpu"] <= s["sum_cpu"] < 60)
        for s in samples
    ):
        raise ValueError("Missing or contested load samples")


def launch(root, pin, out):
    _, cases, plan = inputs(root, pin)
    out.mkdir()

    def display(start, state):
        quiet_pair.progress(
            out,
            start,
            state,
            "af769ac · Rust A versus bounded replies",
            len(cases),
            ROUNDS + 1,
            DRAWS,
            "The trace and two warmup rounds check parity only.",
        )

    cmd = [
        root / "native/.venv/bin/python",
        "-m",
        "experiments.reply_timing",
        "_collect",
        root,
        pin,
        out,
    ]
    start = quiet_pair.guarded(ROOT, cmd, out, display)
    try:
        if inputs(root, pin)[2] != plan:
            raise ValueError("Source changed during run")
        check_saved(out, plan)
        rows = read(out / "pair/pairs.jsonl")
        analyze(rows, cases)
        (out / "verified.json").write_text(json.dumps(hashes(out)))
    except BaseException:
        display(start, "Invalidated")
        raise
    display(start, "Finished · audit required")


def audit(root, pin, out):
    _, cases, plan = inputs(root, pin)
    if json.loads((out / "verified.json").read_text()) != hashes(out):
        raise ValueError("Changed outputs after quiet run")
    check_saved(out, plan)
    return dict(
        plan=plan, hashes=hashes(out), **analyze(read(out / "pair/pairs.jsonl"), cases)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    b = modes.add_parser("prepare")
    b.add_argument("root", type=Path)
    b.add_argument("library", type=Path)
    for name in ("run", "audit", "_collect"):
        mode = modes.add_parser(name)
        mode.add_argument("root", type=Path)
        mode.add_argument("pin")
        mode.add_argument("out", type=Path)
    a = p.parse_args()
    root = a.root.resolve()
    if a.mode == "prepare":
        root.mkdir()
        reply_panel.export(a.library, root / "panel")
        fixed_build.build(root, "native", reply_panel.SOURCE)
        pin = digest(root / "native.json")
        inputs(root, pin)
        print("Manifest SHA-256", pin)
    else:
        fn = {"run": launch, "audit": audit, "_collect": collect}[a.mode]
        report = fn(root, a.pin, a.out.resolve())
        if report is not None:
            print(json.dumps(report, indent=2, allow_nan=False))
