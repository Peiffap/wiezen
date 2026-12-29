"""Reconcile and summarize paired development probes on sealed settlement prices."""

import argparse
import json
from itertools import combinations
from pathlib import Path
from statistics import mean, stdev

from experiments.ordered_decisions import decision
from experiments.ordered_measure import bank, blocks, check, estimate
from experiments.ordered_study.assessment import original
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest

from .scoring import grouped, predictions
from .streams import SHA, SOURCE, TESTS, panel, request, verify_bank


def archive(study, tail, cases):
    truth = {}
    prices = {}
    for i in range(4):
        folder = study / f"assessment-0{i}"
        hashes = json.loads((folder / "complete.json").read_text())["files"]
        for name in ("settlement.jsonl", "truth/labels.out"):
            check(digest(folder / name) == hashes[name], "Changed prices or labels")
        with (folder / "truth/labels.out").open() as f:
            for c, label in zip(read(folder / "panel.jsonl"), blocks(f), strict=True):
                truth[c["id"]] = label
        for key, pair in grouped(folder, "settlement").items():
            check(
                len(pair) == 2 and {p["rep"] for p in pair} == {0, 1}, "Missing price"
            )
            prices[key] = [{int(a): v for a, v in p["values"].items()} for p in pair]
    c = cases[-1]
    pin = json.loads((tail / "probe.json").read_text())
    pair = []
    for src, b in original(tail, pin).items():
        if " B review " in src:
            check(
                src.startswith(f"{c['seed']} 53,55 paired 512 "), "Wrong tail reviewer"
            )
            r = decision(c, b, "B", "review", 512)
            pair.append({a: v[0]["value"] for a, v in r["actions"].items()})
    check(len(pair) == 2, "Missing stress reviews")
    prices[c["id"]] = pair
    return truth, prices


def load_pair(root, name, requests):
    for j, test in enumerate(TESTS):
        folder = root / f"{name}-{j}"
        meta = json.loads((folder / "bank.manifest").read_text())
        done = json.loads((folder / "bank.done").read_text())
        check(
            meta["cmd"][1:3] == ["--exact", test]
            and meta["binary"]["sha"] == SHA
            and meta["binary"]["revision"] == SOURCE
            and meta["source"] == digest(folder / "bank.in")
            and (folder / "bank.in").read_text().splitlines() == requests
            and digest(folder / "bank.out") == done["output"],
            "Probe identity or input mismatch",
        )
        with (folder / "bank.out").open() as f:
            yield list(blocks(f))


def forecast(c, raw, label):
    weights = bank(c, [r for r in raw if r[0] != "forecast"], 128)["weights"]["B"]
    if label is None:
        return {}, weights
    s = predictions(c, raw, label)[0]["B"]
    return {
        k: s[k]
        for k in ("ess", "peak", "zeros", "log", "fine", "coarse", "brier", "T", "H")
        if k in s
    }, weights


def spread(values):
    return mean(a != b for a, b in combinations(values, 2))


def fixed_options(menu, decisions, prices):
    # Last two distinct representatives in native order, irrespective of winners.
    left, right = menu[-2:]
    ref = mean(p[left] - p[right] for p in prices)
    out = {}
    for stage, name in ((0, "initial"), (1, "confirm")):
        values = []
        estimates = []
        counts = set()
        for d in decisions:
            x, y = [d["actions"][a].get(stage) for a in (left, right)]
            if not x or not y or x["n"] != y["n"]:
                break
            estimates.append([x["value"], y["value"]])
            values.append(x["value"] - y["value"])
            counts.add(x["n"])
        if len(values) == 6 and len(counts) == 1:
            out[name] = dict(
                n=counts.pop(),
                pair=[left, right],
                reference=ref,
                gaps=values,
                estimates=estimates,
            )
    return out


def analyze(c, s, raw, choices, label, prices):
    for a, b in zip(raw[:3], raw[3:], strict=True):
        verify_bank(a, b)
    for a in raw[1:3]:
        verify_bank(raw[0], a, same_seed=False)
    d = [decision(c, b, "B", "select", 96) for b in choices]
    reps = {a: p[0]["rep"] for a, p in d[0]["actions"].items()}
    check(
        all({a: p[0]["rep"] for a, p in x["actions"].items()} == reps for x in d),
        "Groups changed",
    )
    menu = [a for a, r in reps.items() if a == r]
    fixed = fixed_options(menu, d, prices)
    costs = []
    arms = []
    for start in (0, 3):
        sims = d[start : start + 3]
        metrics, weights = zip(
            *(forecast(c, b, label) for b in raw[start : start + 3]), strict=True
        )
        tv = mean(
            sum(abs(x - y) for x, y in zip(a, b, strict=True)) / 2
            for a, b in combinations(weights, 2)
        )
        options = [reps[x["choice"]] for x in sims]
        totals = [x["visits"] for x in sims]
        costs.append(totals)
        measures = {k: mean(w[k] for w in metrics) for k in metrics[0]}
        if "log" in measures:
            measures["log_sd"] = stdev(w["log"] for w in metrics)
        measures.update(
            tv=tv,
            repeat=spread(options),
            visits=mean(totals),
            pricing=mean(x["cost"]["outer"][-1] for x in sims),
            selected_ess=mean(
                x["actions"][x["choice"]][int(bool(x["confirmations"]))]["ess"]
                for x in sims
            ),
        )
        if all(x["confirmations"] for x in sims):
            measures["fresh_ess"] = measures["selected_ess"]
        for stage, p in fixed.items():
            gaps = p["gaps"][start : start + 3]
            measures[stage + "_sd"] = stdev(gaps)
            measures[stage + "_option_sd"] = mean(
                stdev(x) for x in zip(*p["estimates"][start : start + 3], strict=True)
            )
            measures[stage + "_mae"] = mean(abs(v - p["reference"]) for v in gaps)
            measures[stage + "_mean"] = mean(gaps)
        arms.append(
            dict(
                metrics=measures,
                options=options,
                visits=totals,
                forecast=metrics,
                selected_values=[d["value"] for d in sims],
            )
        )
    pairs = list(zip(*(x["options"] for x in arms), strict=True))
    gain = [mean(p[b] - p[a] for p in prices) for a, b in pairs]
    fit = [
        a > 0 and b > 0 and abs(b / a - 1) <= 0.05 + 1e-10
        for a, b in zip(*costs, strict=True)
    ]
    return dict(
        id=c["id"],
        cluster=c["cluster"],
        generator=c["generator"],
        stages=c["stages"],
        observation=c["observation"],
        stream=s,
        fixed=fixed,
        arms=arms,
        gain=gain,
        matched=fit,
        changes=[int(a != b) for a, b in pairs],
    )


def observations(root, study, tail):
    cases = panel(study, tail)
    design = json.loads((root / "design.json").read_text())
    complete = json.loads((root / "complete.json").read_text())
    check(
        complete["design"] == digest(root / "design.json")
        and design["panel"] == digest(root / "cases.jsonl")
        and read(root / "cases.jsonl") == cases
        and digest(root / "probe") == SHA,
        "Wrong study",
    )
    truth, prices = archive(study, tail, cases)
    for i in range(0, len(cases), 8):
        batch = cases[i : i + 8]
        jobs = [(c, s, r) for c in batch for s in range(2) for r in range(3)]
        data = []
        for kind, is_bank in (("forecast", True), ("selection", False)):
            data.append(
                list(
                    load_pair(
                        root, kind + str(i), [request(*job, is_bank) for job in jobs]
                    )
                )
            )
        check(all(len(x) == len(jobs) for p in data for x in p), "Partial study")
        for j in range(0, len(jobs), 3):
            c, s, _ = jobs[j]
            raw, choices = [a[j : j + 3] + b[j : j + 3] for a, b in data]
            yield analyze(c, s, raw, choices, truth.get(c["id"]), prices[c["id"]])


def summarize(rows):
    def effect(name, selected):
        pairs = [
            (r["cluster"], [x["metrics"][name] for x in r["arms"]])
            for r in selected
            if all(name in x["metrics"] for x in r["arms"])
        ]
        return dict(
            streams=len(pairs),
            result=estimate((k, [a, b, b - a]) for k, (a, b) in pairs),
        )

    metrics = sorted({key for r in rows for a in r["arms"] for key in a["metrics"]})
    values = [
        (r["cluster"], v, fit)
        for r in rows
        for v, fit in zip(r["gain"], r["matched"], strict=True)
    ]
    return dict(
        views=len({r["id"] for r in rows}),
        observations=len({r["observation"] for r in rows}),
        total=[sum(sum(r["arms"][j]["visits"]) for r in rows) for j in (0, 1)],
        history=[
            sum(round(3 * r["arms"][j]["metrics"]["pricing"]) for r in rows)
            for j in (0, 1)
        ],
        repeats=len(values),
        matched=sum(f for _, _, f in values),
        changes=sum(sum(r["changes"]) for r in rows),
        gain=estimate((k, v) for k, v, _ in values),
        comparable=estimate((k, v) for k, v, f in values if f),
        worst=min(
            (v, r["id"], r["stream"], i) for r in rows for i, v in enumerate(r["gain"])
        ),
        best=max(
            (v, r["id"], r["stream"], i) for r in rows for i, v in enumerate(r["gain"])
        ),
        effects={name: effect(name, rows) for name in metrics},
    )


def report(root, study, tail, output):
    rows = list(observations(root, study, tail))
    ordinary = [r for r in rows if r["generator"] != "tail"]
    check(len(rows) == 66 and len(ordinary) == 64, "Incomplete panel")
    groups = {"all": ordinary}
    for stage in ("later", "first", "void", "tail"):
        groups[stage] = [r for r in rows if stage in r["stages"]]
    for k in sorted({r["cluster"] for r in ordinary}):
        groups[str(k)] = [r for r in ordinary if r["cluster"] == k]
    for g in ("strong", "shallow"):
        groups[g] = [r for r in ordinary if r["generator"] == g]
    result = {name: summarize(group) for name, group in groups.items() if group}
    result["overlap"] = len(
        {r["id"] for r in ordinary if {"first", "void"} <= set(r["stages"])}
    )
    output.mkdir()
    lines(output / "cases.jsonl", rows)
    put(output / "summary.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "study", "tail", "output"):
        p.add_argument(key, type=Path)
    report(**vars(p.parse_args()))
