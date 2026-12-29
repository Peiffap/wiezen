"""Whole-cluster downside and precision diagnostics for paired seat point changes."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from experiments.ordered_measure import check

from .files import read


def downside(pairs):
    groups = defaultdict(list)
    for cluster, gain in pairs:
        groups[cluster].append(gain)
    if not groups:
        return None
    x = np.array([mean(v) for v in groups.values()])
    check(np.isfinite(x).all(), "Non-finite gain")
    center = float(x.mean())
    result = dict(
        n=len(x),
        mean=center,
        negative=mean(mean(int(z < 0) for z in v) for v in groups.values()),
        negative_points=mean(mean(min(z, 0.0) for z in v) for v in groups.values()),
        worst=min(min(v) for v in groups.values()),
        worst_cluster=min(groups, key=lambda g: mean(groups[g])),
        low=None,
        lower95=None,
        high=None,
        leave_one=None,
    )
    if len(x) > 1:
        rng = np.random.default_rng(20270103)
        samples = np.concatenate(
            [
                x[rng.integers(len(x), size=(500, len(x)))].mean(axis=1)
                for _ in range(20)
            ]
        )
        result["low"], result["lower95"], result["high"] = np.quantile(
            samples, [0.025, 0.05, 0.975]
        ).tolist()
        reduced = (x.sum() - x) / (len(x) - 1)
        result["leave_one"] = [float(reduced.min()), float(reduced.max())]
    return result


def display(s):
    if s is None:
        return "—"
    if s["low"] is None:
        return f"{s['mean']:+.3f} (one cluster)"
    return f"{s['mean']:+.3f} [{s['low']:+.3f}, {s['high']:+.3f}]"


def summarize(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["id"]].append(r)
    check(
        all(
            sorted(x["rep"] for x in v) == [0, 1]
            and len({x["cluster"] for x in v}) == 1
            for v in by.values()
        ),
        "Missing replicate",
    )

    def ratio(v):
        return sum(x["work_b"] for x in v) / sum(x["work_a"] for x in v)

    summary = {}
    for part in ["all", "later", "alone", "early", "middle", "late", 5, 10]:
        subset = [
            r
            for v in by.values()
            if (
                abs(ratio(v) - 1) <= part / 100 + 1e-10
                if isinstance(part, int)
                else part == "all" or part == v[0]["stage"]
            )
            for r in v
        ]
        if not subset:
            continue

        def stat(f):
            return downside((x["cluster"], f(x)) for x in subset)

        s = {k: stat(lambda r: r[k]["gain"]) for k in "AB"}
        s.update(
            views=len(subset) // 2,
            ratio=ratio(subset),
            changes=stat(lambda r: int(r["a"] != r["b"]))["mean"],
            repeats_a=mean(
                x["a"] != y["a"] for x, y in zip(subset[::2], subset[1::2], strict=True)
            ),
            repeats_b=mean(
                x["b"] != y["b"] for x, y in zip(subset[::2], subset[1::2], strict=True)
            ),
            a_draws=stat(lambda r: r["draws_a"])["mean"],
            b_draws=stat(lambda r: r["draws_b"])["mean"],
        )
        summary[str(part)] = s
    return summary


def report(folder):
    source = json.loads((folder / "source.jsonl").read_text())
    text = """# V2 versus Rust A on previously reviewed decisions

These are **development diagnostics**. V2 uses bidder-relative evidence on outer proposals, four worlds per event and invitation width two. Rust A uses the reference discount during bidding and physical constraints during play. V2 receives 96 sweeps. A receives a work budget from the separate cost pilot. Both arms use the same binary and selection streams. Work ratios are total v2 visits divided by A visits. Rows 5 and 10 retain positions within that percentage after pooling both repeats.

The two independent full-menu reviewer models are A and the earlier absolute-seat B. Each uses 512 sweeps on each of two new streams per view. A positive point change favors v2. Intervals use 10,000 paired whole-deal resamples. Lower bounds use the fifth percentile. A single deal or a row with all agreements provides no reliable downside bound. These observations were previously inspected, so the results cannot establish non-regression for a new policy. A point difference on one decision is separate from the settlement difference over a full game.

"""
    out = {}
    for cohort in ("natural", "deeper"):
        rows = [
            r
            for p in sorted(folder.glob("*/pairs.jsonl"))
            for r in read(p)
            if r["cohort"] == cohort
        ]
        if not rows:
            continue
        data = summarize(rows)
        out[cohort] = data
        text += f"## {cohort.title()}\n\n| Stage | Views / deals | Work ratio | Sweeps A / v2 | Flips | A points | Prior B points |\n|---|---:|---:|---:|---:|---:|---:|\n"
        for label, s in data.items():
            text += f"| {label} | {s['views']} / {s['A']['n']} | {s['ratio']:.3f} | {s['a_draws']:.1f} / {s['b_draws']:.1f} | {s['changes']:.1%} | {display(s['A'])} | {display(s['B'])} |\n"
        for arm in "AB":
            s = data["all"][arm]
            if s["lower95"] is None:
                continue
            text += f"\n{arm} reviewer, one-sided 95% lower bound {s['lower95']:+.3f}. Loss frequency {s['negative']:.1%}. Negative contribution {s['negative_points']:+.3f} points per decision. Worst individual change {s['worst']:+.3f}. Removing one deal at a time gives means from {s['leave_one'][0]:+.3f} to {s['leave_one'][1]:+.3f}.\n"
        text += "\n"
    check(out, "No complete pairs")
    text += f"Source {source['revision']}, SHA-256 {source['sha']}. [Full estimates](assessed.json)\n"
    for name, value in (
        ("assessment.md", text),
        ("assessed.json", json.dumps(out, indent=2, allow_nan=False)),
    ):
        temp = folder / (name + ".tmp")
        temp.write_text(value)
        temp.replace(folder / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    report(parser.parse_args().folder)
