"""Audit paired native work and predictions without opening truth."""

import math
import re
from collections import Counter

from experiments.ordered_measure import ARMS, bank, blocks, check

from . import length_panel as panel


def event_work(block, price, case):
    """Check all event keys and the two independent work columns per proposal."""
    menus = case["menus"]
    bids = (
        sum(actor != case["actor"] for actor, _ in case["events"])
        if case["phase"] in ("bid", "alone")
        else 0
    )
    ix = j = worlds = visits = 0
    pending = None
    for row in block:
        kind = row[0]
        if kind == "key":
            check(
                pending is None and row[1:3] == [str(ix), str(j)] and len(row) == 4,
                "Unexpected event key",
            )
            pending = row[3]
        elif kind == "event":
            _, w, index, _, _, reason, fp, factor, n, v, *menu = row
            count, cost = int(n), int(v)
            check(
                (int(w), int(index)) == (ix, j)
                and re.fullmatch("[0-9a-f]{16}", fp)
                and math.isfinite(float(factor)),
                "Broken event order",
            )
            check(
                j < len(menus) and [int(t.split(":")[0]) for t in menu] == menus[j],
                "Changed teacher menu",
            )
            if reason == "include":
                check(
                    pending == str(panel.event_key(price, j))
                    and count >= 4
                    and cost >= 0,
                    "Missing key or private work",
                )
                check(
                    all(math.isfinite(float(t.split(":")[1])) for t in menu),
                    "Nonfinite event price",
                )
            else:
                check(
                    reason == "own" and pending == "-" and count == cost == 0,
                    "Skipped event changed",
                )
            pending = None
            j += 1
            worlds += count
            visits += cost
        elif kind == "world":
            _, w, fp, a, b, aw, av, bw, bv = row
            check(
                pending is None
                and int(w) == ix
                and re.fullmatch("[0-9a-f]{16}", fp)
                and all(math.isfinite(float(x)) for x in (a, b))
                and min(int(aw), int(av)) >= 0
                and (int(bw), int(bv)) == (worlds, visits),
                "Unbalanced proposal",
            )
            check(
                (int(aw) >= 4 * bids and float(a) <= 0)
                if bids
                else int(aw) == int(av) == float(a) == 0,
                "Reference work mismatch",
            )
            ix += 1
            j = worlds = visits = 0
        else:
            check(not j and pending is None, "Interrupted events")
    check(not j and pending is None, "Trailing event")


def totals(case, block, price, power, count):
    event_work(block, price, case)
    result = bank(
        case,
        [r for r in block if r[0] not in ("key", "forecast")],
        count,
        exponent=power,
    )
    check(result["events"] == case["events"], "Events differ from teacher")
    check(all(0 <= c < 52 for c in result["owners"]["U"]), "Invalid card ID")
    if not any(actor != case["actor"] for actor, _ in case["events"]):
        check(result["mass"]["B"] == result["mass"]["U"], "Nonunit empty history")
    by_arm = {arm: {} for arm in ARMS}
    for r in block:
        if r[0] != "forecast":
            continue
        _, arm, seat, label, *bins = r
        key = int(seat), label
        check(
            arm in ARMS
            and key not in by_arm[arm]
            and int(seat) in range(4)
            and int(seat) != case["actor"]
            and label in ("T", "H"),
            "Changed diagnostic seat",
        )
        support = 14 if label == "T" else 38
        numbers = [x.split(":") for x in bins]
        p = [float(v) for _, v in numbers]
        check(
            [int(i) for i, _ in numbers] == list(range(support))
            and min(p) >= 0
            and math.isclose(sum(p), 1, abs_tol=1e-10),
            "Broken strength distribution",
        )
        by_arm[arm][key] = bins
    check(all(len(x) == 6 for x in by_arm.values()), "Missing strength predictions")
    for arm in ARMS:
        if len(set(result["weights"][arm])) == 1:
            check(by_arm[arm] == by_arm["U"], "Constant weights changed strength")
    return result


def shared(block):
    """Only B's combined log and the resulting B distributions can vary."""
    for r in block:
        if r[0] == "case":
            yield r[2:]
        elif r[0] == "world":
            yield r[:4] + r[5:]
        elif r[0] not in ("owner", "forecast", "mass") or r[1] != "B":
            yield r


def pair(case, left, right, price, count=panel.N):
    check(
        list(shared(left)) == list(shared(right)),
        "Changed paired controls, event or cost",
    )
    first = totals(case, left, price, 0.5, count)
    last = totals(case, right, price, 1, count)
    m = sum(actor != case["actor"] for actor, _ in first["events"])
    if m <= 1:
        check(left[1:] == right[1:], "Short-history identity changed")
    x, y = first["mass"]["B"], last["mass"]["B"]
    check(
        y[4] + 1e-9 >= x[4] and y[3] <= x[3] + 1e-12, "More concentrated exponent one"
    )
    aw, av, bw, bv = first["work"]
    check(case["phase"] != "play" or aw == av == 0, "Unexpected play reference pricing")
    return m, dict(A_worlds=aw, A_visits=av, B_worlds=bw, B_visits=bv, visits=av + bv)


def check_repeat(first_bank, c, rep, block):
    # Pricing changes preserve proposal order and U. A uses the pricing seed too.
    if rep == 1:
        return
    identity = [
        r[:3] if r[0] == "world" else r
        for r in block
        if r[0] in ("world", "support")
        or r[0] in ("mass", "forecast", "owner")
        and r[1] == "U"
    ]
    slot = panel.slot(c)
    if rep == 0:
        first_bank[slot] = identity
    else:
        check(
            first_bank.get(slot) == identity,
            "Changed first-bank proposals or unit controls",
        )


def paired_work(views, rep, lines, first_bank):
    def canonical():
        for line in lines:
            check(line and line == " ".join(line.split()), "Noncanonical bank row")
            yield line

    stream = iter(blocks(canonical()))
    costs = []
    groups = Counter()
    for c in views:
        if rep not in panel.repetitions(c["cluster"]):
            continue
        left, right = next(stream, None), next(stream, None)
        check(left and right, "Partial pair")
        price = panel.seeds(panel.slot(c), rep)[1]
        m, charge = pair(c, left, right, price)
        check_repeat(first_bank, c, rep, left)
        groups[str(m)] += 1
        costs.extend([charge, charge])
    check(next(stream, None) is None, "Extra paired work")
    return costs, dict(
        pairs=len(costs) // 2,
        scored_events=groups,
        **{
            k: sum(r[k] for r in costs)
            for k in ("A_worlds", "A_visits", "B_worlds", "B_visits")
        },
    )


def fixed_control(block, observer):
    """Only the documented one-proposal 52,52 bypass has no distributions."""
    check(
        [r[0] for r in block]
        == [
            "case",
            "key",
            "event",
            "key",
            "event",
            "world",
            "support",
            "mass",
            "mass",
            "mass",
        ],
        "Changed fixed control",
    )
    for j in range(2):
        check(block[1 + 2 * j] == ["key", "0", str(j), "-"], "Fixed event priced")
        row = block[2 + 2 * j]
        check(
            row[1:10]
            == [
                "0",
                str(j),
                str((observer + j - 2) % 4),
                "52",
                "fixed",
                "0000000000000000",
                "0",
                "0",
                "0",
            ]
            and "52" in row[10:],
            "Fixed event mismatch",
        )
    check(
        block[5][1:] == ["0", "0000000000000000", "0", "0", "0", "0", "0", "0"]
        and block[6][1:] == [str(observer), "1", "1"]
        and all(
            r[1:] == [arm, "0", "1", "1", "1", "1", "1", "0"]
            for arm, r in zip(ARMS, block[7:], strict=True)
        ),
        "Fixed control not neutral",
    )


def preflight(half, full):
    """Read the exact four synthetic banks from the native preflight only."""
    a, b = (list(blocks(text.splitlines())) for text in (half, full))
    check(len(a) == len(b) == 4, "Incomplete preflight")
    opener = int(next(r[1] for r in a[0] if r[0] == "support"))
    visits = 0
    for i, actions in enumerate(([], [53], [52, 52], [52, 53, 52, 52])):
        actor = (opener + len(actions)) % 4
        if i == 2:
            check(a[i] == b[i], "Changed fixed bypass")
            fixed_control(a[i], actor)
            continue
        case = dict(
            actor=actor,
            observation=a[i][0][3],
            phase="bid",
            prefix=actions,
            events=[((opener + j) % 4, action) for j, action in enumerate(actions)],
            # These synthetic prefix controls do not have a matched teacher file.
            menus=[
                [int(t.split(":")[0]) for t in r[10:]]
                for r in a[i]
                if r[:2] == ["event", "0"]
            ],
        )
        m, cost = pair(case, a[i], b[i], 601, 2)
        check(m == (0, 1, 0, 3)[i], "Wrong control length")
        visits += cost["visits"]
    return visits
