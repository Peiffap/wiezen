"""Check the seven native calls and prices for one matched responder view."""

import re
from math import isclose, isfinite
from statistics import mean

from experiments.ordered_measure import check

from .asker_checks import price_menu

GROUPS = ("block0", "block4", "block8", "block12")
NAMES = ("continuous", *GROUPS, "points", "probabilities")
COUNTS = (
    "visits",
    "nested_worlds",
    "tree_starts",
    "invite",
    "accept",
    "sample_calls",
    "cancellations",
)


def parse(c, rows):
    calls = {}
    controls = ("control4", "control16")
    shape = ((0, 16), (0, 4), (4, 4), (8, 4), (12, 4), (0, 4), (0, 16))
    for name, row, (offset, worlds) in zip(
        ("continuous", *GROUPS, *controls), rows[1:8], shape, strict=True
    ):
        tag, at, n, visits, nested, trees, ticket, *extra = row
        check(
            tag == ("control" if name in controls else "block")
            and (int(at), int(n)) == (offset, worlds)
            and re.fullmatch("[0-9a-f]{16}", ticket),
            "Wrong block, offset or digest",
        )
        work = dict(zip(COUNTS, map(int, (visits, nested, trees, *extra)), strict=True))
        check(
            min(work.values()) >= 0
            and work["cancellations"] == 0
            and work["visits"] >= work["invite"] + work["accept"],
            "Incomplete pricing work",
        )
        check(
            work["nested_worlds"] % 2 == 0
            and work["sample_calls"]
            == work["nested_worlds"] // 2 + int(name not in GROUPS),
            "Wrong sampler calls",
        )
        work["direct"] = work["visits"] - work["invite"] - work["accept"]
        calls[name] = dict(ticket=ticket, worlds=worlds, **work)
    check(
        dict(calls["block0"], sample_calls=calls["block0"]["sample_calls"] + 1)
        == calls["control4"]
        and calls["continuous"] == calls["control16"],
        "Control mismatch",
    )
    n = len(c["legal"])
    check(
        len(rows) == 9 + n * len(NAMES) and rows[-1] == ["verified", rows[0][1]],
        "Missing native parity check",
    )
    menus = {}
    for i, name in enumerate(NAMES):
        group = rows[8 + n * i : 8 + n * (i + 1)]
        check(
            all(r[:2] == ["forecast", name] for r in group), "Unexpected forecast order"
        )
        menu = price_menu(c, [["price", *r[2:]] for r in group])
        check(all(isfinite(v) for v, _ in menu.values()), "Non-finite price")
        menus[name] = menu
    for a in c["legal"]:
        ev, _ = menus["points"][a]
        same, p = menus["probabilities"][a]
        check(
            ev == same
            and isclose(
                ev, mean(menus[g][a][0] for g in GROUPS), abs_tol=1e-12, rel_tol=1e-12
            )
            and isclose(
                p, mean(menus[g][a][1] for g in GROUPS), abs_tol=1e-12, rel_tol=1e-12
            ),
            "Inconsistent pooled menu",
        )
    return dict(calls=calls, menus=menus)
