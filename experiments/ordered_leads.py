"""Audit voluntary first cards separately from later voluntary play in a frozen report."""

import argparse
import json
from collections import Counter
from pathlib import Path

from experiments.ordered_measure import check, estimate
from experiments.ordered_report import owner_summary, review_summary
from rl.measurement import digest


def openings(folder, probe):
    """Read the recorded Rust teacher's first play, including forced actions."""
    manifest = json.loads((folder / "teacher.manifest").read_text())
    output = json.loads((folder / "teacher.done").read_text())
    check(
        manifest["binary"] == probe
        and digest(folder / "teacher.in") == manifest["source"]
        and digest(folder / "teacher.out") == output["output"],
        "Changed teacher",
    )
    seeds = [
        line.split()[0] for line in (folder / "teacher.in").read_text().splitlines()
    ]
    result = dict.fromkeys(seeds)
    finished = set()
    for line in (folder / "teacher.out").read_text().splitlines():
        kind, idx, *step = line.split()
        check(
            kind in ("step", "end") and 0 <= int(idx) < len(seeds),
            "Invalid teacher record",
        )
        seed = seeds[int(idx)]
        check(seed not in finished, "Unexpected step after deal end")
        if kind == "end":
            check(step == ["Done"], "Incomplete teacher deal")
            finished.add(seed)
        elif kind == "step" and step[1] == "Play" and step[9] == "0":
            check(
                result[seed] is None and 1 <= int(step[-1]) <= int(step[4]),
                "Invalid opening menu",
            )
            result[seed] = dict(
                groups=int(step[-1]),
                actor=int(step[3]),
                turn=int(step[0]),
                contract=step[10].replace("_", " "),
            )
    check(len(finished) == len(seeds), "Missing or duplicate teacher deal")
    return result


def summarize(views):
    both = [r["reviews"] for r in views if {"A", "B"} <= r.get("reviews", {}).keys()]
    for pair in both:
        check(
            pair["A"]["choices"] == pair["B"]["choices"],
            "Reviewers priced different choices",
        )
    return dict(
        deals=len(views),
        metrics=owner_summary(views),
        trumps=owner_summary(views, partner=True),
        support=estimate((r["seed"], r["B"]["support"]) for r in views),
        reviews={a: review_summary([p[a] for p in both]) for a in ("A", "B")},
    )


def breakdown(views, first):
    early = [r for r in views if "early" in r["stages"]]
    leads = [r for r in early if r["played"] == 0]
    eligible = {s for s, v in first.items() if v and v["groups"] >= 2}
    check(
        len({r["seed"] for r in early}) == len(early)
        and {r["seed"] for r in leads} == eligible,
        "Unmatched voluntary leads",
    )
    for r in early:
        v = first.get(r["seed"])
        check(
            v
            and r["phase"] == "play"
            and r["contract"] == v["contract"]
            and (
                0 < r["played"] < 16
                or (
                    r["played"] == 0
                    and r["actor"] == v["actor"]
                    and r["id"] == f"{int(r['seed']):016x}-{v['turn']}"
                )
            ),
            "Wrong teacher opening",
        )

    def overcalled(r):
        # A recorded Vraag that did not become the played contract.
        return any(a == 53 for _, a in r["bids"]) and r["contract"] not in (
            "Vraag alleen",
            "Vraag + meegaan",
        )

    return dict(
        games=len(first),
        redeals=sum(v is None for v in first.values()),
        missing_early=sum(v is not None for v in first.values()) - len(early),
        forced=dict(
            Counter(v["contract"] for v in first.values() if v and v["groups"] == 1)
        ),
        contracts=dict(Counter(r["contract"] for r in leads)),
        groups={
            "Opening lead": summarize(leads),
            "Asker": summarize([r for r in leads if r["observer"] == "asker"]),
            "Volunteer": summarize([r for r in leads if r["observer"] == "volunteer"]),
            "Overcalled Vraag": summarize([r for r in leads if overcalled(r)]),
            "Other auctions": summarize([r for r in leads if not overcalled(r)]),
            "First voluntary after forced lead": summarize(
                [r for r in early if r["played"]]
            ),
        },
    )


def audit(root, data):
    panels = {}
    for cohort in ("natural", "deeper"):
        if cohort not in data["panels"]:
            continue
        first = {}
        for b in data["batches"]:
            folder = root / b["path"]
            if not (folder / "teacher.in").exists():
                continue
            panel = folder / "panel.jsonl"
            check(digest(panel) == b["inputs"], "Changed panel")
            with panel.open() as f:
                if json.loads(next(f))["cohort"] != cohort:
                    continue
            batch = openings(folder, data["probe"])
            check(not first.keys() & batch.keys(), "Repeated deal")
            first.update(batch)
        result = breakdown([r for r in data["cases"] if r["cohort"] == cohort], first)
        p = data["panels"][cohort]
        check(
            (result["games"], result["redeals"]) == (p["games"], p["redeal"]),
            "Missing deals",
        )
        panels[cohort] = result
    return panels


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    root = parser.parse_args().study
    print(
        json.dumps(
            audit(root, json.loads((root / "metrics.json").read_text())),
            allow_nan=False,
            indent=2,
        )
    )
