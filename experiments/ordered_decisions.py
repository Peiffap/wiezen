"""Reconcile native paired traces and price decisions on independent streams."""

import math
from statistics import mean

from experiments.ordered_measure import check, header


def optional(x):
    return None if x == "-" else float(x)


def decision(case, block, arm, mode, draws):
    header(case, block)
    legal = case["legal"]
    actions = {}
    comparisons = {}
    cost = {}
    gaps = {}
    info = None
    work = None
    for kind, *row in block[1:]:
        if kind == "decision":
            (
                policy,
                purpose,
                seat,
                choice,
                value,
                positive,
                first,
                fresh,
                full,
                grouped,
                eliminated,
            ) = row
            check(
                info is None
                and (policy, purpose, int(seat)) == (arm, mode, case["actor"]),
                "Wrong policy, mode or actor",
            )
            info = dict(
                arm=arm,
                mode=mode,
                choice=int(choice),
                value=float(value),
                positive=float(positive),
                draws=int(first) + int(fresh),
                confirmations=int(fresh),
                full=int(full),
                grouped=int(grouped),
                eliminated=int(eliminated),
            )
        elif kind == "work":
            check(work is None, "Duplicate work")
            work = dict(
                zip(
                    ("visits", "worlds", "cards", "exchanges"),
                    map(int, row),
                    strict=True,
                )
            )
        elif kind == "cost":
            check(row[0] not in cost, "Duplicate cost")
            cost[row[0]] = list(map(int, row[1:]))
        elif kind == "paired":
            a, stage, n, gap, se, contender = row
            check(int(a) not in comparisons, "Duplicate comparison")
            comparisons[int(a)] = dict(
                stage=stage,
                n=int(n),
                gap=optional(gap),
                se=optional(se),
                contender=bool(int(contender)),
            )
        elif kind == "gap_se":
            check(int(row[0]) not in gaps, "Duplicate review gap")
            gaps[int(row[0])] = optional(row[1])
        elif kind == "action":
            a, r, stage, n = map(int, row[:4])
            w, w2 = map(float, row[4:6])
            positive, points, ess = map(float, row[11:])
            check(
                stage in (0, 1)
                and 0 < n <= draws
                and w > 0
                and w2 > 0
                and 1 - 1e-8 <= ess <= n + 1e-8
                and math.isclose(ess, w * w / w2),
                "Invalid action weights",
            )
            stat = dict(rep=r, n=n, ess=ess, value=points / w, positive=positive / w)
            if case["phase"] != "play":
                sn, sw, sw2, win, pts = map(float, row[6:11])
                check(
                    0 <= sn <= n and 0 <= win <= sw <= w + 1e-8,
                    "Invalid standing support",
                )
                stat.update(
                    standing=sw / w,
                    standing_ess=sw * sw / sw2 if sw else None,
                    made=win / sw if sw else None,
                    conditional=pts / sw if sw else None,
                )
            stages = actions.setdefault(a, {})
            check(stage not in stages, "Duplicate stage")
            stages[stage] = stat
        elif kind != "vraag":
            raise ValueError(f"Unknown paired row {kind}")
    check(
        info
        and work
        and set(cost) == {"outer", "inner"}
        and info["draws"] == draws
        and info["choice"] in legal,
        "Incomplete decision",
    )
    check(list(actions) == list(comparisons) == legal, "Changed legal action order")
    check(
        not any(cost["inner"]) and cost["outer"][-1] <= work["visits"],
        "Unexpected inner propagation or excess cost",
    )
    full = aliases = 0
    for a, stages in actions.items():
        check(
            0 in stages
            and (1 not in stages or stages[1]["n"] <= info["confirmations"]),
            "Invalid stage",
        )
        rep = stages[0]["rep"]
        if a != rep:
            check(
                rep < a
                and stages == actions[rep]
                and comparisons[a] == comparisons[rep],
                "Card alias changed price",
            )
            aliases += 1
        elif not (case["phase"] == "alone" and a == 81):
            full += sum(s["n"] for s in stages.values())
    check((full, aliases) == (info["full"], info["grouped"]), "Unreconciled work")
    chosen = actions[info["choice"]]
    final = chosen[max(chosen)]
    for key in ("value", "positive"):
        check(
            math.isclose(final[key], info[key], abs_tol=1e-9), "Decision price mismatch"
        )
    if mode == "review":
        check(
            not info["confirmations"]
            and list(gaps) == legal
            and all(s[0]["n"] == draws for s in actions.values()),
            "Incomplete exhaustive review",
        )
    return dict(info, **work, cost=cost, actions=actions, comparisons=comparisons)


def price(choices, reviews):
    """Price both frozen choices in each of two independent all-action reviews."""
    check(
        len(choices) == len(reviews) == 2
        and all(r["mode"] == "review" for r in reviews),
        "Expected two independent reviews",
    )

    def value(r, a):
        return r["actions"][a][0]["value"]

    favorite = mean(value(r, other["choice"]) for r, other in (reviews, reviews[::-1]))
    rows = []
    for a, b in choices:
        check(
            a["arm"] == "A" and b["arm"] == "B" and a["mode"] == b["mode"] == "select",
            "Expected matched selections",
        )
        left, right = a["choice"], b["choice"]
        diffs = [value(r, right) - value(r, left) for r in reviews]
        rows.append(
            dict(
                change=int(left != right),
                gain=mean(diffs),
                opposed=int(min(diffs) < 0 < max(diffs)),
                loss_a=favorite - mean(value(r, left) for r in reviews),
                loss_b=favorite - mean(value(r, right) for r in reviews),
                risk=int(mean(diffs) <= -1),
                prices=diffs,
            )
        )
    return rows
