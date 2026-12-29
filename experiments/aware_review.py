"""Price every scripted pilot choice on independent all-action A and V2 streams."""

import argparse
import os
import subprocess
from pathlib import Path
from statistics import mean

from experiments.aware_report import ARMS, aggregate, parse, sources
from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, revision, stamp
from rl.measurement import digest

CAP = 1_500_000_000


def inputs(pilot):
    """Reuse the views in their original order with fresh search and diagnostic seeds."""
    streams = {
        s for i in range(3) for p, *_ in sources(pilot / f"cases{i}.in") for s in p[1:]
    }
    for i, ((deal, *_), prefix, *_) in enumerate(sources(pilot / "cases2.in")):
        search, probe = (0xDA1E << 48) + i, (0xDA1F << 48) + i
        check(
            not streams.intersection((str(search), str(probe))), "Reused pilot stream"
        )
        yield f"{deal} {prefix} {search} {probe} 128 4"


def price(probe, folder, arm, *, parent=None, ancestors=(), cap=CAP):
    """The Rust test receives only saved synthetic prefixes and independent streams."""
    source = folder / "review.in"
    output = folder / (arm + ".out")
    env = {k: v for k, v in os.environ.items() if not k.startswith("WIEZEN_")}
    env.update(
        RAYON_NUM_THREADS="1",
        RUST_TEST_THREADS="1",
        WIEZEN_AWARE_ARM=arm,
        WIEZEN_AWARE_CAP=str(cap),
        WIEZEN_AWARE_INPUT=str(source),
        WIEZEN_AWARE_OUTPUT=str(output),
    )
    check(
        (arm in ("G1", "G2")) == (parent is not None) == bool(ancestors),
        "Missing or unexpected lineage",
    )
    if parent is not None:
        env["WIEZEN_AWARE_PARENT"] = str(parent)
    with (folder / (arm + ".log")).open("x") as f:
        subprocess.run(
            [probe, "frozen_auction", "--ignored", "--test-threads=1"],
            env=env,
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
        )
    check("1 passed;" in (folder / (arm + ".log")).read_text(), "Missing Rust test")
    rows = parse(output, arm, sources(source), ancestors)
    check(
        sum(r["work"]["visits"] + r["work"]["standalone"] for r in rows)
        + rows[-1]["work"]["remaining"]
        == cap,
        "Mismatched cap",
    )
    return rows


def compare(choices, reviews):
    """Pair both selection repeats with both review repeats within each actor view."""
    result = {}
    for arm, rows in choices.items():
        values = []
        details = []
        for r, v, control in zip(rows, choices["V2"], choices["G0"], strict=True):
            matches = [
                m
                for m in reviews
                if (r["deal"], r["prefix"]) == (m["deal"], m["prefix"])
            ]
            check(
                len(matches) == 2
                and all(
                    (m["actor"], m["view"], m["prices"].keys())
                    == (r["actor"], r["view"], r["prices"].keys())
                    for m in matches
                ),
                "Mismatched review",
            )
            gains = [
                [
                    m["prices"][r["choice"]] - m["prices"][other["choice"]]
                    for m in matches
                ]
                for other in (v, control)
            ]
            losses = [
                m["prices"][m["choice"]] - m["prices"][r["choice"]] for m in matches
            ]
            values.append(
                (
                    r,
                    [
                        mean(losses),
                        *(mean(g) for g in gains),
                        *(int(min(g) < 0 < max(g)) for g in gains),
                    ],
                )
            )
            details.append(
                dict(
                    deal=r["deal"],
                    view=r["view"],
                    choice=r["choice"],
                    vs_V2=gains[0],
                    vs_G0=gains[1],
                    loss=losses,
                )
            )
        result[arm] = dict(summary=aggregate(values), pairs=details)
    return result


def launch(probe, pilot, folder, sha):
    check(digest(probe) == sha, "Wrong reviewer binary")
    req = sources(pilot / "cases2.in")
    parent = [[r[0] for r in sources(pilot / f"cases{i}.in")] for i in range(2)]
    choices = {
        arm: parse(
            pilot / (arm + ".out"),
            arm,
            req,
            parent[0] if arm == "G1" else parent[0] + parent[1] if arm == "G2" else [],
        )
        for arm in ARMS
    }
    folder.mkdir()
    lines(folder / "review.in", inputs(pilot))
    put(
        folder / "manifest.json",
        dict(
            sha=sha,
            harness=revision(),
            start=stamp(),
            cap=CAP,
            source=digest(folder / "review.in"),
            pilot={
                p.name: digest(p)
                for p in pilot.iterdir()
                if p.suffix in (".in", ".out")
            },
        ),
    )
    for arm in ("A", "V2"):
        check(
            digest(probe) == sha and not (folder / "pause").exists(),
            "Changed binary or pause requested",
        )
        rows = price(probe, folder, arm)
        put(
            folder / (arm + ".json"),
            dict(
                end=stamp(),
                digest=digest(folder / (arm + ".out")),
                charged=CAP - rows[-1]["work"]["remaining"],
                results=compare(choices, rows),
            ),
        )
    put(
        folder / "complete.json",
        {arm: digest(folder / (arm + ".json")) for arm in ("A", "V2")},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("probe", "pilot", "folder"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sha", required=True)
    args = parser.parse_args()
    launch(args.probe.resolve(), args.pilot.resolve(), args.folder.resolve(), args.sha)
