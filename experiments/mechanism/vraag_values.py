"""One verified paired view. All accuracy losses are evaluated before averaging."""

import math
from itertools import combinations
from statistics import mean

from experiments.ordered_measure import check, score

from .scoring import count_metrics

ARMS = "AICBU"
CONTRASTS = ("CA", "CI", "CB", "CU", "IA")
PAIRS = tuple(combinations(range(4), 2))
OWNER = ("variance", "loss", "fine", "coarse", "brier", "zero_rate")
STRENGTH = ("T", "H", "error_T", "error_H", "ess_fraction", "peak")


def variance(vectors):
    """Retain the six half squared distances and verify the centered identity."""
    check(
        len(vectors) == 4 and all(len(v) == 4 for v in vectors),
        "Four repeats and four absolute seats required",
    )
    distances = [
        sum((x - y) ** 2 for x, y in zip(vectors[i], vectors[j], strict=True)) / 2
        for i, j in PAIRS
    ]
    centered = 0.0
    for values in zip(*vectors, strict=True):
        avg = mean(values)
        centered += sum((x - avg) ** 2 for x in values) / 3
    check(
        math.isclose(mean(distances), centered, rel_tol=1e-10, abs_tol=1e-15),
        "Variance identity",
    )
    return distances


def evaluate(c, bank, label, facts):
    records = bank["records"]
    owners = {a: records[a][0][0] for a in ARMS}
    forecast = dict(
        keys=bank["keys"],
        work=bank["stats"],
        owners=owners,
        mass={a: records[a][1] for a in ARMS},
        events=[(p, b) for p, b, _ in c["events"]],
    )
    scored = score(c, forecast, label)
    result = {}
    for arm in ARMS:
        bins = records[arm][0][1]
        stat = scored[arm]
        values = dict(ess_fraction=stat["ess"] / scored["n"], peak=stat["peak"])
        for name in ("T", "H"):
            by_seat = [
                count_metrics(bins[p, name], facts[p][name])
                for p in range(4)
                if p != c["actor"]
            ]
            values[name] = mean(x["rps"] for x in by_seat)
            values["error_" + name] = mean(x["error"] for x in by_seat)
        zeros = []
        if scored["cards"]:
            values.update(
                loss=-stat["log"],
                fine=-stat["fine"],
                coarse=-stat["coarse"],
                brier=stat["brier"],
                zero_rate=stat["zeros"] / scored["cards"],
            )
            zeros = [
                k
                for k, p in label["truth"].items()
                if label["feasible"][k].bit_count() > 1 and owners[arm][k][p] == 0
            ]
            check(len(zeros) == stat["zeros"], "True zero count")
        result[arm] = dict(
            values=values,
            zeros=zeros,
            bins=stat.get("bins", [[0, 0.0, 0] for _ in range(10)]),
        )
    return dict(arms=result, unique=scored["unique"], stats=dict(bank["stats"]))


def tags(c, label, eligible, stats):
    prefix = c["prefix"]
    kinds = [
        "all",
        "target" if eligible else "no_target",
        "exposed" if stats["non_ties"] else "unexposed",
    ]
    if sum(s != c["actor"] for s, _, _ in c["events"]) == 1:
        kinds.append("single")
    if any(s == c["actor"] for s, _, _ in c["events"]):
        kinds.append("reopened")
    if label["declaration"] != "-":
        kinds.append(label["declaration"])
    for arm in "IC":
        if stats[arm + "_flips"]:
            kinds.append(arm + "_flipped")
    if 53 in prefix:
        responses = prefix[prefix.index(53) + 1 :]
        if 52 in responses:
            kinds.append("pass_after_ask")
        if 54 in responses:
            kinds.append("joined")
        if any(b > 54 for b in responses):
            kinds.append("displaced_join" if 54 in responses else "displaced_ask")
    if eligible:
        chosen = next(b for s, b, menu in c["events"] if s != c["actor"] and 54 in menu)
        kinds.append({52: "target_pass", 54: "target_join"}.get(chosen, "target_raise"))
    return kinds


def view(c, banks, label, facts):
    check(
        len(banks) == 4 and len({b["eligible"] for b in banks}) == 1, "Repeat coverage"
    )
    scored = [evaluate(c, b, label, facts) for b in banks]
    counts = [k for k, m in label["feasible"].items() if m.bit_count() > 1]
    result = {}
    for arm in ARMS:
        values = [r["arms"][arm]["values"] for r in scored]
        avg = {key: mean(r[key] for r in values) for key in values[0]}
        spread = {
            key: max(r[key] for r in values) - min(r[key] for r in values)
            for key in values[0]
        }
        pairs = []
        if counts:
            pairs = [
                variance([b["records"][arm][0][0][card] for b in banks])
                for card in counts
            ]
            avg["variance"] = mean(mean(row) for row in pairs)
            if arm == "U":
                check(avg["variance"] == 0, "U varies across repeats")
        result[arm] = dict(values=avg, range=spread, half_squared=pairs)
    eligible = banks[0]["eligible"]
    stats = {
        key: sum(b["stats"][key] for b in banks)
        for key in ("non_ties", "I_flips", "C_flips")
    }
    if not eligible:
        check(result["A"] == result["I"] == result["C"], "Changed untargeted view")
    diffs = {
        pair: {
            k: result[a]["values"][k] - result[b]["values"][k]
            for k in result[a]["values"]
        }
        for pair in CONTRASTS
        for a, b in [pair]
    }
    return dict(
        id=c["id"],
        cluster=c["cluster"],
        world=c["world"],
        generator=c["generator"],
        actor=c["actor"],
        prefix=c["prefix"],
        legal=c["legal"],
        choice=c["choice"],
        target=eligible,
        tags=tags(c, label, eligible, stats),
        cards=counts,
        feasible_predictions=sum(label["feasible"][k].bit_count() for k in counts),
        repeats=scored,
        arms=result,
        differences=diffs,
        **stats,
    )
