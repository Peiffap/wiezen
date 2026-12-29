"""Generate natural mixed tables in Rust. Freeze complete fits before reuse."""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from experiments.aware_report import sources
from experiments.aware_review import CAP, price
from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, revision, stamp
from rl.measurement import digest

from .panel import (
    DRAWS,
    EFFORT,
    FITS,
    LAYOUTS,
    PURE,
    panel,
    requests,
    teacher,
    trajectory,
)

STAGES = ("fit0", "fit1", "tables", "choices", "review")


def legal_menu(row):
    """The native fit and proxy use legal order. Review prices are EV-ranked."""
    ids = tuple(row["proxies"][4]["p"])
    check(set(ids) == row["prices"].keys(), "Missing review action")
    return ids


def verify(root, name, sha):
    meta = json.loads((root / name / "complete.json").read_text())
    check(
        meta["sha"] == sha
        and all(digest(root / name / rel) == h for rel, h in meta["files"].items()),
        "Changed completed stage",
    )
    return meta


def mixed(probe, folder, stage, layout, rep, parents):
    rows = list(teacher(stage, layout, rep))
    inputs = folder / f"{layout}-{rep}.in"
    out = inputs.with_suffix(".out")
    lines(
        inputs,
        (
            f"{deal} {stream} {DRAWS} {EFFORT} " + " ".join(arms)
            for deal, stream, *arms in rows
        ),
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WIEZEN_")}
    env.update(
        RAYON_NUM_THREADS="1",
        RUST_TEST_THREADS="1",
        WIEZEN_MIXED_INPUT=str(inputs),
        WIEZEN_MIXED_OUTPUT=str(out),
        WIEZEN_AWARE_CAP=str(CAP),
    )
    for arm, p in parents.items():
        env["WIEZEN_MIXED_" + arm] = str(p)
    with inputs.with_suffix(".log").open("x") as log:
        subprocess.run(
            [probe, "frozen_mixed", "--ignored", "--test-threads=1"],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    check(
        "1 passed;" in inputs.with_suffix(".log").read_text(),
        "Mixed teacher test absent",
    )
    return [
        dict(g, layout=layout, rep=rep) for g in trajectory(out.read_text(), rows, CAP)
    ]


def launch(root, name):
    info = json.loads((root / "source.json").read_text())
    sha = info["sha"]
    probe = root / "probe"

    def ready():
        check(
            digest(probe) == sha and not (root / "pause").exists(),
            "Probe changed or paused",
        )

    ready()
    i = STAGES.index(name)
    for older in STAGES[:i]:
        verify(root, older, sha)
    parents = {f"G{j + 1}": root / f"fit{j}" / f"G{j}.out" for j in range(min(i, 2))}
    folder = root / name
    folder.mkdir()
    put(
        folder / "start.json",
        dict(
            sha=sha,
            harness=revision(),
            started=stamp(),
            cap=CAP,
            parents={k: digest(p) for k, p in parents.items()},
        ),
    )
    total = 0
    if i <= 2:
        games = []
        for layout in LAYOUTS if i == 2 else (FITS[i],):
            for rep in range(2 if i == 2 else 1):
                ready()
                print(stamp(), name, layout, rep, flush=True)
                games.extend(mixed(probe, folder, i, layout, rep, parents))
        lines(folder / "games.jsonl", games)
        total = sum(g["visits"] for g in games)
    else:
        games = [
            json.loads(line)
            for line in (root / "tables/games.jsonl").read_text().splitlines()
        ]
    if name != "tables":
        views = panel([g for g in games if g["layout"] in PURE], matched=i > 1)
        lines(folder / "review.in", requests(views, min(i, 2), review=name == "review"))
        arms = (FITS[i],) if i < 2 else PURE if name == "choices" else ("A", "V2")
        for arm in arms:
            ready()
            parent = parents.get(arm)
            ancestors = (
                [
                    src
                    for j in range(int(arm[1]))
                    for src, *_ in sources(root / f"fit{j}" / "review.in")
                ]
                if parent
                else []
            )
            print(stamp(), name, arm, len(views), flush=True)
            data = price(
                probe,
                folder,
                arm,
                parent=parent,
                ancestors=ancestors,
                cap=CAP if name != "review" else CAP * 4,
            )
            for r in data:
                key = int(r["deal"]), r["prefix"]
                check(
                    (r["view"], r["actor"], list(legal_menu(r))) == views[key],
                    "Changed public or private view",
                )
                total += r["work"]["visits"] + r["work"]["standalone"]
    put(
        folder / "complete.json",
        dict(
            sha=sha,
            end=stamp(),
            visits=total,
            files={p.name: digest(p) for p in folder.iterdir()},
        ),
    )
    print(stamp(), name, total, flush=True)


def initialize(root, probe, sha, ref):
    check(probe and ref and sha == digest(probe), "Missing or changed native build")
    root.mkdir()
    shutil.copy2(probe, root / "probe")
    put(
        root / "source.json",
        dict(sha=sha, revision=ref, harness=revision(), created=stamp()),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=("init", *STAGES))
    p.add_argument("--probe", type=Path)
    p.add_argument("--sha")
    p.add_argument("--revision")
    args = p.parse_args()
    if args.stage == "init":
        initialize(args.root.resolve(), args.probe, args.sha, args.revision)
    else:
        launch(args.root.resolve(), args.stage)
