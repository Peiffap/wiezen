"""Check pilot integrity, exposing only workload and opportunity counts."""

import argparse
import json
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import read

from .report import check_panels
from .scoring import evaluate


def verify(study):
    root = study / "pilot"
    games = read(root / "games.jsonl")
    check(
        len(games) == 48
        and {g["cluster"] for g in games} == set(range(4))
        and {g["world"] for g in games} == set(range(4)),
        "Expected 4x4 work pilot",
    )
    costs = json.loads((root / "complete.json").read_text())
    rows = list(evaluate(root))
    n = check_panels(games, rows)
    stages = list(root.glob("*/*.done"))
    check(len(stages) == 8 and costs["views"] == len(rows), "Missing pilot work")
    seconds = sum(json.loads(s.read_text())["seconds"] for s in stages)
    return dict(
        observers=4,
        games=len(games),
        views=len(rows),
        unique=n,
        stages=costs["stages"],
        zero_control=sum(r["outcome"]["ratio"] is None for r in rows),
        work={
            k: costs[k]
            for k in ("teacher", "pilot", "decisions", "continuations", "sensitivity")
        },
        pilot_seconds=seconds,
        projected_hours=seconds * 8 / 3600.0,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    print(json.dumps(verify(p.parse_args().study), allow_nan=False))
