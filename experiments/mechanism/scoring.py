"""Audit frozen native records, then score predictions and counterfactual payoffs."""

import json
import math
from collections import defaultdict
from statistics import mean

from experiments.ordered_measure import ARMS, PHASES, bank, blocks, check, labels, score
from experiments.ordered_study.files import read
from rl.measurement import digest


def count_distribution(words, maximum):
    bins = [x.split(":") for x in words]
    check(
        [int(x[0]) for x in bins] == list(range(maximum + 1)),
        "Count support",
    )
    p = [float(x[1]) for x in bins]
    check(
        all(0 <= v <= 1 + 1e-10 for v in p) and math.isclose(sum(p), 1, abs_tol=1e-9),
        "Invalid count forecast",
    )
    return p


def count_score(words, truth, maximum):
    check(0 <= truth <= maximum, "Count support")
    p = count_distribution(words, maximum)
    cdf = 0
    loss = 0
    for i, probability in enumerate(p[:-1]):
        cdf += probability
        loss += (cdf - int(i >= truth)) ** 2
    return dict(rps=loss, error=sum(i * v for i, v in enumerate(p)) - truth)


def predictions(c, pred, truth):
    aux = [x[1:] for x in pred if x[0] == "forecast"]
    forecast = bank(c, [x for x in pred if x[0] != "forecast"], 128)
    actual = labels(c, [x for x in truth if x[0] not in ("view", "facts")])
    views = [x[1:] for x in truth if x[0] == "view"]
    check(len(views) == 1, "Missing public view")
    actor, phase, contract, played, groups = views[0]
    check(
        (
            int(actor),
            PHASES[phase],
            contract.replace("_", " "),
            int(played),
            int(groups),
            actual["voids"],
        )
        == (
            c["actor"],
            c["phase"],
            c["contract"],
            c["played"],
            c["groups"],
            c["voids"],
        ),
        "Label view mismatch",
    )
    stats = score(c, forecast, actual)
    facts = {}
    for row in truth:
        if row[0] == "facts":
            _, seat, t, h = row
            check(int(seat) not in facts, "Duplicate hand label")
            facts[int(seat)] = {"T": int(t), "H": int(h)}
    others = set(range(4)) - {c["actor"]}
    check(
        set(facts) == set(range(4))
        and sum(f["T"] for f in facts.values()) == 13
        and sum(f["H"] for f in facts.values()) == 40,
        "Invalid native hand labels",
    )
    count = {}
    for arm, seat, key, *values in aux:
        index = (arm, int(seat), key)
        check(
            index not in count
            and arm in ARMS
            and key in ("T", "H")
            and int(seat) in others,
            "Invalid count forecast",
        )
        count[index] = count_score(
            values, facts[int(seat)][key], 13 if key == "T" else 37
        )
    check(len(count) == 18, "Incomplete count forecasts")
    for arm in ARMS:
        for key in ("T", "H"):
            stats[arm][key] = mean(count[arm, p, key]["rps"] for p in others)
        stats[arm].pop("bins", None)
        if "observer" in stats:
            partner = int(
                actual["partner"] if stats["observer"] == "asker" else actual["primary"]
            )
            check(partner in others, "Missing partner label")
            stats[arm]["original_partner_T"] = count[arm, partner, "T"]["error"]
    return stats, actual, facts, aux


def sensitivity(records):
    """Transfer independent first-stream choices across compatible hidden completions."""
    rows = {(r["alternate"], r["rep"]): r for r in records}
    check(
        len(records) == 4 and set(rows) == {(j, k) for j in range(2) for k in range(2)},
        "Missing sensitivity",
    )
    reps = records[0]["reps"]
    check(all(r["reps"] == reps for r in records), "Changed sensitivity groups")

    def representative(j, k):
        return reps[str(rows[j, k]["choice"])]

    gains = []
    for (j, k), x in rows.items():
        price = rows[j, 1 - k]["values"]
        own = str(x["choice"])
        other = str(rows[1 - j, k]["choice"])
        gains.append(price[own] - price[other])
    changed = mean(int(representative(0, k) != representative(1, k)) for k in range(2))
    noise = mean(int(representative(j, 0) != representative(j, 1)) for j in range(2))
    return dict(
        transfer=mean(gains),
        changed=changed,
        noise=noise,
        sensitive=changed > 0 and mean(gains) > 0,
    )


def payoff(choices, settlements):
    check(
        len(settlements) == 2 and {r["rep"] for r in settlements} == {0, 1},
        "Missing settlement",
    )
    c = {(r["rep"], r["arm"]): r for r in choices}
    check(
        len(choices) == 4 and set(c) == {(k, a) for k in range(2) for a in "AB"},
        "Missing choices",
    )
    values = [s["values"] for s in settlements]
    reps = settlements[0]["reps"]
    check(settlements[1]["reps"] == reps, "Changed representative map")
    gains = []
    flips = []
    for rep in range(2):
        a, b = [str(c[rep, arm]["choice"]) for arm in "AB"]
        flips.append(int(reps[a] != reps[b]))
        gains.append(mean(v[b] - v[a] for v in values))
    work = {arm: sum(c[k, arm]["visits"] for k in range(2)) for arm in "AB"}
    data = dict(
        gain=mean(gains),
        worst=min(gains),
        flips=mean(flips),
        va=work["A"],
        vb=work["B"],
        ratio=work["B"] / work["A"] if min(work.values()) else None,
        gains=gains,
        pricing=sum(c[k, "B"]["pricing"] for k in range(2)),
        sweeps=mean(c[k, "B"]["n"] for k in range(2)),
    )
    for arm in "AB":
        data["repeat_" + arm] = int(
            reps[str(c[0, arm]["choice"])] != reps[str(c[1, arm]["choice"])]
        )
    return data


def grouped(root, file):
    out = defaultdict(list)
    for row in read(root / (file + ".jsonl")):
        out[row["id"]].append(row)
    return out


def evaluate(root):
    complete = json.loads((root / "complete.json").read_text())
    check(
        all(digest(root / name) == sha for name, sha in complete["files"].items()),
        "Output changed",
    )
    cases = read(root / "panel.jsonl")
    matchable = {v["id"]: v["matchable"] for v in read(root / "allocation.jsonl")}
    tags = grouped(root, "alternatives")
    settlements = grouped(root, "settlement")
    decisions = grouped(root, "committed")
    keys = {c["id"] for c in cases}
    check(
        len(keys) == len(cases)
        and keys == tags.keys() == settlements.keys() == decisions.keys(),
        "Mismatched panels",
    )
    path = root / "forecast/bank.out"
    with path.open() as p, (root / "truth/labels.out").open() as t:
        for c, pred, truth in zip(cases, blocks(p), blocks(t), strict=True):
            i = c["id"]
            sensitivity_result = sensitivity(tags[i])
            scores, public, facts, forecasts = predictions(c, pred, truth)
            outcome = payoff(decisions[i], settlements[i])
            # Use canonical public identifiers only for matched-context checks.
            if not matchable[i]:
                outcome["ratio"] = None
            context = json.dumps(
                [
                    c["cluster"],
                    c["actor"],
                    c["phase"],
                    c["played"],
                    c["legal"],
                    c["contract"],
                    c["voids"],
                    public["known"],
                    public["feasible"],
                    public["primary"],
                    public["partner"],
                    public["turned"],
                    public["declaration"],
                    public["caller"],
                ],
                sort_keys=True,
            )
            yield dict(
                **c,
                context=context,
                facts=facts,
                count_forecasts=forecasts,
                sensitivity=sensitivity_result,
                scores=scores,
                outcome=outcome,
                choices=decisions[i],
                values=[s["values"] for s in settlements[i]],
            )
