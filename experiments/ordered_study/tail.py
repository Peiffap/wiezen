"""Recheck one influential, already inspected bid on independent streams."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check
from rl.measurement import digest

from .assessment import original
from .depth import search
from .files import init, lines, put, read, run


def plan():
    for k in range(32):
        for factor in (1, 4) if k < 8 else (1,):
            for arm in "AB" if (k + factor) % 2 else "BA":
                yield (arm, k, (100 if arm == "A" else 96) * factor, "select")
    for k in range(2):
        yield ("B", k, 512, "review")


def details(c, b, a, k, n, mode):
    r = decision(c, b, a, mode, n)
    return dict(
        arm=a,
        rep=k,
        n=n,
        mode=mode,
        choice=r["choice"],
        visits=r["visits"],
        pricing=r["cost"]["outer"][-1],
        actions=r["actions"],
        comparison=r["comparisons"],
    )


def allocation(samples, action):
    bids = [r["actions"][action] for r in samples]
    return [
        dict(
            stage=stage,
            count=len(x),
            draws=mean(v["n"] for v in x),
            ess=mean(v["ess"] for v in x),
            mean_points=mean(v["value"] for v in x),
        )
        for stage in (0, 1)
        if (x := [bid[stage] for bid in bids if stage in bid])
    ]


def report(rows, reviews):
    check(len(reviews) == 2 and len(rows) == 80, "Missing runs")
    out = []
    for arm in "AB":
        for n in (100, 400) if arm == "A" else (96, 384):
            samples = [r for r in rows if r["arm"] == arm and r["n"] == n]
            check(len(samples) == (32 if n <= 100 else 8), "Partial sample")
            losses = [
                mean(
                    v["actions"][52][0]["value"] - v["actions"][r["choice"]][0]["value"]
                    for v in reviews
                )
                for r in samples
            ]
            out.append(
                dict(
                    arm=arm,
                    n=n,
                    count=len(samples),
                    choices=Counter(r["choice"] for r in samples),
                    allocation={a: allocation(samples, a) for a in (52, 72)},
                    survived={
                        a: sum(1 in r["actions"][a] for r in samples) for a in (52, 72)
                    },
                    mean_loss_to_pass=mean(losses),
                    worst_loss_to_pass=max(losses),
                    mean_visits=mean(r["visits"] for r in samples),
                )
            )
    return out


def launch(study, directory, control):
    from wiezen_core import _wiezen_core as native

    pin = json.loads((directory.parent / "probe.json").read_text())
    probe = directory.parent / "probe"
    reference = json.loads((control.parent / "probe.json").read_text())
    check(
        pin["sha"]
        == digest(probe)
        == reference["sha"]
        == digest(control.parent / "probe")
        and pin["revision"] == reference["revision"],
        "Mismatched binary",
    )
    cases = read(directory / "panel.jsonl")
    check(cases == read(control / "panel.jsonl"), "Panel mismatch")
    (c,) = [r for r in cases if r["id"] == "d981000000000013-2"]
    check(c["prefix"] == [53, 55] and c["actor"] == 2, "Wrong tail case")
    frozen = []
    for a, n, folder in (
        ("A", 100, control / "decision"),
        ("B", 96, directory / "selection"),
    ):
        identity = json.loads((folder.parent.parent / "probe.json").read_text())
        archive = original(folder, identity)
        for k in range(2):
            frozen.append(
                details(c, archive[search(c, k, n, 4, 0xD9A1, a)], a, k, n, "select")
            )
    check(
        [x["choice"] for x in frozen] == [52, 52, 72, 52], "Changed original selections"
    )
    init(study, probe, pin["revision"], native)
    put(study / "source.json", pin)
    put(study / "case.json", c)
    lines(study / "original.jsonl", frozen)
    jobs = list(plan())
    path = run(
        study,
        study,
        "bank",
        [
            search(c, k, n, 4, 0xDC20 if mode == "select" else 0xDC21, a).replace(
                " select ", " " + mode + " "
            )
            for a, k, n, mode in jobs
        ],
    )
    with path.open() as f:
        rows = [details(c, b, *args) for b, args in zip(blocks(f), jobs, strict=True)]
    lines(study / "estimates.jsonl", rows)
    put(
        study / "summary.json",
        dict(
            reviews=[
                {a: v["actions"][a][0]["value"] for a in (52, 55, 72)}
                for v in rows[-2:]
            ],
            results=report(rows[:-2], rows[-2:]),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("study", "depth_batch", "reference_batch"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    launch(
        args.study.resolve(), args.depth_batch.resolve(), args.reference_batch.resolve()
    )
