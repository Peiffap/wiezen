"""Summarize only completed, immutable panels."""

import json
from collections import defaultdict
from statistics import mean, variance

import numpy as np

from experiments.ordered_measure import check, estimate
from rl.measurement import digest

from .files import read


def ci(s, fmt="+.3f"):
    if not s:
        return "—"

    def f(k):
        return format(s[k], fmt)

    return f("mean") + (f" [{f('low')}, {f('high')}]" if s["low"] is not None else "")


def paired(groups, method):
    for (cohort, stage, ident), r in groups.items():
        check(
            set(r) == {(k, p) for k in (0, 1) for p in ("four", "sixteen", "fixed")},
            "Missing depth results",
        )
        obs = r[0, "four"]
        stat = dict(
            cohort=cohort,
            stage=stage,
            id=ident,
            seed=obs["seed"],
            played=obs["played"],
            contract=obs["contract"],
        )
        settings = ["four", method]
        for j, p in enumerate(settings):
            rows = [r[k, p] for k in range(2)]
            check(all(row["seed"] == obs["seed"] for row in rows), "Changed decision")
            a, b = rows
            s = {
                k: mean(y[k] for y in rows)
                for k in ("visits", "pricing", "full", "n", "ess", "final_n")
            }
            s.update(
                pricing_share=s["pricing"] / s["visits"],
                efficiency=1e6 * s["ess"] / s["visits"],
                flip=int(a["choice"] != b["choice"]),
                bank_ess=mean(y["bank"]["ess"] for y in rows),
            )
            for metric in (
                "log",
                "brier",
                "fine",
                "coarse",
                "zeros",
                "accuracy",
                "peak",
            ):
                if metric in a["bank"]:
                    s[metric] = mean(y["bank"][metric] for y in rows)
            if "log" in s:
                s["log_var"] = variance(y["bank"]["log"] for y in rows)
                s["log_gap"] = abs(a["bank"]["log"] - b["bank"]["log"])
            for arm in "AB":
                s["loss_" + arm] = mean(y[arm]["loss"] for y in rows)
            stat["left" if j == 0 else "right"] = s
        stat["change"] = mean(
            int(r[k, "four"]["choice"] != r[k, method]["choice"]) for k in range(2)
        )
        stat["ratio"] = stat["right"]["visits"] / stat["left"]["visits"]
        for arm in "AB":
            stat["gain_" + arm] = (
                stat["left"]["loss_" + arm] - stat["right"]["loss_" + arm]
            )
            stat["opposed_" + arm] = mean(
                int(min(d) < 0 < max(d))
                for d in [
                    [
                        x - y
                        for x, y in zip(
                            r[k, method][arm]["prices"], r[k, "four"][arm]["prices"]
                        )
                    ]
                    for k in range(2)
                ]
            )
        yield stat


def summarize(rows):
    if not rows:
        return None
    cols = ["ratio", "change", "gain_A", "gain_B", "opposed_A", "opposed_B"]
    table = {}

    def collect(cols, rows, func):
        if not rows:
            return
        t = estimate((row["seed"], func(row)) for row in rows)
        for i, k in enumerate(cols):
            table[k] = dict(
                n=t["n"],
                **{
                    a: t[a][i] if t[a] is not None else None
                    for a in ("mean", "low", "high")
                },
            )

    collect(cols, rows, lambda r: [r[k] for k in cols])
    metrics = sorted({k for r in rows for k in r["left"]})
    for k in metrics:
        collect(
            ["a_" + k, "b_" + k, "diff_" + k],
            [r for r in rows if k in r["left"] and k in r["right"]],
            lambda r: [r["left"][k], r["right"][k], r["right"][k] - r["left"][k]],
        )
    table["deals"] = len({r["seed"] for r in rows})
    table["roots"] = len(rows)
    table["pooled_ratio"] = sum(r["right"]["visits"] for r in rows) / sum(
        r["left"]["visits"] for r in rows
    )
    totals = defaultdict(lambda: np.zeros(2))
    for r in rows:
        totals[r["seed"]] += [r["left"]["visits"], r["right"]["visits"]]
    pooled = dict(mean=table["pooled_ratio"], low=None, high=None)
    if len(totals) > 1:
        x = np.array(list(totals.values()))
        rng = np.random.default_rng(20270103)
        samples = np.concatenate(
            [x[rng.integers(len(x), size=(500, len(x)))].sum(axis=1) for i in range(20)]
        )
        pooled["low"], pooled["high"] = np.quantile(
            samples[:, 1] / samples[:, 0], [0.025, 0.975]
        ).tolist()
    table["pooled_interval"] = pooled
    table["range"] = [min(r["ratio"] for r in rows), max(r["ratio"] for r in rows)]
    return table


def report(study):
    groups = defaultdict(dict)
    files = {}
    for path in sorted(study.glob("*/scores.jsonl")):
        files[path.parent.name] = digest(path)
        for r in read(path):
            g = groups[(r["cohort"], r["stage"], r["id"])]
            key = r["rep"], r["policy"]
            check(key not in g, "Duplicate depth arm")
            g[key] = r
    data = dict(files=files, results={})
    text = """# Spending more of a turn on bidding evidence

Bidder-relative v2, four versus sixteen worlds per eligible earlier bid, constant nested width two. **Budgeted** allocates sweeps from an independent cost pilot, including pricing. **Fixed** uses 96 sweeps on both, which can require much more work. Compare paired decisions only within rows. Intervals use 10,000 paired whole-deal resamples. Small stage counts and noisy reviews limit interpretation. These synthetic development checks cannot demonstrate strength or speed. No actual user histories or held-out assessment data.

A and B are separate all-action reviewers on the source panel’s frozen build. Gains are seat points at sixteen minus four worlds including agreements. Both reviewers price both choices on independent common streams. Positive favors sixteen. Search ESS is for the winning representative's last stage. Bank ESS and true-owner log scores use separate legal proposals at the allocated outer sample count. TV from the earlier fixed-bank seed experiment is a different quantity. Support and repeat variance depend on the sampled deals.

"""
    for cohort in ("natural", "deeper"):
        if not any(k[0] == cohort for k in groups):
            continue
        for method in ("sixteen", "fixed"):
            series = [r for r in paired(groups, method) if r["cohort"] == cohort]
            summary = {}
            for stage in ("later", "alone", "early", "middle", "late", "opening lead"):
                rs = [
                    r
                    for r in series
                    if r["stage"] == stage
                    or (
                        stage == "opening lead"
                        and r["stage"] == "early"
                        and r["played"] == 0
                    )
                ]
                if rs:
                    summary[stage] = summarize(rs)
            summary["All sampled views"] = summarize(series)
            for margin in (0.05, 0.10):
                fit = [r for r in series if abs(r["ratio"] - 1) <= margin + 1e-10]
                if fit:
                    summary[f"Within {margin:.0%}"] = summarize(fit)
            label = f"{cohort.title()} · " + (
                "Budgeted" if method == "sixteen" else "Fixed"
            )
            data["results"][label] = summary
            text += f"## {label}\n\n"

            def pair(m, k, fmt=".2f"):
                if "a_" + k not in m:
                    return "—"
                return " / ".join(
                    format(m[x + "_" + k]["mean"], fmt) for x in ("a", "b")
                )

            text += "Each pair shows 4 / 16. The work ratio pools visits across both repeats including all pricing. The narrow work rows use both repeats of each view before grouping by deal. The lead row overlaps early.\n\n| Stage | Views / deals | Visit ratio | Sweeps | Pricing share | Search ESS | ESS / million visits | Bank ESS |\n|---|---:|---:|---:|---:|---:|---:|---:|\n"
            for stage, m in summary.items():
                text += f"| {stage} | {m['roots']} / {m['deals']} | {ci(m['pooled_interval'], '.3f')} | {pair(m, 'n', '.1f')} | {pair(m, 'pricing_share', '.1%')} | {pair(m, 'ess', '.1f')} | {pair(m, 'efficiency', '.2f')} | {pair(m, 'bank_ess', '.1f')} |\n"
            text += "\n| Stage | Δ owner log ↑ | Δ Brier ↓ | Top owner | Log repeat variance | Choice repeat flip | Choices changed | A point gain | B point gain |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|\n"
            for stage, m in summary.items():
                text += f"| {stage} | {ci(m.get('diff_log'), '+.4f')} | {ci(m.get('diff_brier'), '+.4f')} | {pair(m, 'accuracy', '.1%')} | {pair(m, 'log_var', '.5f')} | {pair(m, 'flip', '.1%')} | {m['change']['mean']:.1%} | {ci(m['gain_A'])} | {ci(m['gain_B'])} |\n"
            text += "\n"
    text += "[Intervals and hashes](summary.json)\n"
    for filename, s in (
        ("summary.json", json.dumps(data, allow_nan=False, indent=2)),
        ("report.md", text),
    ):
        tmp = study / (filename + ".new")
        tmp.write_text(s)
        tmp.replace(study / filename)
