"""Generate or review a synthetic panel with a single frozen Rust test executable."""

import argparse
import json
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_report import render, report
from rl.measurement import digest

from . import files, panels, reviews


def snapshot(root):
    scores = []
    games = []
    batches = []
    prices = []
    sources = []
    probe = json.loads((root / "probe.json").read_text())
    for marker in sorted(root.glob("*/accepted")):
        folder = marker.parent
        for path in folder.glob("**/*.manifest"):
            check(
                json.loads(path.read_text())["binary"] == probe, "Mixed native builds"
            )
        if folder.name.startswith("price-"):
            for arm in "AB":
                path = folder / f"prices-{arm}.jsonl"
                prices.extend(files.read(path))
                sources.append(dict(path=str(path.relative_to(root)), sha=digest(path)))
            continue
        path = folder / "scores.jsonl"
        scores.extend(files.read(path))
        batches.append(
            dict(
                path=folder.name,
                sha=digest(path),
                inputs=digest(folder / "panel.jsonl"),
            )
        )
        if (folder / "deals.jsonl").exists():
            games.extend(files.read(folder / "deals.jsonl"))
    data = report(scores, games, prices)
    data.update(
        probe=probe,
        batches=batches,
        review_files=sources,
        state="Complete",
        time=files.stamp(),
        message="Completed batches only.",
        provenance=f"Rust {probe['revision']} · {probe['sha'][:12]} · synthetic development only",
    )
    for filename, s in (
        ("metrics.json", json.dumps(data, allow_nan=False)),
        ("index.html", render(data)),
    ):
        tmp = root / (filename + ".new")
        tmp.write_text(s)
        tmp.replace(root / filename)


def run_panel(study, native, args):
    cohort = args.cohort
    check(args.count > 0, "Expected a positive sample")
    fixed = cohort in ("preflight", "stress")
    if fixed:
        check(args.start == 0 and args.count == 1, "Scripted panels have a fixed size")
    folder = study / (cohort if fixed else f"{cohort}-{args.start:03d}")
    if not fixed:
        target = {
            panels.specification(cohort, i)[0]
            for i in range(args.start, args.start + args.count)
        }
        check(
            not any(
                d["seed"] in target
                for path in study.glob("*/deals.jsonl")
                for d in files.read(path)
            ),
            "Overlapping deals",
        )
    folder.mkdir()
    cases = panels.prepare(study, native, folder, cohort, args.start, args.count)
    panels.measure(study, folder, cases, 32 if cohort == "preflight" else 128)
    if cohort == "preflight":
        sub = folder / "select"
        rows = reviews.execute(
            study, sub, cases, "select", 8, ["A", "B", "U", "constant"]
        )
        reviews.preflight(rows, reviews.baseline(native, sub, cases))
    return folder


def run_reviews(study, cohort, blocks):
    check(blocks > 0, "Expected at least one selection block")
    cases = reviews.select(study, cohort, blocks)
    folder = study / f"price-{cohort}-{len(list(study.glob('price-*'))):03d}"
    folder.mkdir()
    files.lines(folder / "panel.jsonl", cases)
    rows = reviews.execute(study, folder / "select", cases, "select", 96, ["A", "B"])
    files.lines(folder / "selection.jsonl", rows)
    for arm, sub in (("A", "review"), ("B", "ordered_review")):
        rv = reviews.execute(study, folder / sub, cases, "review", 512, [arm])
        files.lines(
            folder / f"prices-{arm}.jsonl", reviews.check_reviews(cases, rows, rv, arm)
        )
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("probe", type=Path)
    init.add_argument("revision")
    panel = sub.add_parser("panel")
    panel.add_argument("cohort", choices=("natural", "deeper", "preflight", "stress"))
    panel.add_argument("--start", type=int, default=0)
    panel.add_argument("--count", type=int, default=1)
    review = sub.add_parser("review")
    review.add_argument("cohort", choices=("natural", "deeper"))
    review.add_argument("--blocks", type=int, default=1)
    gate = sub.add_parser("controls")
    gate.add_argument("reference", type=Path)
    compare = sub.add_parser("depth")
    compare.add_argument("reviews", type=Path)
    args = parser.parse_args()
    from wiezen_core import _wiezen_core as native

    root = args.study.resolve()
    if args.command == "init":
        files.init(root, args.probe, args.revision, native)
        return
    probe = json.loads((root / "probe.json").read_text())
    check(
        probe["bridge"] == digest(native.__file__)
        and probe["harness"] == files.revision(),
        "Changed native bridge or harness",
    )
    if args.command in ("controls", "depth"):
        from . import depth, depth_report

        if args.command == "controls":
            depth.controls(root, args.reference, native)
        else:
            depth.compare(root, args.reviews)
            depth_report.report(root)
        return
    if args.command == "panel":
        folder = run_panel(root, native, args)
    else:
        folder = run_reviews(root, args.cohort, args.blocks)
    (folder / "accepted").touch(exist_ok=False)
    snapshot(root)
    print(root / "index.html")


if __name__ == "__main__":
    main()
