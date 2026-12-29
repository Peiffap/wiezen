"""Score each frozen bank separately. Comparisons always subtract the reference."""

from statistics import mean

from experiments.ordered_measure import ARMS, blocks, check, score

from . import length_checks as checks
from . import length_panel as panel
from .scoring import count_score


def distance(p, q):
    return sum(abs(x - y) for x, y in zip(p, q, strict=True)) / 2


def diagnostics(case, block, prediction, truth):
    label, facts = truth
    measured = score(case, prediction, label)
    counts = {}
    for row in block:
        if row[0] == "forecast":
            _, arm, seat, k, *bins = row
            p = int(seat)
            counts[arm, p, k] = count_score(bins, facts[p][k], 13 if k == "T" else 37)
    aw, av, bw, bv = prediction["work"]
    cards = [c for c, m in label["feasible"].items() if m.bit_count() > 1]
    result = {}
    for arm in ARMS:
        worlds, visits = {"A": (aw, av), "U": (0, 0), "B": (bw, bv)}[arm]
        stats = measured[arm]
        ess = stats["ess"]
        row = dict(
            ess=ess / panel.N,
            peak=stats["peak"],
            worlds=worlds,
            visits=visits,
            per_effective=visits / ess,
        )
        if cards:
            row.update(
                loss=-stats["log"],
                fine=-stats["fine"],
                coarse=-stats["coarse"],
                brier=stats["brier"],
                zeros=stats["zeros"],
                zero_rate=stats["zeros"] / len(cards),
                bins=stats["bins"],
            )
            for other in ("A", "U"):
                row["tv_" + other] = mean(
                    distance(
                        prediction["owners"][arm][card],
                        prediction["owners"][other][card],
                    )
                    for card in cards
                )
        seats = [p for p in range(4) if p != case["actor"]]
        for k in ("T", "H"):
            row[k] = mean(counts[arm, p, k]["rps"] for p in seats)
            row["error_" + k] = mean(counts[arm, p, k]["error"] for p in seats)
        row["roles"] = []
        for p in seats:
            role = "auction" if case["phase"] != "play" else "other"
            if str(p) == label["primary"]:
                role = "primary"
            elif str(p) == label["partner"]:
                role = "partner"
            row["roles"].append(
                dict(
                    seat=p,
                    offset=(p - case["actor"]) % 4,
                    role=role,
                    **{k: counts[arm, p, k]["error"] for k in ("T", "H")},
                )
            )
        result[arm] = row
    return result


def estimate(case, half, one, rep, truth):
    price = panel.seeds(panel.slot(case), rep)[1]
    # The complete pairing and repeat audit already ran on the sealed bytes.
    check(list(checks.shared(half)) == list(checks.shared(one)), "Pair changed")
    left = checks.totals(case, half, price, 0.5, panel.N)
    right = checks.totals(case, one, price, 1, panel.N)
    x = diagnostics(case, half, left, truth)
    y = diagnostics(case, one, right, truth)
    check(x["A"] == y["A"] and x["U"] == y["U"], "Control changed")
    m = sum(p != case["actor"] for p, _ in case["events"])
    if m <= 1:
        check(x == y, "Short history changed")
    label, _ = truth
    metrics = {"A": x["A"], "U": x["U"], "v2": x["B"], "one": y["B"]}
    return dict(
        id=case["id"],
        cluster=case["cluster"],
        position=case["cluster"] % 4 + 1,
        world=case["world"],
        generator=case["generator"],
        stages=case["stages"],
        turn=case["turn"],
        actor=case["actor"],
        fingerprint=case["observation"],
        contract=case["contract"],
        prefix=case["prefix"],
        m=m,
        repeat=rep,
        distinct=len(set(left["keys"])),
        cards=sum(v.bit_count() > 1 for v in label["feasible"].values()),
        values=metrics,
    )


def records(root, views, truth):
    for rep in range(5):
        cases = [c for c in views if rep in panel.repetitions(c["cluster"])]
        if not cases:
            continue
        with (root / f"banks-{rep}" / "bank.out").open() as f:
            stream = iter(blocks(f))
            for c in cases:
                yield estimate(c, next(stream), next(stream), rep, truth[c["id"]])
            check(next(stream, None) is None, "Extra paired records")
