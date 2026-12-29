"""Reprice existing v2 selections against a matched-work A on the same binary."""

import argparse
import json
from pathlib import Path
from statistics import mean

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check
from rl.measurement import digest

from .depth import job, reviewers, save, search
from .files import init, read


def original(folder, binary):
    manifest = json.loads((folder / "bank.manifest").read_text())
    check(
        manifest["binary"] == binary
        and manifest["source"] == digest(folder / "bank.in")
        and digest(folder / "bank.out")
        == json.loads((folder / "bank.done").read_text())["output"],
        "Changed archive",
    )
    with (folder / "bank.in").open() as a, (folder / "bank.out").open() as b:
        pairs = list(zip(map(str.strip, a), blocks(b), strict=True))
    check(len(dict(pairs)) == len(pairs), "Duplicate archive requests")
    return dict(pairs)


def rate(c, rep, left, right, rv):
    row = dict(
        id=c["id"],
        cluster=str(c["seed"]),
        stage=c["stages"][0],
        cohort=c["cohort"],
        rep=rep,
        contract=c["contract"],
        prefix=c["prefix"],
        actor=c["actor"],
        a=left["choice"],
        b=right["choice"],
        work_a=left["visits"],
        work_b=right["visits"],
        draws_a=left["draws"],
        draws_b=right["draws"],
        pricing=right["cost"]["outer"][-1],
    )
    for arm in "AB":
        pair = rv[c["id"], arm]
        values = [
            [r["actions"][o["choice"]][0]["value"] for r in pair] for o in (left, right)
        ]
        row[arm] = dict(values=values, gain=mean(values[1]) - mean(values[0]))
    return row


def compare(study, archive, source, binary):
    root = study / archive.name
    root.mkdir(exist_ok=True)
    cs = read(archive / "panel.jsonl")
    check(read(source / "panel.jsonl") == cs and cs, "Different review positions")
    save(root / "panel.jsonl", cs)
    rv = reviewers(source, cs)
    bp = original(archive / "pilot", binary)
    choices = original(archive / "selection", binary)
    a = job(
        study, root / "pilot", "bank", (search(c, 0, 96, 4, 0xD9A0, "A") for c in cs)
    )
    plan = []
    for c, block in zip(cs, blocks(a.open()), strict=True):
        va = decision(c, block, "A", "select", 96)["visits"]
        vb = decision(c, bp[search(c, 0, 96, 4, 0xD9A0)], "B", "select", 96)["visits"]
        check(va > 0 and vb > 0, "Invalid work")
        plan.append(dict(id=c["id"], a=va, b=vb, count=max(2, round(96 * vb / va))))
    save(root / "plan.jsonl", plan)
    batch = [(c, p["count"], k) for c, p in zip(cs, plan, strict=True) for k in (0, 1)]
    f = job(
        study,
        root / "decision",
        "bank",
        (search(c, k, n, 4, 0xD9A1, "A") for c, n, k in batch),
    )
    results = []
    for (c, n, k), block in zip(batch, blocks(f.open()), strict=True):
        left = decision(c, block, "A", "select", n)
        right = decision(c, choices[search(c, k, 96, 4, 0xD9A1)], "B", "select", 96)
        results.append(rate(c, k, left, right, rv))
    save(root / "pairs.jsonl", results)
    print(archive.name, len(cs), "verified pairs", flush=True)


def launch(study, depth, reviews):
    from wiezen_core import _wiezen_core as native

    binary = json.loads((depth / "probe.json").read_text())
    check(
        binary["sha"] == digest(depth / "probe") and (depth / "gate/passed").exists(),
        "Unverified source",
    )
    folders = sorted(p.parent for p in depth.glob("*/scores.jsonl"))
    ids = [c["id"] for f in folders for c in read(f / "panel.jsonl")]
    check(ids and len(ids) == len(set(ids)), "Missing or repeated case")
    init(study, depth / "probe", binary["revision"], native)
    save(study / "source.jsonl", [binary])
    for f in folders:
        compare(study, f, reviews / ("price-" + f.name), binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("study", "depth", "reviews"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    launch(args.study.resolve(), args.depth.resolve(), args.reviews.resolve())
