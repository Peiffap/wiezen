"""Validate native private responder controls and expose only work totals."""

import math
import re
from collections import Counter

from experiments.ordered_measure import blocks, check

ARMS = ("base", "unit", "conditioned", "independent")
FIELDS = (
    "visits",
    "score_visits",
    "calls",
    "events",
    "score_worlds",
    "bank_worlds",
    "reply_worlds",
)
ZERO = "0" * 16


def vector(tokens, ids, *, distribution=False):
    items = [token.split(":") for token in tokens]
    check([k for k, _ in items] == list(map(str, ids)), "Changed bin or menu order")
    values = [float(v) for _, v in items]
    check(all(map(math.isfinite, values)), "Non-finite value")
    if distribution:
        check(min(values) >= 0 and math.isclose(sum(values), 1), "Invalid forecast")


def arm_work(c, rows, n, arm):
    reply, weights, prices, stream, *forecasts = rows
    check(
        reply[:3] == ["reply", str(n), arm] and len(reply) == 13, "Wrong effort or arm"
    )
    check(
        int(reply[3]) in c["legal"]
        and math.isfinite(float(reply[4]))
        and 1 - 1e-8 <= float(reply[5]) <= n + 1e-8,
        "Invalid reply",
    )
    costs = dict(zip(FIELDS, map(int, reply[6:]), strict=True))
    scored = arm in ARMS[2:]
    independent = arm == "independent"
    check(
        min(costs.values()) >= 0
        and costs["visits"] >= costs["score_visits"]
        and costs["bank_worlds"] == n * (1 + independent)
        and costs["calls"] == n * scored
        # The paired arms both price at least the opening action. Each event
        # uses four scoring worlds before any nested work, even at zero visits.
        and costs["events"] >= costs["calls"]
        and costs["score_worlds"] >= 4 * costs["events"]
        and (
            scored
            or not any(costs[k] for k in ("score_visits", "events", "score_worlds"))
        ),
        "Invalid arm charges",
    )
    w = list(map(float, weights[1:]))
    check(
        weights[0] == "weights"
        and len(w) == n
        and min(w) > 0
        and math.isclose(sum(w), n)
        and (scored or w == [1.0] * n),
        "Invalid weights",
    )
    check(prices[0] == "prices", "Missing prices")
    vector(prices[1:], c["legal"])
    check(
        stream[0] == "stream"
        and len(stream) == 10
        and all(re.fullmatch("[0-9a-f]{16}", s) for s in stream[1:]),
        "Malformed stream",
    )
    root4, root, other4, other, *paths, score = stream[1:]
    check(
        (n != 4 or (root4 == root and other4 == other))
        and root4 != ZERO
        and root != ZERO
        and (independent or other == other4 == ZERO)
        and (
            not independent
            or (other4 not in (root4, ZERO) and other not in (root, ZERO))
        )
        and (score != ZERO) == scored,
        "Invalid bank or scorer",
    )
    bins = [
        (str(seat), tag, width)
        for seat in range(4)
        if seat != c["actor"]
        for tag, width in (("T", 14), ("H", 38))
    ]
    for row, (seat, tag, width) in zip(forecasts, bins, strict=True):
        check(row[:4] == ["forecast", arm, seat, tag], "Wrong forecast seat or kind")
        vector(row[4:], range(width), distribution=True)
    paired = (
        root4,
        root,
        paths,
        costs["reply_worlds"],
        costs["visits"] - costs["score_visits"],
    )
    exact = (reply[3:], weights, prices, [row[2:] for row in forecasts])
    return costs, paired, exact, (root4, other4), (score, costs["events"])


def costs_by_arm(offers, rows, commands):
    check(rows and rows[-1] == f"verified {len(offers)}", "Incomplete responder stage")
    totals = []
    details = {}
    for i, (c, b, cmd) in enumerate(
        zip(offers, blocks(rows[:-1]), commands, strict=True)
    ):
        check(
            len(b) == 82
            and b[0]
            == [
                "case",
                str(i),
                c["observation"],
                str(c["actor"]),
                str(c["asker"]),
                *cmd.split()[2:],
            ]
            and b[1] == ["legal", *map(str, c["legal"])],
            "Wrong responder view",
        )
        total = 0
        prefix = None
        for n, start in ((4, 2), (8, 42)):
            records = []
            for j, arm in enumerate(ARMS):
                pos = start + 10 * j
                record = arm_work(c, b[pos : pos + 10], n, arm)
                records.append(record)
                costs = record[0]
                total += costs["visits"]
                details.setdefault(f"{n}-{arm}", Counter()).update(costs)
            base, unit, conditioned, independent = records
            check(
                all(r[1] == base[1] for r in records[1:]),
                "Changed reply stream or unweighted work",
            )
            check(base[2] == unit[2], "Unit control mismatch")
            check(conditioned[4] == independent[4], "Unpaired scorer")
            check(prefix is None or prefix == independent[3], "Bank prefix mismatch")
            prefix = independent[3]
        totals.append(total)
    return totals, details
