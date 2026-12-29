"""Audit native proposal weights and aggregate forecasts without labels."""

import math
from itertools import accumulate

from experiments.ordered_measure import check


def fields(rows, tag):
    row = next(rows, "").split()
    check(row[:1] == [tag], f"Missing {tag}")
    return row[1:]


def proposal(rows, case, q, masks, logs):
    i, ordinal, *values = fields(rows, "weight")
    check((int(i), int(ordinal)) == (case, q), "Weight order")
    by_mask = {}
    for arm, value in zip("AICB", map(float, values), strict=True):
        check(math.isfinite(value) and value <= 0, "Invalid log weight")
        if arm != "B":
            check(
                -4 <= value and by_mask.setdefault(masks[arm], value) == value,
                "Invalid or changed orientation weight",
            )
        logs[arm].append(value)


def mass(rows, arm, logs):
    name, *values, finite, zeros = fields(rows, "mass")
    peak = max(logs)
    shifted = tuple(x - peak for x in logs)
    weights = [math.exp(x) for x in shifted]
    total = sum(weights)
    squares = sum(w * w for w in weights)
    expected = (peak, total, squares, 1 / total, total * total / squares)
    check(
        name == arm
        and int(finite) == len(weights)
        and int(zeros) == weights.count(0.0) == 0
        and all(
            math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-12)
            for x, y in zip(expected, map(float, values), strict=True)
        ),
        "Inconsistent mass or support",
    )
    return shifted, sorted(w / total for w in weights), expected


def probabilities(values, width, uniform_count):
    p = tuple(map(float, values))
    check(
        len(p) == width
        and all(0 <= x <= 1 + 1e-12 for x in p)
        and abs(sum(p) - 1) <= 1e-12,
        "Invalid probability vector",
    )
    if uniform_count:
        check(
            all(abs(x * uniform_count - round(x * uniform_count)) < 1e-9 for x in p),
            "Invalid uniform sample fraction",
        )
    return p


def distributions(rows, observer, arm, uniform_count):
    owners = {}
    line = next(rows, "").split()
    while line[:1] == ["owner"]:
        _, name, card, *values = line
        card = int(card)
        p = probabilities(values, 4, uniform_count)
        check(
            name == arm
            and 0 <= card < 52
            and (not owners or card > next(reversed(owners)))
            and p[observer] == 0,
            "Invalid owner order or observer mass",
        )
        owners[card] = p
        line = next(rows, "").split()
    check(owners, "Empty owner forecast")
    counts = {}
    for seat in range(4):
        if seat == observer:
            continue
        for kind, width in (("T", 14), ("H", 38)):
            if counts:
                line = next(rows, "").split()
            check(line[:4] == ["forecast", arm, str(seat), kind], "Strength identity")
            bins = [word.split(":") for word in line[4:]]
            check([int(i) for i, _ in bins] == list(range(width)), "Strength bins")
            counts[seat, kind] = probabilities(
                [v for _, v in bins], width, uniform_count
            )
    return owners, counts


def bounds(weights, result, uniform):
    """U identifies the count k in each cell, without revealing which proposals."""
    lower = list(accumulate(weights, initial=0.0))
    upper = list(accumulate(reversed(weights), initial=0.0))
    for forecast, reference in zip(result, uniform, strict=True):
        for key, probabilities in forecast.items():
            for value, fraction in zip(probabilities, reference[key], strict=True):
                k = round(fraction * len(weights))
                check(
                    lower[k] - 1e-12 <= value <= upper[k] + 1e-12,
                    "Probability outside uniform count bounds",
                )


def forecasts(rows, observer, deals, logs, base):
    n = len(deals)
    check(
        n >= 2
        and list(map(int, fields(rows, "support")))
        == [observer, n, len({deal for deal, _ in deals})],
        "Invalid proposal support",
    )
    logs["U"] = [0.0] * n
    # Only retain the current view for cross-repetition identity checks.
    identical = base.setdefault("weights", {})
    paid = []
    records = {}
    for arm in "AICBU":
        signature, weights, moments = mass(rows, arm, logs[arm])
        result = distributions(rows, observer, arm, n if arm == "U" else None)
        records[arm] = (result, moments)
        check(
            identical.setdefault(signature, result) == result,
            "Identical proposal weights changed a forecast",
        )
        # Every proposal contributes one complete assignment. Expected
        # remaining hand counts must be integral and independent of price.
        owners, _ = result
        totals = [sum(column) for column in zip(*owners.values(), strict=True)]
        sizes = tuple(map(round, totals))
        check(
            all(
                0 <= n <= 13 and abs(x - n) < 1e-10
                for x, n in zip(totals, sizes, strict=True)
            )
            and base.setdefault("sizes", sizes) == sizes,
            "Inconsistent aggregate hand counts",
        )
        # Every finite, strictly positive weighting of the same sample has
        # exactly the same nonempty bins. These are not hard feasibility masks.
        support = tuple(
            tuple((k, tuple(x > 0 for x in p)) for k, p in dist.items())
            for dist in result
        )
        check(base.setdefault("support", support) == support, "Changed sampled support")
        if arm == "U":
            for paid_weights, forecast in paid:
                bounds(paid_weights, forecast, result)
        else:
            paid.append((weights, result))
    return records
