"""Owner losses on the same proposed deals, computed only after both seals."""

from collections import Counter
from statistics import fmean

from experiments.ordered_measure import check, estimate, score

from . import lead_checks as checks
from .lead_streams import key

ARMS = ("B", "S", "R")
FLOORS = ("log", "fine", "coarse")


def uncertain(label):
    return {c for c, m in label["feasible"].items() if m.bit_count() > 1}


def losses(view, bank, label, common=None):
    stats = score(view, bank, label, restrict_to=common)
    if not stats["cards"]:
        return None
    # ordered_measure.score returns log probabilities. Loss reverses the sign.
    result = {
        arm: {k: -stats[arm][k] for k in FLOORS} | dict(zeros=stats[arm]["zeros"])
        for arm in ARMS
    }
    for arm in ("S", "R"):
        result[arm + "-B"] = {k: result[arm][k] - result["B"][k] for k in FLOORS}
    return result


def detail(view, keys, lines, actual, common):
    cost, bank = checks.parse_bank(view, keys, lines)
    truth = actual["label"]
    check(uncertain(truth) >= common, "Invalid common support")
    if cost["fallback"] or view["forced"]:
        for arm in ("R", "S"):
            check(
                bank["owners"][arm] == bank["owners"]["B"]
                and bank["mass"][arm] == bank["mass"]["B"],
                "Changed constant-factor forecast",
            )
    effort = {}
    for arm in ARMS:
        ess = bank["mass"][arm][4]
        visits = cost["bid"] + (0 if arm == "B" else cost["lead"])
        effort[arm] = dict(
            ess=ess,
            peak=bank["mass"][arm][3],
            visits=visits,
            per_effective=visits / ess,
        )
    votes = bank["proposals"]
    return dict(
        full=losses(view, bank, truth),
        common=losses(view, bank, truth, common),
        cost=cost,
        effort=effort,
        misses_mass=sum(
            w
            for w, row in zip(bank["weights"]["B"], votes, strict=True)
            if row[6] == "0"
        ),
        hits=sum(row[6] == "1" for row in votes),
        singletons=sum(row[5] == "1" for row in votes),
        sizes=dict(Counter(row[4] for row in votes)),
    )


def unpack(root, views, actual):
    check(len(views) == len(actual) and len(views) % 2 == 0, "Incomplete labeled pairs")
    rows = []
    for i in range(0, len(views), 2):
        cards = [uncertain(a["label"]) for a in actual[i : i + 2]]
        common = cards[0] & cards[1]
        pair = views[i]
        pre = dict(pair, prefix=pair["prefix"][:-1])
        banks = list(checks.jobs([pre]))
        for j, branch in enumerate(checks.BRANCHES):
            view = views[i + j]
            a = actual[i + j]
            draws = []
            for name, expected, keys, _ in banks[j::2]:
                check(view == expected, "Branch mismatch")
                lines = (root / name / "lead_bank.out").read_text().splitlines()
                draws.append(detail(view, keys, lines, a, common))
            rows.append(
                dict(
                    deal=view["cluster"],
                    branch=branch,
                    contract=view["contract"],
                    card=view["prefix"][-1],
                    observation=view["observation"],
                    coincident=view["teacher"] == view["uniform"],
                    forced=bool(view["forced"]),
                    groups=a["groups"],
                    size=a["size"],
                    cards=len(cards[j]),
                    common_cards=len(common),
                    banks=draws,
                )
            )
    return rows


def contrast(pairs):
    """Pairs already have one mean per deal. Preserve all exact zeroes."""
    if not pairs:
        return None
    result = estimate(pairs, bootstrap_seed=key(10, 0))
    n = result["n"]
    check(n == len(pairs), "Duplicate deal")
    mean = result["mean"]
    values = [v for _, v in pairs]
    omit = [(n * mean - v) / (n - 1) for v in values] if n > 1 else []
    return dict(
        result,
        leave_one_out=[min(omit), max(omit)] if omit else None,
        better=sum(v < 0 for v in values),
        same=values.count(0),
        worse=sum(v > 0 for v in values),
        worst=sorted(
            (dict(deal=i, loss=v) for i, v in pairs if v > 0), key=lambda d: -d["loss"]
        )[:5],
    )


def differences(rows, which="full", arm="S", floor="log", supported=False):
    out = []
    for row in rows:
        values = [
            bank[which][arm + "-B"][floor]
            for bank in row["banks"]
            if bank[which] and not (supported and bank["cost"]["fallback"])
        ]
        if values:
            out.append((row["deal"], fmean(values)))
    return out


def population(rows, which):
    scoreable = [r for r in rows if r["banks"][0][which] is not None]
    result = dict(deals=len(rows), empty=len(rows) - len(scoreable))
    if not scoreable:
        return result
    banks = [b for row in scoreable for b in row["banks"]]
    result["arms"] = {
        a: dict(
            loss=fmean(b[which][a]["log"] for b in banks),
            true_owner_zeros=sum(b[which][a]["zeros"] for b in banks),
            repeat_gap=fmean(
                abs(r["banks"][0][which][a]["log"] - r["banks"][1][which][a]["log"])
                for r in scoreable
            ),
        )
        for a in ARMS
    }
    result["smooth_minus_bids"] = {
        k: contrast(differences(rows, which, "S", k)) for k in FLOORS
    }
    result["raw_minus_bids"] = contrast(differences(rows, which, "R"))
    result["raw_supported_only"] = contrast(
        differences(rows, which, "R", supported=True)
    )
    result["repeat_contrasts"] = [
        fmean(r["banks"][j][which]["S-B"]["log"] for r in scoreable) for j in (0, 1)
    ]
    return result


def support(rows):
    banks = [b for r in rows for b in r["banks"]]
    if not banks:
        return dict(deals=0, banks=0)
    return dict(
        deals=len(rows),
        banks=len(banks),
        all_zero=sum(b["cost"]["fallback"] for b in banks),
        hits=sum(b["hits"] for b in banks),
        singletons=sum(b["singletons"] for b in banks),
        sizes=dict(sum((Counter(b["sizes"]) for b in banks), Counter())),
        mean_miss_mass=fmean(b["misses_mass"] for b in banks),
        actual_sizes=dict(Counter(r["size"] for r in rows)),
        actual_groups=dict(Counter(r["groups"] for r in rows)),
        effort={
            a: {
                k: fmean(b["effort"][a][k] for b in banks)
                for k in ("ess", "peak", "visits", "per_effective")
            }
            for a in ARMS
        },
    )


def summarize(rows, collection):
    check(
        len(rows) == collection["pairs"]
        and sum(b["cost"]["visits"] for r in rows for b in r["banks"])
        <= collection["visits"],
        "Mismatched costs",
    )
    results = dict(collection=collection)
    common = {}
    for branch in checks.BRANCHES:
        all_rows = [r for r in rows if r["branch"] == branch]
        voluntary = [r for r in all_rows if not r["forced"]]
        forced = [r for r in all_rows if r["forced"]]
        singleton = [r for r in voluntary if r["groups"] == 1]
        common[branch] = dict(differences(voluntary, "common"))
        results[branch] = dict(
            full=population(voluntary, "full"),
            common=population(voluntary, "common"),
            support=support(voluntary),
            forced=support(forced),
            single_group=population(singleton, "full"),
            coincident=sum(r["coincident"] for r in voluntary),
        )
    t, u = common.values()
    check(t.keys() == u.keys(), "Unpaired common cards")
    results["teacher_minus_uniform_common"] = contrast(
        [(i, x - u[i]) for i, x in t.items()]
    )
    return results
