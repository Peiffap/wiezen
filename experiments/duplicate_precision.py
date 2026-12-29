"""Fixed-work design checks on audited board gaps, never individual rotations."""

import math
from statistics import correlation, fmean, variance

import numpy as np

from experiments.ordered_measure import check
from rl.rotations import ORDERS

FRACTION = 1 / 4
SAMPLES = 10_000


def _groups(rows, size):
    groups = [[] for _ in ORDERS]
    check(all(type(b) is int and b >= 0 for b in rows), "Invalid board ID")
    for board in sorted(rows):
        groups[board % len(groups)].append(board)
    check(all(len(g) == size for g in groups), "Incomplete or unbalanced orders")
    return groups


def _support(low, high):
    return dict(
        boards=len(high),
        decisive_low=sum(x != 0 for x in low),
        decisive_high=sum(x != 0 for x in high),
        difference_variance=variance(y - x for x, y in zip(low, high, strict=True)),
        sign_changes=sum(
            (x > 0) != (y > 0) or (x < 0) != (y < 0)
            for x, y in zip(low, high, strict=True)
        ),
        correlation=correlation(low, high)
        if len(set(low)) > 1 and len(set(high)) > 1
        else None,
    )


def pilot(rows, *, hours):
    """Board ID -> (low gap, high gap, low hours, high hours), on distinct pilot deals."""
    groups = _groups(rows, 4)
    check(math.isfinite(hours) and hours > 0, "Invalid comparison budget")
    support = []
    for group in groups:
        low, high, lc, hc = zip(*(rows[b] for b in group), strict=True)
        check(
            all(map(math.isfinite, low + high + lc + hc)) and min(lc + hc) > 0,
            "Missing or invalid gap or cost",
        )
        support.append(_support(low, high))

    def products(skip=None):
        def moments(group):
            low, high, lc, hc = zip(*(rows[b] for b in group if b != skip), strict=True)
            return (
                variance(high),
                variance(y - x for x, y in zip(low, high, strict=True)),
                fmean(lc),
                fmean(hc),
            )

        # Equal schedule weights even when one class has only three boards left.
        vh, vd, cl, ch = map(fmean, zip(*map(moments, groups), strict=True))
        direct = vh * ch
        paired = (vh + (1 / FRACTION - 1) * vd) * (cl + FRACTION * ch)
        return dict(
            high_variance=vh,
            difference_variance=vd,
            low_hours=cl,
            high_hours=ch,
            direct=direct,
            paired=paired,
            ratio=paired / direct if direct > 0 else None,
        )

    result = products()
    ratios = [products(board)["ratio"] for board in sorted(rows)]
    result.update(
        orders=support,
        leave_one_out=ratios,
        paired_passes=all(
            r is not None and r < 1 and not math.isclose(r, 1)
            for r in [result["ratio"], *ratios]
        ),
        hours=hours,
        half_widths={
            name: 1.96 * math.sqrt(result[name] / hours) if result["direct"] else None
            for name in ("direct", "paired")
        },
    )
    return result


def screen(low, high, *, paired, seed):
    """Mappings of absolute board IDs to gaps. 'paired' is the independent selection."""
    check(type(seed) is int and seed >= 0, "Invalid resampling seed")
    check(
        len(high) == len(paired) and set(high) == set(paired) <= set(low),
        "Changed paired boards",
    )
    _groups(low, 168)
    both = _groups(high, 42)
    single = _groups(low.keys() - high.keys(), 126)
    check(
        all(map(math.isfinite, low.values()))
        and all(map(math.isfinite, high.values())),
        "Invalid gap",
    )
    # Each row contributes to L, the direct H estimate and the correction.
    # Joint draws preserve their covariance, including exact agreements.
    rng = np.random.default_rng(seed)
    mean = np.zeros(3)
    draws = np.zeros((SAMPLES, 3))
    changes = []
    for subset, weight in ((both, FRACTION), (single, 1 - FRACTION)):
        for group in subset:
            values = np.array(
                [
                    (weight * low[b], high[b], high[b] - low[b])
                    if b in high
                    else (weight * low[b], 0, 0)
                    for b in group
                ]
            ) / len(ORDERS)
            center = values.mean(axis=0)
            mean += center
            changes.extend((center - values) / (len(group) - 1))
            for start in range(0, SAMPLES, 500):
                batch = draws[start : start + 500]
                indices = rng.integers(len(group), size=(len(batch), len(group)))
                batch += values[indices].mean(axis=1)

    def estimates(x):
        return np.column_stack((x, x[:, 0] + x[:, 2]))

    point = estimates(mean[None, :])[0]
    loo = estimates(mean + np.array(changes))
    bounds = np.quantile(estimates(draws), [0.025, 0.975], axis=0)
    result = dict(seed=seed, samples=SAMPLES)
    for i, key in enumerate(("low", "direct_high", "correction", "adjusted_high")):
        a, b = bounds[:, i]
        result[key] = dict(
            mean=float(point[i]),
            interval=None
            if math.isclose(a, b, abs_tol=1e-14)
            else [float(a), float(b)],
            leave_one_out=[float(loo[:, i].min()), float(loo[:, i].max())],
        )
    for key, gaps in (("low", low), ("direct_high", high)):
        losses = [g for g in gaps.values() if g <= -1]
        result[key].update(
            boards=len(gaps),
            ties=sum(x == 0 for x in gaps.values()),
            worst=min(gaps.values()),
            best=max(gaps.values()),
            severe=len(losses),
            mean_severe=fmean(losses) if losses else None,
        )
    return result
