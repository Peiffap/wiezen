"""Audit support, decision changes and costs in sealed synthetic batches."""

import argparse
import json
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import read

from .dashboard import check_exposure
from .panel import GENERATORS
from .scoring import evaluate


def distribution(games, rows):
    leads = [
        s
        for g in games
        for s in g["steps"]
        if s["phase"] == "play" and s["played"] == 0
    ]
    out = dict(
        played=len(leads),
        forced=sum(s["groups"] == 1 for s in leads),
        observer_leads=sum("first" in r["stages"] and r["played"] == 0 for r in rows),
    )

    def support(rows, role):
        matches = [r for r in rows if r["scores"].get("observer") == role]
        return dict(views=len(matches), clusters=len({r["cluster"] for r in matches}))

    for stage in ("later", "alone", "first", "void"):
        subset = [r for r in rows if stage in r["stages"]]
        total = sum(r["outcome"]["vb"] for r in subset)
        out[stage] = dict(
            n=len(subset),
            pricing=sum(r["outcome"]["pricing"] for r in subset) / total
            if total
            else None,
            changed_repeats=sum(int(2 * r["outcome"]["flips"]) for r in subset),
            changed_clusters=sorted(
                {r["cluster"] for r in subset if r["outcome"]["flips"]}
            ),
            roles={role: support(subset, role) for role in ("asker", "volunteer")},
            sensitive=sum(r["sensitivity"]["sensitive"] for r in subset),
            zero_support={
                m: sum(r["scores"][m].get("zeros", 0) for r in subset) for m in "AB"
            },
        )
    return out


def audit(study):
    folders = [study / f"assessment-0{i}" for i in range(4)]
    results = json.loads((study / "summary.json").read_text())
    check(results["inputs"] == [p.name for p in folders], "Changed batch names")
    matches = 0
    for p in folders:
        seal = json.loads((p / "complete.json").read_text())
        matches += seal["invariance"]
    games = [g for p in folders for g in read(p / "games.jsonl")]
    check_exposure(games)
    rows = [r for p in folders for r in evaluate(p)]
    out = dict(invariance=matches)
    for gen in GENERATORS:
        out[gen] = distribution(
            [g for g in games if g["generator"] == gen],
            [r for r in rows if r["generator"] == gen],
        )
        for stage, summary in results["stages"].items():
            check(
                out[gen][stage]["n"] == (summary[gen] or {}).get("views", 0),
                "Coverage mismatch",
            )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    print(json.dumps(audit(p.parse_args().study), indent=2, allow_nan=False))
