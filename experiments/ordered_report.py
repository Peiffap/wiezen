"""Aggregate completed synthetic evidence panels, keeping cohorts and deals separate."""

import json
from pathlib import Path
from statistics import mean

import numpy as np

from experiments.ordered_measure import ARMS, check, estimate
from experiments.position_report import action_name

METRICS = (
    "log",
    "brier",
    "fine",
    "coarse",
    "accuracy",
    "zeros",
    "ace_log",
    "partner_mae",
    "partner_bias",
)
NAMES = {
    "partner-asker": "First asker turn",
    "partner-volunteer": "First volunteer turn",
    "later": "Later bidding",
    "alone": "Unjoined Vraag",
    "early": "First voluntary play",
    "middle": "16–31 cards played",
    "late": "32+ cards played",
    "void": "After a revealed void",
    "joined": "Joined Vraag",
    "passes": "Previous passes",
    "prior-pass": "Previously passed",
    "displaced": "Displaced Misérie",
    "suit-upgrade": "Suit upgrade",
    "swapped": "Completed swap",
    "refused": "Refused request",
    "lead": "Opening lead",
    "opening": "Empty history",
}


def compact(row):
    """Retain paired summaries and the observed public bids only."""
    if "void" in row["stages"]:
        check(row["void"], "Void tag missing from native replay")
    banks = row["banks"]
    check(len(banks) == 2 and banks[0]["cards"] == banks[1]["cards"], "Unpaired banks")
    compacted = {k: v for k, v in row.items() if k != "banks"}
    # JavaScript cannot represent adjacent high 64-bit seeds numerically.
    compacted["seed"] = str(row["seed"])
    check(
        banks[0].get("observer") == banks[1].get("observer"),
        "Inconsistent observer role",
    )
    compacted["observer"] = banks[0].get("observer")
    compacted["cards"] = banks[0]["cards"]
    compacted["history"] = " · ".join(
        f"{p + 1} {action_name(a, 'bid')}" for p, a in row["bids"]
    )
    for arm in ARMS:
        values = {
            key: mean(b[arm][key] for b in banks)
            for key in METRICS
            if key in banks[0][arm]
        }
        values["support"] = mean(b[arm]["ess"] / b["n"] for b in banks)
        compacted[arm] = values
    return compacted


def owner_summary(rows, *, partner=False):
    results = {}
    for metric in METRICS:
        if metric.startswith("partner_") != partner:
            continue
        values = []
        for r in rows:
            if metric in r["A"]:
                a, u, b = [r[k][metric] for k in ARMS]
                values.append((r["seed"], [a, u, b, b - a]))
        if values:
            results[metric] = estimate(values)
    return results


def support(rows, arm):
    banks = [bank for r in rows for bank in r["banks"]]
    fractions = np.array([b[arm]["ess"] / b["n"] for b in banks])
    return dict(
        banks=len(banks),
        n=banks[0]["n"],
        minimum=float(fractions.min()),
        median=float(np.median(fractions)),
        p05=float(np.quantile(fractions, 0.05)),
        low=float(np.mean(fractions < 0.5 - 1e-10)),
        very_low=float(np.mean(fractions < 0.1 - 1e-10)),
        peak=max(b[arm]["peak"] for b in banks),
        unique=mean(b["unique"] for b in banks),
        zeros=sum(b[arm].get("zeros", 0) for b in banks),
        predictions=sum(b["cards"] for b in banks),
    )


def summarize(stage, raw, cases):
    check(len({r["phase"] == "play" for r in raw}) == 1, "Mixed decision families")
    summaries = [cases[r["id"]] for r in raw]
    metrics = owner_summary(summaries)
    reliability = {}
    for a in ARMS:
        bins = [b[a]["bins"] for r in raw for b in r["banks"] if "bins" in b[a]]
        reliability[a] = np.sum(bins, axis=0).tolist() if bins else []
    return dict(
        name=NAMES.get(stage, stage.capitalize()),
        stage=stage,
        phase="play" if raw[0]["phase"] == "play" else "bid",
        roots=len(raw),
        deals=len({r["seed"] for r in raw}),
        metrics=metrics,
        support={a: support(raw, a) for a in ARMS},
        reliability=reliability,
        partners={
            role: owner_summary(
                [r for r in summaries if r["observer"] == role], partner=True
            )
            for role in ("asker", "volunteer")
        },
    )


def partner_views(deals, roots, cases):
    eligible = [d for d in deals if d.get("partnership")]
    joined = sum(d["joined"] for d in eligible)
    views = []
    for role in ("asker", "volunteer"):
        first = [cases[r["id"]] for r in roots if "partner-" + role in r["stages"]]
        check(
            len({c["seed"] for c in first}) == len(first) <= joined,
            "Duplicate or unexpected partner turn",
        )
        check(all(c["observer"] in (role, None) for c in first), "Mismatched observer")
        for lead in ("opening", "later lead", "following"):

            def position(c):
                if c["played"] == 0:
                    return "opening"
                return "following" if c["played"] % 4 else "later lead"

            group = [c for c in first if position(c) == lead]
            views.append(
                dict(
                    role=role,
                    lead=lead,
                    views=len(group),
                    metrics=owner_summary(group, partner=True),
                )
            )
    return dict(eligible=len(eligible), joined=joined, views=views)


def review_summary(rows):
    if not rows:
        return None
    rates = (
        "change",
        "gain",
        "loss_a",
        "loss_b",
        "opposed",
        "risk",
        "teacher_match",
        "favorite_flip",
        "repeat_a",
        "repeat_b",
    )
    values = estimate((r["seed"], [r[k] for k in rates]) for r in rows)
    stats = {
        key: {
            col: values[col][i] if values[col] is not None else None
            for col in ("mean", "low", "high")
        }
        for i, key in enumerate(rates)
    }
    visits = [sum(r["visits"][i] for r in rows) for i in range(2)]
    return dict(
        roots=len(rows),
        deals=values["n"],
        metrics=stats,
        visits=visits,
        full=[sum(r["full"][i] for r in rows) for i in range(2)],
        evidence_visits=sum(r["evidence_visits"] for r in rows),
    )


def report(raw, games, prices=()):
    cases = {r["id"]: compact(r) for r in raw}
    check(len(cases) == len(raw), "Duplicate observation")
    check(len({r["seed"] for r in games}) == len(games), "Duplicate trajectory")
    for r in prices:
        view = cases[r["id"]]
        arm = r["arm"]
        reports = view.setdefault("reviews", {})
        check(
            arm in ("A", "B")
            and arm not in reports
            and str(r["seed"]) == view["seed"]
            and r["stage"] == view["stages"][0],
            "Unmatched or duplicate review",
        )
        reports[arm] = dict(
            r,
            seed=str(r["seed"]),
            names=[
                [action_name(i, view["phase"]) for i in pair] for pair in r["choices"]
            ],
        )
    panels = {}
    for cohort in ("natural", "deeper", "stress", "preflight"):
        roots = [r for r in raw if r["cohort"] == cohort]
        deals = [d for d in games if d["cohort"] == cohort]
        if not (roots or deals):
            continue
        if cohort in ("natural", "deeper"):
            check(
                {r["seed"] for r in roots} <= {d["seed"] for d in deals},
                "Missing source deal",
            )
        stages = list(dict.fromkeys(s for r in roots for s in r["stages"]))
        if cohort in ("natural", "deeper"):
            stages = [
                s
                for s in (
                    "later",
                    "alone",
                    "early",
                    "middle",
                    "late",
                    "void",
                    "partner-asker",
                    "partner-volunteer",
                )
                if s in stages
            ]
        rows = [
            summarize(s, [r for r in roots if s in r["stages"]], cases) for s in stages
        ]
        for row in rows:
            subset = [cases[r["id"]] for r in roots if row["stage"] == r["stages"][0]]
            row["reviews"] = {
                arm: review_summary(
                    [v["reviews"][arm] for v in subset if arm in v.get("reviews", {})]
                )
                for arm in ("A", "B")
            }
        panels[cohort] = dict(
            stages=rows,
            partnership=partner_views(deals, roots, cases),
            roots=len(roots),
            eligible=len({r["seed"] for r in roots}),
            games=len(deals),
            **{
                k: sum(d.get(k, 0) for d in deals)
                for k in ("turns", "forced", "contracted", "exchange", "redeal")
            },
        )
    return dict(panels=panels, cases=list(cases.values()))


def render(data):
    template = Path(__file__).with_suffix(".html").read_text()
    return template.replace(
        "__DATA__",
        json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c"),
    )


def verify(root):
    """Rebuild the published aggregates from the exact declared batches."""
    from rl.measurement import digest

    snapshot = json.loads((root / "metrics.json").read_text())
    scores = []
    games = []
    reviews = []

    def rows(path):
        return list(map(json.loads, path.read_text().splitlines()))

    def source(path, kind="bank"):
        manifest = json.loads((path / (kind + ".manifest")).read_text())
        check(
            manifest["binary"] == snapshot["probe"]
            and digest(path / (kind + ".in")) == manifest["source"],
            "Changed build or native inputs",
        )

    for b in snapshot["batches"]:
        folder = root / b["path"]
        panel = folder / "panel.jsonl"
        path = folder / "scores.jsonl"
        check(
            digest(panel) == b["inputs"] and digest(path) == b["sha"],
            "Changed study batch",
        )
        source(folder)
        source(folder / "sealed", "labels")
        table = rows(path)
        keys = ("seed", "id", "cohort", "actor", "phase", "stages")
        for view, row in zip(rows(panel), table, strict=True):
            check(all(view[k] == row[k] for k in keys), "Unmatched observation")
        scores.extend(table)
        if (folder / "deals.jsonl").exists():
            source(folder, "teacher")
            games.extend(rows(folder / "deals.jsonl"))
    for entry in snapshot.get("review_files", []):
        path = root / entry["path"]
        check(digest(path) == entry["sha"], "Changed independent prices")
        source(path.parent / "select")
        source(
            path.parent
            / ("review" if path.name == "prices-A.jsonl" else "ordered_review")
        )
        reviews.extend(rows(path))
    check(scores, "No completed batches")
    for key, actual in report(scores, games, reviews).items():
        check(snapshot[key] == actual, "Published metrics differ from source")
    return len(scores), len(reviews)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=verify.__doc__)
    parser.add_argument("study", type=Path)
    counts = verify(parser.parse_args().study)
    print(f"Verified {counts[0]} observations and {counts[1]} reviewer records")
