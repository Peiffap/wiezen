"""Freeze, then collect one isolated panel of matched Rust responder forecasts."""

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

from experiments.ordered_measure import blocks, check, header
from experiments.ordered_study.files import init, put, read, revision
from rl.measurement import digest

from .pool_checks import parse
from .volunteer import collect, proxy, teachers
from .volunteer_checks import choices, sealed_info, stage

START = 0xDCB0
TEACHER_SHA = "d22573e12cff1fc601920d3c88dcf76106abba6e8fbb20aae144388d271621c7"
BRIDGE = "6cdc24c145a1207691f077f4cd7ed1f53d7910eb23fde6ae1b4b1aad38956cb4"


def requests(offers, k):
    return [proxy(c, k, 16, start=START, kind="pools") for c in offers]


def manifest(info):
    jobs = teachers(START)
    check(
        hashlib.sha256(("\n".join(jobs) + "\n").encode()).hexdigest() == TEACHER_SHA,
        "Teacher inputs changed",
    )
    return dict(
        binary=info,
        teacher_sha=TEACHER_SHA,
        domains=["dcb0", "dcba"],
        offers_from_first=64,
        repeats=3,
        teacher=jobs,
        bank="pools 1 request price 16 2 2 0.05 0.5",
        primary="probabilities minus points in single-call join Brier",
    )


def clean():
    check(
        not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty harness"
    )


def freeze(probe, root, source, sha):
    from wiezen_core import _wiezen_core as native

    clean()
    check(
        re.fullmatch("[0-9a-f]{64}", source)
        and digest(probe) == sha
        and digest(native.__file__) == BRIDGE,
        "Wrong source pin or binary",
    )
    init(root, probe, source, native)
    (info,) = read(root / "probe.json")
    check(info["sha"] == sha, "Changed copy")
    put(root / "freeze.json", manifest(info))
    print(digest(root / "freeze.json"))


def frozen(root, pin):
    check(digest(root / "freeze.json") == pin, "Changed freeze")
    (info,) = read(root / "probe.json")
    check(
        read(root / "freeze.json") == [manifest(info)]
        and info["sha"] == digest(root / "probe")
        and info["bridge"] == BRIDGE,
        "Changed study identity",
    )
    return info


def launch(root, pin):
    clean()
    info = frozen(root, pin)
    check(info["harness"] == revision(), "Changed launch code")

    def pricing(stage, offers, k):
        path = stage(f"pools-{k}", requests(offers, k))
        for _ in forecasts(offers, path):
            pass

    collect(root, START, pricing)


def forecasts(offers, path):
    with path.open() as f:
        for c, rows in zip(offers, blocks(f), strict=True):
            header(c, rows)
            yield parse(c, rows)


def load(root, pin):
    info = frozen(root, pin)
    sealed_info(root, info["revision"], info["sha"])
    games, offers = choices(root, info, START)
    for c in offers:
        c["pools"] = []
    for k in range(3 if offers else 0):
        name = f"pools-{k}"
        path = stage(root, info, name, requests(offers, k))
        for c, r in zip(offers, forecasts(offers, path), strict=True):
            c["pools"].append(r)
    return games, offers


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    f = modes.add_parser("freeze")
    f.add_argument("probe", type=Path)
    f.add_argument("root", type=Path)
    f.add_argument("source")
    f.add_argument("sha")
    r = modes.add_parser("run")
    r.add_argument("root", type=Path)
    r.add_argument("pin")
    a = p.parse_args()
    if a.mode == "freeze":
        freeze(a.probe, a.root.resolve(), a.source, a.sha)
    else:
        launch(a.root.resolve(), a.pin)
