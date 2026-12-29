"""Paired uncertainty over independent hands, keeping both redraws together."""

from collections import defaultdict
from statistics import mean

import numpy as np

from experiments.ordered_measure import check

from . import vraag_panel as panel
from .panel import GENERATORS
from .vraag_values import ARMS, CONTRASTS, OWNER, STRENGTH

SAMPLES = 10_000
SEED = 20261229
STRATA = (
    "all",
    "common",
    "target",
    "no_target",
    "exposed",
    "unexposed",
    "I_flipped",
    "C_flipped",
    "single",
    "reopened",
    "target_pass",
    "target_join",
    "target_raise",
    "pass_after_ask",
    "joined",
    "displaced_ask",
    "displaced_join",
    "Troel",
    "Troela",
)


def group(rows):
    hands = defaultdict(list)
    for row in rows:
        hands[row["cluster"]].append(row)
    for pair in hands.values():
        check(len({r["world"] for r in pair}) == len(pair) <= 2, "Repeated redraw")
    return dict(sorted(hands.items()))


def coverage(rows):
    hands = group(rows)
    return dict(
        hands=len(hands),
        views=len(rows),
        positions=[sum(h % 4 == j for h in hands) for j in range(4)],
        redraws=[
            panel.STUDY.hands - len(hands),
            sum(len(h) == 1 for h in hands.values()),
            sum(len(h) == 2 for h in hands.values()),
        ],
    )


def bootstrap(ids):
    rng = np.random.Generator(np.random.PCG64(SEED))
    draws = np.zeros((SAMPLES, len(ids)), dtype=np.int16)
    for pos in range(4):
        idx = [j for j, i in enumerate(ids) if i % 4 == pos]
        n = len(idx)
        if n:
            draws[:, idx] = rng.multinomial(n, [1 / n] * n, SAMPLES)
    return draws


def summarize(rows, metrics):
    if not rows:
        return None
    hands = group(rows)
    ids = list(hands)
    values = np.asarray(
        [
            [
                [mean(r["arms"][arm]["values"][k] for r in pair) for k in metrics]
                for arm in ARMS
            ]
            for pair in hands.values()
        ],
        dtype=float,
    )
    check(np.isfinite(values).all(), "Nonfinite paired estimate")
    means = {
        a: dict(zip(metrics, values[:, j].mean(0).tolist(), strict=True))
        for j, a in enumerate(ARMS)
    }
    columns = {}
    for pair in CONTRASTS:
        left, right = pair
        delta = values[:, ARMS.index(left)] - values[:, ARMS.index(right)]
        for j, k in enumerate(metrics):
            columns[pair + "_" + k] = delta[:, j]
    shares = {}
    if "variance" in metrics:
        idx = metrics.index("variance")
        for a in "AI":
            control = values[:, ARMS.index(a), idx]
            columns["margin_" + a] = values[:, ARMS.index("C"), idx] - 0.90 * control
            exposed = mean(
                mean(
                    r["arms"][a]["values"]["variance"] if r["target"] else 0.0
                    for r in pair
                )
                for pair in hands.values()
            )
            shares[a] = (
                exposed / means[a]["variance"] if means[a]["variance"] > 0 else None
            )
    v = np.column_stack(list(columns.values()))
    n = len(ids)
    pos = np.asarray(ids) % 4
    draws = bootstrap(ids) @ v / n
    lower, upper = np.quantile(draws, [0.025, 0.975], axis=0, method="linear")
    if n > 1:
        leave = (v.sum(0) - v) / (n - 1)
    effects = {}
    for j, (key, x) in enumerate(columns.items()):
        seats = [float(x[pos == p].mean()) if p in pos else None for p in range(4)]
        effects[key] = dict(
            mean=float(x.mean()),
            interval=[float(lower[j]), float(upper[j])],
            positions=seats,
            equal_position=mean(seats) if None not in seats else None,
            leave_one_out=[float(leave[:, j].min()), float(leave[:, j].max())]
            if n > 1
            else None,
            low=[ids[int(x.argmin())], float(x.min())],
            high=[ids[int(x.argmax())], float(x.max())],
            signs=[int((x < 0).sum()), int((x == 0).sum()), int((x > 0).sum())],
        )
    return dict(means=means, effects=effects, target_share=shares)


def calibration(rows, arm):
    observations = [b["arms"][arm] for r in rows for b in r["repeats"]]
    cells = []
    for j in range(10):
        n, p, y = (
            map(sum, zip(*(r["bins"][j] for r in observations), strict=True))
            if observations
            else (0, 0.0, 0)
        )
        cells.append(
            dict(
                bin=j, n=n, forecast=p / n if n else None, observed=y / n if n else None
            )
        )
    denominator = sum(r["feasible_predictions"] for r in rows) * panel.REPEATS
    check(
        sum(c["n"] for c in cells) == denominator,
        "Missing feasible calibration predictions",
    )
    return dict(
        denominator=denominator,
        bins=cells,
        raw_zeros=sum(len(r["zeros"]) for r in observations),
    )


def strata(rows):
    frames = [
        {(r["cluster"], r["world"]) for r in rows if r["generator"] == g}
        for g in GENERATORS
    ]
    common = set.intersection(*frames)
    for g in GENERATORS:
        whole = [r for r in rows if r["generator"] == g]
        for tag in STRATA:
            selected = [
                r
                for r in whole
                if (
                    (r["cluster"], r["world"]) in common
                    if tag == "common"
                    else tag in r["tags"]
                )
            ]
            eligible = [r for r in selected if r["cards"]]
            yield dict(
                generator=g,
                scope=tag,
                coverage=coverage(selected),
                owner_coverage=coverage(eligible),
                skipped_owner_views=len(selected) - len(eligible),
                owner=summarize(eligible, OWNER),
                strength=summarize(selected, STRENGTH),
                calibration={arm: calibration(selected, arm) for arm in ARMS},
            )


def decision(primary, work):
    owner = primary["owner"]
    margins = {
        a: bool(
            owner
            and owner["means"][a]["variance"] > 0
            and owner["effects"]["margin_" + a]["mean"] < 0
            and owner["effects"]["margin_" + a]["interval"][1] < 0
        )
        for a in "AI"
    }
    return dict(
        margins=margins,
        work=work,
        passed=all(margins.values()) and all(work[a] for a in "IC"),
    )
