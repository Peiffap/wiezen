"""Paired inference over assigned hands, preserving opening position and redraws."""

from collections import defaultdict
from statistics import mean, stdev

import numpy as np

from experiments.ordered_measure import check

from . import length_panel as panel
from .panel import GENERATORS

ARMS = ("A", "U", "v2", "one")
BANDS = {
    "all": lambda m: True,
    "2+": lambda m: m >= 2,
    "0": lambda m: m == 0,
    "1": lambda m: m == 1,
    "2–3": lambda m: 2 <= m <= 3,
    "4–6": lambda m: 4 <= m <= 6,
    "7+": lambda m: m >= 7,
}
OWNER = ("loss", "fine", "coarse", "brier", "zero_rate", "tv_A", "tv_U")
STRENGTH = ("T", "H", "error_T", "error_H")
EFFORT = ("ess", "peak", "worlds", "visits", "per_effective")
CONTRASTS = (("one", "v2"), ("one", "A"), ("v2", "A"), ("one", "U"), ("v2", "U"))
RESAMPLES = 10_000


def by(rows, field):
    result = defaultdict(list)
    for r in rows:
        result[r[field]].append(r)
    return dict(result)


def counts(rows):
    hands = by(rows, "cluster")
    qualified = [len({r["world"] for r in obs}) for obs in hands.values()]
    positions = [sum(i % 4 == j for i in hands) for j in range(4)]
    return dict(
        hands=len(hands),
        positions=positions,
        views=len(by(rows, "id")),
        single=qualified.count(1),
        both=qualified.count(2),
    )


def bootstrap(hands):
    # The matrix is shared by all metrics on these hands. No simulation seeds.
    h = tuple(sorted(hands))
    rng = np.random.default_rng(20261229)
    draws = np.zeros((RESAMPLES, len(h)), dtype=np.int16)
    for pos in range(4):
        indices = [j for j, i in enumerate(h) if i % 4 == pos]
        n = len(indices)
        if n:
            draws[:, indices] = rng.multinomial(n, [1 / n] * n, RESAMPLES)
    return draws


def hand_means(rows, metrics):
    # At most one observation per generator, stage and redraw, two regular banks.
    for i, hand in sorted(by(rows, "cluster").items()):
        check(
            len(by(hand, "id")) == len(by(hand, "world")),
            "Duplicated stage in a redraw",
        )
        for pair in by(hand, "id").values():
            check(sorted(r["repeat"] for r in pair) == [0, 1], "Missing regular bank")
        yield (
            i,
            [
                [mean(r["values"][arm][k] for r in hand) for k in metrics]
                for arm in ARMS
            ],
        )


def estimates(rows, metrics):
    if not rows:
        return None
    h = dict(hand_means(rows, metrics))
    values = np.asarray(list(h.values()), dtype=float)
    check(np.isfinite(values).all(), "Nonfinite paired estimate")
    position = np.array(list(h)) % 4
    stats = {}
    for a, arm in enumerate(ARMS):
        stats[arm] = dict(zip(metrics, values[:, a].mean(0).tolist(), strict=True))
    draws = bootstrap(h)
    changes = {}
    for test, ref in CONTRASTS:
        # Owner uncertainty is paired on each view with the exact same support.
        diff = values[:, ARMS.index(test)] - values[:, ARMS.index(ref)]
        point = diff.mean(0)
        lower, upper = np.quantile(draws @ diff / len(h), [0.025, 0.975], axis=0)
        if len(h) > 1:
            excluded = (diff.sum(0) - diff) / (len(h) - 1)
        per_position = [
            diff[position == p].mean(0) if p in position else None for p in range(4)
        ]
        changes[test + "-" + ref] = {}
        for j, k in enumerate(metrics):
            vals = [float(p[j]) if p is not None else None for p in per_position]
            col = diff[:, j]
            changes[test + "-" + ref][k] = dict(
                delta=float(point[j]),
                interval=[float(lower[j]), float(upper[j])],
                loo=[float(min(excluded[:, j])), float(max(excluded[:, j]))]
                if len(h) > 1
                else None,
                positions=vals,
                even=mean(vals) if None not in vals else None,
                negative=int((col < 0).sum()),
                positive=int((col > 0).sum()),
                largest=[list(h)[int(np.argmax(col))], float(max(col))],
            )
    return dict(means=stats, changes=changes)


def reliability(rows, arm):
    result = []
    for j in range(10):
        cells = [r["values"][arm]["bins"][j] for r in rows]
        n = sum(x[0] for x in cells)
        result.append(
            dict(
                bin=j,
                n=n,
                prediction=sum(x[1] for x in cells) / n if n else None,
                frequency=sum(x[2] for x in cells) / n if n else None,
            )
        )
    return result


def detail(rows, arm):
    vals = [r["values"][arm] for r in rows]
    ess = [v["ess"] for v in vals]
    # Seats sharing a role split a bank's weight. A redraw on which no
    # seat holds this role is absent from that hand's role-specific mean.
    role = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r, v in zip(rows, vals, strict=True):
        seats = defaultdict(list)
        for seat in v["roles"]:
            for name in (seat["role"], f"clockwise-{seat['offset']}"):
                seats[name].append(seat)
        for name, group in seats.items():
            role[name][r["cluster"]][r["id"]].append(
                {k: mean(s[k] for s in group) for k in ("T", "H")}
            )
    errors = {}
    for name, hands in role.items():
        errors[name] = {
            k: mean(
                mean(mean(bank[k] for bank in pair) for pair in views.values())
                for views in hands.values()
            )
            for k in ("T", "H")
        }
        errors[name]["hands"] = len(hands)
        errors[name]["views"] = sum(len(views) for views in hands.values())
    return dict(
        ess_median=float(np.median(ess)),
        ess_fifth=float(np.quantile(ess, 0.05)),
        ess_min=min(ess),
        below_half=mean(v < 0.5 for v in ess),
        below_tenth=mean(v < 0.1 for v in ess),
        largest_weight=max(v["peak"] for v in vals),
        zeros=sum(v.get("zeros", 0) for v in vals),
        role_errors=errors,
    )


def subset(rows):
    owner = [r for r in rows if r["cards"]]
    result = dict(
        support=counts(rows),
        owner_support=counts(owner),
        empty_views=len(by(rows, "id")) - len(by(owner, "id")),
    )
    if not rows:
        return result
    result.update(
        owner=estimates(owner, OWNER),
        strength=estimates(rows, STRENGTH),
        effort=estimates(rows, EFFORT),
        median_distinct=float(np.median([r["distinct"] for r in rows])),
        diagnostics={a: detail(rows, a) for a in ARMS},
        reliability={a: reliability(owner, a) for a in ARMS},
    )
    return result


def paired(r, test="one", ref="v2", k="loss"):
    return r["values"][test][k] - r["values"][ref][k]


def noise(rows):
    """Compare a scorer-only repeat with changing both bank and pricing seeds."""
    per_view = []
    for key, group in by(rows, "id").items():
        g = sorted(group, key=lambda r: r["repeat"])
        first = g[0]
        check(
            [r["repeat"] for r in g] == list(panel.repetitions(first["cluster"])),
            "Missing noise stream",
        )
        if len(g) == 2:
            continue
        scores = {}
        for metric in (("loss",) if first["cards"] else ()) + ("T", "H"):
            for arm in ("one", "v2", "paired"):
                values = [
                    paired(r, k=metric) if arm == "paired" else r["values"][arm][metric]
                    for r in g
                ]
                fixed = [values[0], *values[2:]]
                scores[arm + "-" + metric] = dict(
                    pricing_sd=stdev(fixed),
                    pricing_abs=mean(
                        abs(a - b) for j, a in enumerate(fixed) for b in fixed[:j]
                    ),
                    joint_abs=abs(values[0] - values[1]),
                )
        per_view.append(dict(id=key, cluster=first["cluster"], metrics=scores))
    return per_view


def within(rows):
    supported = [r for r in rows if r["cards"]]
    changes = []
    for i, h in by(supported, "cluster").items():
        groups = by(h, "world")
        if len(groups) == 2:
            a, b = (mean(paired(r) for r in groups[w]) for w in range(2))
            changes.append(dict(cluster=i, first=a, second=b, spread=abs(b - a)))
    return changes


def study(rows):
    regular = [r for r in rows if r["repeat"] < 2]
    output = []
    for stage in panel.STAGES:
        eligible = [r for r in regular if stage in r["stages"]]
        common = {(r["cluster"], r["world"]) for r in eligible}
        for name in GENERATORS:
            common.intersection_update(
                (r["cluster"], r["world"]) for r in eligible if r["generator"] == name
            )
        for name in GENERATORS:
            selected = [r for r in eligible if r["generator"] == name]
            for scope in ("all", "common"):
                for band, include in BANDS.items():
                    group = [
                        r
                        for r in selected
                        if include(r["m"])
                        and (scope == "all" or (r["cluster"], r["world"]) in common)
                    ]
                    output.append(
                        dict(
                            generator=name,
                            stage=stage,
                            scope=scope,
                            band=band,
                            within=within(group),
                            **subset(group),
                        )
                    )
    return output
