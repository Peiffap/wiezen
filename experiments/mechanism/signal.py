"""Measure observed signal and conditional action values on held-apart redraws."""

from collections import defaultdict
from statistics import mean

from experiments.ordered_measure import check
from experiments.ordered_study.downside import downside


def relative_error(target, neighbors, stream):
    """Predict action contrasts on a different world and continuation seed."""
    ref = str(target["legal"][-1])

    def delta(r, a, k):
        return r["values"][k][str(a)] - r["values"][k][ref]

    return mean(
        (delta(target, a, stream) - mean(delta(r, a, 1 - stream) for r in neighbors))
        ** 2
        for a in target["legal"][:-1]
    )


def conditional(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["context"]].append(r)
    reductions = []
    for group in groups.values():
        for r in group:
            others = [v for v in group if v["world"] != r["world"]]
            same = [v for v in others if v["prefix"] == r["prefix"]]
            if not (0 < len(same) < len(others)):
                continue
            gain = mean(
                relative_error(r, others, k) - relative_error(r, same, k)
                for k in (0, 1)
            )
            reductions.append((r["cluster"], gain))
    return dict(n=len(reductions), squared_error_reduction=downside(reductions))


def hand_signal(rows):
    """Cross-fit hand descriptors independently of the likelihood model."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["cluster"]].append(r)
    result = []
    for cluster, group in groups.items():
        check(
            len({r["world"] for r in group}) == len(group),
            "Repeated world in generator",
        )
        for r in group:
            others = [v for v in group if v["world"] != r["world"]]
            same = [v for v in others if v["prefix"] == r["prefix"]]
            if not (0 < len(same) < len(others)):
                continue

            def mse(donors, metric):
                return mean(
                    (vals[metric] - mean(t["facts"][seat][metric] for t in donors)) ** 2
                    for seat, vals in r["facts"].items()
                    if int(seat) != r["actor"]
                )

            result.append((cluster, {m: mse(others, m) - mse(same, m) for m in "TH"}))
    return dict(
        n=len(result), **{m: downside((c, v[m]) for c, v in result) for m in "TH"}
    )


def paired(first, second):
    """Compare generator arms only on their intersection of eligible redraws."""

    def subset(rows):
        by = {(r["cluster"], r["world"]): r for r in rows}
        check(len(by) == len(rows), "Repeated measurement")
        return by

    a, b = subset(first), subset(second)
    keys = sorted(a.keys() & b.keys())

    def change(row, key):
        return row["scores"]["B"][key] - row["scores"]["A"][key]

    return dict(
        n=len(keys),
        **{
            key: downside(
                (k[0], change(a[k], key) - change(b[k], key))
                for k in keys
                if key in a[k]["scores"]["A"] and key in b[k]["scores"]["A"]
            )
            for key in ("log", "brier", "T", "H")
        },
    )


def mismatch(rows):
    """Break bid to hidden-hand association only in diagnostic scoring."""
    from .scoring import count_score

    groups = defaultdict(list)
    for r in rows:
        groups[r["context"]].append(r)
    differences = []
    for group in groups.values():
        if len({tuple(r["prefix"]) for r in group}) < 2:
            continue
        for r in group:
            matched = [s for s in group if s["world"] != r["world"]]
            if not matched:
                continue
            errors = defaultdict(list)
            for arm, seat, key, *values in r["count_forecasts"]:
                for s in matched:
                    errors[arm, key].append(
                        count_score(
                            values, s["facts"][int(seat)][key], 13 if key == "T" else 37
                        )["rps"]
                    )
            differences.append(
                (
                    r["cluster"],
                    {
                        a + k: mean(v) - r["scores"][a][k]
                        for (a, k), v in errors.items()
                    },
                )
            )
    return dict(
        n=len(differences),
        **{
            a + k: downside((c, v[a + k]) for c, v in differences)
            for a in "ABU"
            for k in "TH"
        },
    )
