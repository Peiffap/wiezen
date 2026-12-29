"""Descriptive comparisons on sealed predictions. One vote per opening hand."""

from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean

import numpy as np

from experiments.ordered_measure import blocks, check

from . import responder as study
from . import volunteer
from .asker_report import ranks, strata
from .responder_checks import ARMS, FIELDS, costs_by_arm
from .scoring import count_score

RESAMPLE = 0xDCFE << 48
EFFORTS = (4, 8)
JOIN = 54


def losses(choice, target):
    predicted = choice == JOIN
    observed = target == JOIN
    return dict(
        join=int(predicted != observed),
        false_join=int(predicted and not observed),
        miss=int(observed and not predicted),
        action=int(choice != target),
    )


def read_reply(c, rows, fact):
    reply, weights, _, _, *forecasts = rows
    choice = int(reply[3])
    actual = {
        tag: count_score(values, fact[0 if tag == "T" else 1], 13 if tag == "T" else 37)
        for _, _, seat, tag, *values in forecasts
        if int(seat) == c["asker"]
    }
    n = int(reply[1])
    return dict(
        choice=choice,
        margin=float(reply[4]),
        ess=float(reply[5]),
        max_share=max(map(float, weights[1:])) / n,
        T=actual["T"]["rps"],
        H=actual["H"]["rps"],
        T_bias=actual["T"]["error"],
        H_bias=actual["H"]["error"],
        **dict(zip(FIELDS, map(int, reply[6:]), strict=True)),
    )


def unpack(root, offers, facts):
    labels = [[c["choice"]] for c in offers]
    forecasts = [defaultdict(list) for _ in offers]
    for name, commands in study.requests(offers, study.ASSESS):
        if not name.startswith("replies"):
            predicted = volunteer.validate(
                offers,
                (root / name / "bank.out").read_text().splitlines(),
                name == "parity",
            )
            if name != "parity":
                for y, r in zip(labels, predicted, strict=True):
                    y.append(r["choice"])
            continue
        rows = (root / name / "replies.out").read_text().splitlines()
        costs_by_arm(offers, rows, commands)
        for c, out, b, fact in zip(
            offers, forecasts, blocks(rows[:-1]), facts, strict=True
        ):
            for i in range(2, len(b), 10):
                n, arm = b[i][1:3]
                out[n + "-" + arm].append(read_reply(c, b[i : i + 10], fact))
    counts = Counter()
    for c, y, out, f in zip(offers, labels, forecasts, facts, strict=True):
        check(
            len(y) == 4 and len(out) == 8 and all(len(v) == 3 for v in out.values()),
            "Missing repeat",
        )
        counts[c["cluster"]] += 1
        yield dict(
            cluster=c["cluster"],
            turn=c["turn"],
            order=counts[c["cluster"]],
            actor=c["actor"],
            asker=c["asker"],
            prefix=c["prefix"],
            legal=c["legal"],
            observation=c["observation"],
            labels=y,
            joined=y[0] == JOIN,
            T=f[0],
            H=f[1],
            forecasts=dict(out),
        )


def metrics(rows, n):
    """Average individual losses within offers before clustering."""
    records = []
    for row in rows:
        rec = {}
        labels = row["labels"]
        for key in ("join", "action"):
            rec["teacher_" + key] = mean(
                losses(a, b)[key] for a, b in combinations(labels, 2)
            )
            rec["repeat_teacher_" + key] = mean(
                losses(a, b)[key] for a, b in combinations(labels[1:], 2)
            )
        rec["observed"] = int(row["joined"])
        rec["repeat_observed"] = mean(int(y == JOIN) for y in labels[1:])
        for arm in ARMS:
            samples = row["forecasts"][f"{n}-{arm}"]
            values = {}
            for key in samples[0]:
                if key != "choice":
                    values[key] = mean(s[key] for s in samples)
            choices = [s["choice"] for s in samples]
            values["selected"] = mean(int(a == JOIN) for a in choices)
            values["seed_disagreement"] = mean(
                losses(a, b)["join"] for a, b in combinations(choices, 2)
            )
            values["ties"] = mean(int(s["margin"] == 0) for s in samples)
            for j, targets in (("", labels[:1]), ("repeat_", labels[1:])):
                comparisons = [losses(a, y) for a in choices for y in targets]
                for key in comparisons[0]:
                    values[j + key] = mean(v[key] for v in comparisons)
            for i, a in enumerate(choices):
                for j, y in enumerate(labels):
                    values[f"pair_{i}_{j}"] = losses(a, y)["join"]
            rec.update({arm + "." + k: v for k, v in values.items()})
        for control in ("base", "independent"):
            for key, value in list(rec.items()):
                if key.startswith("conditioned."):
                    field = key.split(".", 1)[1]
                    rec["delta_" + control + "." + field] = (
                        value - rec[control + "." + field]
                    )
        records.append(rec)
    return records


def intervals(rows, records, *, bootstrap=True):
    """Resample the same complete opener clusters jointly across columns."""
    if not rows:
        return None
    ids = sorted({r["cluster"] for r in rows})
    groups = defaultdict(list)
    keys = list(records[0])
    for row, values in zip(rows, records, strict=True):
        groups[row["cluster"]].append([values[k] for k in keys])
    x = np.array([np.mean(groups[i], axis=0) for i in ids])
    check(np.isfinite(x).all(), "Non-finite score")
    center = x.mean(axis=0)
    n = len(ids)
    result = {
        k: dict(mean=float(v), ci=None, omit=None)
        for k, v in zip(keys, center, strict=True)
    }
    if n > 1 and bootstrap:
        rng = np.random.default_rng(RESAMPLE)
        samples = np.concatenate(
            [rng.multinomial(n, [1 / n] * n, 500) @ x / n for _ in range(20)]
        )
        ci = np.quantile(samples, [0.025, 0.975], axis=0)
        omit = (x.sum(axis=0) - x) / (n - 1)
        for j, k in enumerate(keys):
            result[k].update(
                ci=ci[:, j].tolist(),
                omit=[float(omit[:, j].min()), float(omit[:, j].max())],
            )
    return dict(hands=n, offers=len(rows), scores=result)


def breakdown(rows, records, key):
    fields = ["observed", "repeat_observed", "teacher_join", "teacher_action"] + [
        arm + "." + field
        for arm in (*ARMS, "delta_base", "delta_independent")
        for field in (
            "join",
            "repeat_join",
            "false_join",
            "miss",
            "action",
            "T",
            "H",
            "margin",
            "ess",
            "max_share",
            "visits",
            "score_visits",
        )
    ]
    levels = sorted({r[key] for r in rows}) if key == "order" else range(4)
    output = {}
    for level in levels:
        which = [i for i, r in enumerate(rows) if r[key] == level]
        output[level] = intervals(
            [rows[i] for i in which],
            [{k: records[i][k] for k in fields} for i in which],
            bootstrap=False,
        )
    return output


def discrimination(rows, records):
    points = [
        dict(
            cluster=r["cluster"],
            prefix=r["prefix"],
            legal=r["legal"],
            joined=r["joined"],
            **{arm: values[arm + ".margin"] for arm in ARMS},
        )
        for r, values in zip(rows, records, strict=True)
    ]
    menus = []
    for (prefix, legal), group in strata(points).items():
        by_class = {}
        for joined in (False, True):
            subset = [r for r in group if r["joined"] == joined]
            by_class["joined" if joined else "not_joined"] = intervals(
                subset, [{arm: r[arm] for arm in ARMS} for r in subset], bootstrap=False
            )
        menus.append(dict(prefix=prefix, legal=legal, **by_class))
    return dict(arms=ARMS, rank=ranks(points, ARMS, seed=RESAMPLE), menus=menus)


def summarize(rows, n):
    records = metrics(rows, n)
    harms = []
    for c, r in zip(rows, records, strict=True):
        delta = r["delta_base.join"]
        if delta > 0 or r["delta_base.repeat_join"] > 0:
            harms.append(
                dict(
                    cluster=c["cluster"],
                    turn=c["turn"],
                    actor=c["actor"],
                    original=delta,
                    repeats=r["delta_base.repeat_join"],
                    action=r["delta_base.action"],
                )
            )
    return dict(
        all=intervals(rows, records),
        actor=breakdown(rows, records, "actor"),
        asker=breakdown(rows, records, "asker"),
        order=breakdown(rows, records, "order"),
        margin=discrimination(rows, records),
        adverse=sorted(harms, key=lambda x: (-x["original"], -x["repeats"])),
    )
