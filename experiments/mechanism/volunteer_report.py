"""Measure prediction loss and repeatability on the same Rust invitation views."""

import argparse
from itertools import combinations
from pathlib import Path
from statistics import mean, stdev

from experiments.ordered_study.files import lines, put, read, revision

from .asker_report import interval, probability_scores, ranks
from .volunteer_checks import load

ARMS = ("four", "sixteen", "actor_repeats")


def losses(labels, y):
    p = mean(labels)
    floor = mean((a - b) ** 2 / 2 for a, b in combinations(labels, 2))
    return dict(
        p=p,
        p_sd=stdev(labels),
        floor=floor,
        single_brier=mean((a - y) ** 2 for a in labels),
        p_brier=(p - y) ** 2,
    )


def scores(offers):
    rows = []
    for c in offers:
        y = int(c["choice"] == 54)
        actor = losses([int(v["choice"] == 54) for v in c["actor_repeats"]], y)
        r = dict(
            cluster=c["cluster"],
            legal=c["legal"],
            prefix=c["prefix"],
            joined=y,
            actor_repeats=actor["p"],
            floor=actor["floor"],
        )
        r["arms"] = {"actor_repeats": actor}
        for name in ARMS[:2]:
            ps = [v["p"] for v in c[name]]
            r[name] = mean(ps)
            r["arms"][name] = dict(
                cluster=c["cluster"],
                legal=c["legal"],
                prefix=c["prefix"],
                joined=y,
                p=r[name],
                ps=ps,
            )
        for name, a in r["arms"].items():
            a["visits"] = mean(v["visits"] for v in c[name])
        rows.append(r)

    out = {}
    for name in ARMS:
        arm = [r["arms"][name] for r in rows]
        metrics = probability_scores(arm) if name != "actor_repeats" else {}
        for a, r in zip(arm, rows, strict=True):
            a["excess"] = a["p_brier"] - r["floor"]
            a["bias"] = a["p"] - r["joined"]
        for key in ("p", "single_brier", "p_brier", "p_sd", "excess", "bias", "visits"):
            metrics[key] = interval(rows, lambda r: r["arms"][name][key])
        out[name] = metrics

    delta = {
        key: interval(
            rows, lambda r: r["arms"]["sixteen"][key] - r["arms"]["four"][key]
        )
        for key in (
            "p",
            "p_sd",
            "single_brier",
            "p_brier",
            "p_log",
            "single_log",
            "visits",
        )
    }
    return dict(
        arms=out,
        delta=delta,
        rank=ranks(rows, ARMS),
        floor=interval(rows, lambda r: r["floor"]),
        disagreement=interval(rows, lambda r: 2 * r["floor"]),
        observed=interval(rows, lambda r: r["joined"]),
    )


def summary(games, offers):
    costs = dict(
        teacher=sum(g["visits"] for g in games), parity=sum(c["visits"] for c in offers)
    )
    for name in ARMS:
        costs[name] = sum(v["visits"] for c in offers for v in c[name])
    return dict(
        deals=len(games),
        asks=sum(g["actions"][0] == 53 for g in games),
        retained=sum(g["retained"] for g in games),
        redeals=sum(g["end"] == "Done" for g in games),
        exchanges=sum(g["exchanges"] for g in games),
        hands=len({c["cluster"] for c in offers}),
        n=len(offers),
        joins=sum(c["choice"] == 54 for c in offers),
        repeat_joins=[
            sum(c["actor_repeats"][i]["choice"] == 54 for c in offers) for i in range(3)
        ],
        costs=costs,
        total=sum(costs.values()),
        stats=scores(offers) if offers else None,
    )


def estimate(x):
    if x["low"] is None:
        return f"{x['mean']:.4f} (one hand)"
    return f"{x['mean']:.4f} [{x['low']:.4f}, {x['high']:.4f}]"


def table(s):
    yield "# Predicting who will join Vraag"
    yield ""
    yield f"The teacher opened Vraag on {s['asks']} of {s['deals']} deals. Retained {s['retained']} hands with {s['hands']} offering at least one choice. The teacher made {s['joins']} joins and {s['n'] - s['joins']} other choices. All eligible responder searches matched on replay. The full generation included {s['redeals']} redeals and {s['exchanges']} exchange steps."
    yield ""
    m = s["stats"]
    if m is None:
        yield "No eligible decisions. All comparisons are unavailable."
        return
    yield f"Rust A joined on {estimate(m['observed'])} of reached offers. The three fresh Rust A repetitions produced {', '.join(map(str, s['repeat_joins']))} joins out of {s['n']} offers each. Two fresh searches disagreed on joining with estimated probability {estimate(m['disagreement'])}. The corresponding Brier noise floor was {estimate(m['floor'])}."
    yield ""
    yield "Each hand has equal weight after averaging its responses. Brackets give 95% intervals from 10,000 whole-hand bootstrap samples. Ranking compares joins to nonjoins on different deals with the same prefix and menu. Ties count half."
    yield ""
    yield "| Measure | Four worlds | Sixteen worlds | Rust A repeats |"
    yield "|---|---:|---:|---:|"
    for label, key in (
        ("Predicted rate", "p"),
        ("Forecast minus observed", "bias"),
        ("Within-view SD", "p_sd"),
        ("Single Brier", "single_brier"),
        ("Three-repeat mean Brier", "p_brier"),
        ("Mean Brier minus floor", "excess"),
        ("Single log score", "single_log"),
        ("Three-repeat mean log score", "p_log"),
    ):
        yield (
            "| "
            + label
            + " | "
            + " | ".join(
                estimate(m["arms"][a][key]) if key in m["arms"][a] else "—"
                for a in ARMS
            )
            + " |"
        )
    rank = m["rank"]
    if rank and rank["ci"]:
        values = [
            f"{x:.4f} [{rank['ci'][0][i]:.4f}, {rank['ci'][1][i]:.4f}]"
            for i, x in enumerate(rank["rates"])
        ]
        yield "| Matched rank | " + " | ".join(values) + " |"
        yield ""
        yield "A perfect observed rank can have a zero-width bootstrap interval because resampling cannot add unseen inversions. Sparse joins limit transfer."
        yield ""
        yield f"{rank['comparisons']} pairs of choices on {rank['clusters']} hands supported {rank['pairs']} ordered hand pairs. Each supported hand pair has equal weight. {rank['valid']} bootstrap samples supported a comparison."
    else:
        yield ""
        yield "Insufficient cross-hand support for a rank interval."
    yield ""
    yield "Lower Brier loss and higher log score are better. The Rust A forecast is the empirical frequency of three binary choices. It can reach zero or one, so no finite log score is assumed. The noise floor is half the mean pairwise squared difference of independent binary repeats. Negative excess estimates remain visible."
    yield ""
    d = m["delta"]
    yield f"Sixteen minus four worlds on paired hands gave {estimate(d['single_brier'])} single-call Brier, {estimate(d['p_brier'])} averaged Brier, {estimate(d['p_log'])} averaged log score and {estimate(d['p_sd'])} within-view SD."
    yield ""
    b = m["arms"]["four"]
    yield f"The omitted-hand frequency check with half a count per class scored {estimate(b['base_brier'])} Brier. It lacked other hands on {b['unsupported']} offers. Its uncertainty conditions on the fitted frequencies."
    yield ""
    yield "| Public prefix IDs | Legal bids | Hands | Joins / offers | Four | Sixteen |"
    yield "|---|---:|---:|---:|---:|---:|"
    for a, c in zip(b["menus"], m["arms"]["sixteen"]["menus"], strict=True):
        yield f"| {', '.join(map(str, a['prefix']))} | {len(a['legal'])} | {a['hands']} | {a['joins']} / {a['n']} | {a['prediction']['mean']:.3f} | {c['prediction']['mean']:.3f} |"
    yield ""
    yield "## Tree visits"
    yield ""
    yield "| Method | Per call, equal hands | Three calls, equal hands | All calls |"
    yield "|---|---:|---:|---:|"
    for name, label in zip(
        ARMS, ("Four worlds", "Sixteen worlds", "Rust A"), strict=True
    ):
        x = m["arms"][name]["visits"]["mean"]
        yield f"| {label} | {x:,.0f} | {3 * x:,.0f} | {s['costs'][name]:,} |"
    yield ""
    yield f"Generation used {s['costs']['teacher']:,} visits including the original responses. Replay validation added {s['costs']['parity']:,}. All stages together used {s['total']:,} visits, counting nested work once. These fixed searches measure synthetic decisions at reached menus. They give no speed, human calibration or playing strength conclusion."
    yield ""
    yield "[All offers](offers.jsonl) · [Estimates and build identities](summary.json)"


def report(root, dest):
    games, offers = load(root)
    s = summary(games, offers)
    dest.mkdir()
    lines(dest / "offers.jsonl", offers)
    put(
        dest / "summary.json",
        dict(s, probe=read(root / "probe.json")[0], reader=revision()),
    )
    lines(dest / "report.md", table(s))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    report(args.root, args.dest)
