"""Score matched asker and responder observations under the prespecified design."""

import argparse
import json
from collections import defaultdict
from math import log
from pathlib import Path
from statistics import mean, stdev

import numpy as np

import strategy
from experiments.ordered_measure import check
from experiments.ordered_study.downside import downside
from experiments.ordered_study.files import lines, put, read, revision
from rl.measurement import digest

from .asker_checks import folders, views
from .asker_panel import screens, seal
from .asker_tables import tables
from .askers import openings, support
from .scoring import grouped, payoff


def id_key(c):
    return c["cluster"], c["world"]


def interval(rows, func):
    return downside((r["cluster"], func(r)) for r in rows)


def strata(rows):
    by = defaultdict(list)
    for r in rows:
        by[tuple(r["prefix"]), tuple(r["legal"])].append(r)
    return by


def ranks(rows, keys, *, seed=20261229):
    """Average comparisons inside ordered pairs of distinct original hands."""
    clusters = sorted({r["cluster"] for r in rows})
    n = len(clusters)
    counts = np.zeros((n, n))
    wins = np.zeros((len(keys), n, n))
    for group in strata(rows).values():
        for yes in group:
            if not yes["joined"]:
                continue
            i = clusters.index(yes["cluster"])
            for no in group:
                j = clusters.index(no["cluster"])
                if i == j or no["joined"]:
                    continue
                counts[i, j] += 1
                for a, key in enumerate(keys):
                    wins[a, i, j] += (yes[key] > no[key]) + 0.5 * (yes[key] == no[key])
    i, j = np.nonzero(counts)
    if not len(i):
        return None
    rates = wins[:, i, j] / counts[i, j]
    # Resample whole hands. Repeated copies of the same original are never opponents.
    rng = np.random.default_rng(seed)

    def weighted(w):
        freq = w[:, i] * w[:, j]
        valid = freq.sum(axis=1) > 0
        return freq[valid] @ rates.T / freq[valid].sum(axis=1)[:, None]

    draws = np.concatenate(
        [weighted(rng.multinomial(n, [1 / n] * n, 500)) for _ in range(20)]
    )
    loo = weighted(1 - np.eye(n))
    return dict(
        pairs=len(i),
        comparisons=int(counts.sum()),
        clusters=len(set(i) | set(j)),
        rates=rates.mean(axis=1).tolist(),
        valid=len(draws),
        ci=np.quantile(draws, [0.025, 0.975], axis=0).tolist() if len(draws) else None,
        omit=[loo.min(axis=0).tolist(), loo.max(axis=0).tolist()] if len(loo) else None,
    )


def discrimination(rows):
    result = ranks(rows, ("p", "margin"))
    if result:
        result["probability_margin"] = result.pop("rates")
    return result


def probability_scores(rows):
    if not rows:
        return None
    menus = []
    for (prefix, legal), group in strata(rows).items():
        menus.append(
            dict(
                prefix=prefix,
                legal=legal,
                n=len(group),
                joins=sum(r["joined"] for r in group),
                hands=len({r["cluster"] for r in group}),
                rate=interval(group, lambda r: r["joined"]),
                prediction=interval(group, lambda r: r["p"]),
            )
        )
        for r in group:
            others = [g["joined"] for g in group if g["cluster"] != r["cluster"]]
            r["base"] = (sum(others) + 0.5) / (len(others) + 1)
            r["unsupported"] = not others

    def loss(r, p):
        y = r["joined"]
        return log(p if y else 1 - p), (p - y) ** 2

    for r in rows:
        for key in ("p", "base"):
            r[key + "_log"], r[key + "_brier"] = loss(r, r[key])
        r["single_log"], r["single_brier"] = [
            mean(x) for x in zip(*(loss(r, p) for p in r["ps"]), strict=True)
        ]
        r["log_delta"] = r["p_log"] - r["base_log"]
        r["brier_delta"] = r["p_brier"] - r["base_brier"]
        r["p_sd"] = stdev(r["ps"])
    names = (
        "p",
        "joined",
        "p_sd",
        "single_log",
        "single_brier",
        "p_log",
        "p_brier",
        "base_log",
        "base_brier",
        "log_delta",
        "brier_delta",
    )
    return dict(
        n=len(rows),
        menus=menus,
        unsupported=sum(r["unsupported"] for r in rows),
        **{k: interval(rows, lambda r: r[k]) for k in names},
    )


def calibration(rows):
    scores = probability_scores(rows)
    if scores:
        for r in rows:
            r["margin_sd"] = stdev(r["ms"])
        scores.update(
            rank=discrimination(rows),
            margin_sd=interval(rows, lambda r: r["margin_sd"]),
        )
    return scores


def actual(games, source):
    joined = strategy.require_native().contract_info("Vraag + meegaan")
    out = {}
    for i, (g, line) in enumerate(zip(games, source.splitlines(), strict=True)):
        tag, k, kind, *fields = line.split()
        check((tag, int(k)) == ("actual", i), "Unmatched settlement")
        contract = g["contract"].replace("_", " ")
        if contract != joined["contract"]:
            check(kind == "other" and not fields, "Unexpected standing pair")
            continue
        asker, partner, *won = map(int, fields)
        check(
            kind == "joined"
            and asker == g["observer"]
            and len(won) == 4
            and sum(won) == 13,
            "Invalid partner record",
        )
        settlement = strategy.score_game(
            contract, joined["target"], won, asker, partner
        )
        out[id_key(g)] = dict(
            asker=asker,
            volunteer=partner,
            won=won,
            made=int(settlement["score_changes"][asker] > 0),
        )
    return out


def role_errors(row, label):
    values = dict(made=label["made"])
    for role in ("asker", "volunteer"):
        values[role] = label["won"][label[role]]
    for arm in "AB":
        pair = [d[arm] for d in row["forecasts"]]
        p = mean(d["p"] for d in pair)
        s = dict(
            p=p,
            brier=(p - values["made"]) ** 2,
            ess=mean(d["ess"] for d in pair),
            visits=sum(d["visits"] for d in pair),
        )
        for role in ("asker", "volunteer"):
            seat = label[role]
            check(all(d[role] == seat for d in pair), "Role mismatch")
            probs = [
                mean(v) for v in zip(*(d["hist"][seat] for d in pair), strict=True)
            ]
            expected = sum(i * v for i, v in enumerate(probs))
            s[role] = expected
            s[role + "_bias"] = expected - values[role]
            s[role + "_mae"] = abs(expected - values[role])
            s[role + "_rps"] = float(
                sum(
                    (v - int(values[role] <= i)) ** 2
                    for i, v in enumerate(np.cumsum(probs)[:-1])
                )
            )
        values[arm] = s
    return dict(id=row["id"], cluster=row["cluster"], stages=row["stages"], **values)


def tricks(rows):
    if not rows:
        return None
    result = dict(n=len(rows))
    for k in ("asker", "volunteer", "made"):
        result[k] = interval(rows, lambda r: r[k])
    for arm in ("A", "B", "delta"):
        result[arm] = {
            k: interval(
                rows, lambda r: r["B"][k] - r["A"][k] if arm == "delta" else r[arm][k]
            )
            for k in rows[0]["A"]
        }
    return result


def value(rows):
    if not rows:
        return None
    within = [
        r
        for r in rows
        if r["ratio"] is not None and abs(r["ratio"] - 1) <= 0.05 + 1e-10
    ]
    return dict(
        n=len(rows),
        points=interval(rows, lambda r: r["gain"]),
        change=interval(rows, lambda r: r["flips"]),
        matched=len(within),
        matched_points=interval(within, lambda r: r["gain"]),
        no_ratio=sum(r["ratio"] is None for r in rows),
        work={k: sum(r[k] for r in rows) for k in ("va", "vb", "pricing")},
        sweeps=interval(rows, lambda r: r["sweeps"]),
        worst=min((r["worst"], r["id"]) for r in rows),
        best=max((max(r["gains"]), r["id"]) for r in rows),
    )


def collect(root):
    games, offers, roles, choices = [], [], [], []
    for folder in folders(root):
        dest = root / ("evaluation-" + folder.name)
        marker = json.loads((dest / "complete.json").read_text())
        check(
            marker["source"] == digest(folder / "sealed.json")
            and marker["files"] == seal(dest),
            "Mismatched evaluation",
        )
        batch = read(folder / "games.jsonl")
        games.extend(batch)
        text = (dest / "actual/joined_settlement.out").read_text()
        labels = actual(batch, text)
        for tag, r in views(folder):
            if tag == "offers":
                offers.append(r)
            else:
                roles.append(role_errors(r, labels[id_key(r)]))
        cases = read(folder / "panel.jsonl")
        if not cases:
            continue
        prices = grouped(dest, "settlement")
        actions = grouped(folder, "committed")
        valid = {r["id"]: r["matchable"] for r in read(folder / "allocation.jsonl")}
        check(
            {c["id"] for c in cases} == prices.keys() == actions.keys() == valid.keys(),
            "Incomplete prices",
        )
        for c in cases:
            key = c["id"]
            r = payoff(actions[key], prices[key])
            if not valid[key]:
                r["ratio"] = None
            choices.append(
                dict(id=key, cluster=c["cluster"], joined=id_key(c) in labels, **r)
            )
    check(
        sum("turn" in r["stages"] for r in roles) == support(games)["standing"],
        "Missing partnership",
    )
    return games, offers, roles, choices


def report(root, output):
    games, offers, roles, choices = collect(root)
    summary = support(games)
    summary["screened"] = len((root / "screen/teacher.in").read_text().splitlines())
    selected, screen_visits = openings(
        (root / "screen/teacher.out").read_text(), screens()
    )
    summary["qualified"] = len(selected)
    summary["screen_visits"] = screen_visits
    summary["hands"] = len({g["cluster"] for g in games})
    summary["rates"] = {
        k: interval(games, lambda g: int(g["contract"] == k)) for k in summary["exits"]
    }
    summary["calibration"] = calibration(offers)
    summary["by_turn"] = {
        str(turn): calibration([r for r in offers if r["turn"] == turn])
        for turn in sorted({r["turn"] for r in offers})
    }
    summary["first"] = tricks([r for r in roles if "first" in r["stages"]])
    summary["forced"] = tricks([r for r in roles if r["stages"] == ["turn"]])
    summary["turn"] = tricks([r for r in roles if "turn" in r["stages"]])
    summary["decisions"] = {
        name: value([r for r in choices if r["joined"] == flag])
        for name, flag in (("standing", True), ("other", False))
    }
    summary["identity"] = dict(
        probe=json.loads((root / "probe.json").read_text()),
        revision=revision(),
        scoring=digest(strategy.require_native().__file__),
    )
    output.mkdir()
    for name, data in (("offers", offers), ("roles", roles), ("choices", choices)):
        lines(output / (name + ".jsonl"), data)
    put(output / "summary.json", summary)
    (output / "report.md").write_text(tables(summary))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    report(args.root, args.output)
