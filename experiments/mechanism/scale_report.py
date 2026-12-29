"""Score the two native forecast scales on identical synthetic response menus."""

import argparse
from math import log
from pathlib import Path
from statistics import mean, stdev

from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, revision

from .asker_report import interval, ranks
from .scale_audit import paired
from .volunteer_checks import replay, sealed_info
from .volunteer_report import estimate

ARMS = ("two", "one")


def score(menu, labels):
    """Negative log scores use actual probabilities, with no clipping."""
    p = menu[54]
    return dict(
        p=p,
        bias=p - mean(int(a == 54) for a in labels),
        brier=mean((p - (a == 54)) ** 2 for a in labels),
        binary=mean(-log(p if a == 54 else 1 - p) for a in labels),
        full=mean(-log(menu[a]) for a in labels),
    )


def stream(c, k, labels):
    menu = c["two"][k]["menu"]
    other = max(v for a, (v, _) in menu.items() if a != 54)
    margin = menu[54][0] - other
    return dict(
        cluster=c["cluster"],
        turn=c["turn"],
        stream=k,
        group="above" if margin > 0 else "below" if margin < 0 else "tied",
        margin=margin,
        nonjoins=sum(a != 54 for a in labels),
        joined=mean(int(a == 54) for a in labels),
        **{
            arm: score({a: x[1] for a, x in c[arm][k]["menu"].items()}, labels)
            for arm in ARMS
        },
    )


def averaged(c, labels):
    arms = {}
    for arm in ARMS:
        forecasts = c[arm]
        menu = {a: mean(s["menu"][a][1] for s in forecasts) for a in c["legal"]}
        arms[arm] = dict(score(menu, labels), sd=stdev(s["p"] for s in forecasts))
    return dict(cluster=c["cluster"], **arms)


def comparison(rows, field):
    # Three equally weighted calls for every offer in the primary panel.
    return dict(
        two=interval(rows, lambda r: r["two"][field]),
        one=interval(rows, lambda r: r["one"][field]),
        delta=interval(rows, lambda r: r["one"][field] - r["two"][field]),
    )


def by_margin(rows, name):
    subset = [r for r in rows if r["group"] == name]
    if not subset:
        return dict(n=0)
    return dict(
        n=len(subset),
        views=len({(r["cluster"], r["turn"]) for r in subset}),
        nonjoins=sum(r["nonjoins"] for r in subset),
        joined=interval(subset, lambda r: r["joined"]),
        **{key: comparison(subset, key) for key in ("p", "brier", "full")},
    )


def analyze(offers, repeat):
    if not offers:
        return None
    singles, averages, ranking = [], [], []
    for c in offers:
        labels = [r["choice"] for r in c["actor_repeats"]] if repeat else [c["choice"]]
        singles.extend(stream(c, k, labels) for k in range(3))
        avg = averaged(c, labels)
        averages.append(avg)
        for a in labels:
            ranking.append(
                dict(
                    cluster=c["cluster"],
                    prefix=c["prefix"],
                    legal=c["legal"],
                    joined=int(a == 54),
                    **{arm: avg[arm]["p"] for arm in ARMS},
                )
            )
    return dict(
        rate=interval(ranking, lambda r: r["joined"]),
        positives=sum(r["joined"] for r in ranking),
        rank=ranks(ranking, ARMS),
        single={
            key: comparison(singles, key)
            for key in ("p", "bias", "brier", "binary", "full")
        },
        averaged={
            key: comparison(averages, key) for key in ("sd", "brier", "binary", "full")
        },
        margin={name: by_margin(singles, name) for name in ("below", "tied", "above")},
    )


def summarize(games, offers):
    costs = dict(
        teacher=sum(g["visits"] for g in games), parity=sum(c["visits"] for c in offers)
    )
    for arm in (*ARMS, "actor_repeats"):
        costs[arm] = sum(r["visits"] for c in offers for r in c[arm])
    return dict(
        deals=len(games),
        asks=sum(g["actions"][0] == 53 for g in games),
        retained=sum(g["retained"] for g in games),
        n=len(offers),
        hands=len({c["cluster"] for c in offers}),
        redeals=sum(g["end"] == "Done" for g in games),
        exchanges=sum(g["exchanges"] for g in games),
        costs=costs,
        total=sum(costs.values()),
        original=analyze(offers, False),
        repeats=analyze(offers, True),
    )


def section(stats):
    if not stats:
        yield "No eligible offers."
        return
    yield f"{stats['positives']} joins. Equal-hand rate {estimate(stats['rate'])}."
    yield ""
    yield "| Measure | Scale 2 | Scale 1 | Change [95% interval] |"
    yield "|---|---:|---:|---:|"
    for stage, label in (("single", "Single call"), ("averaged", "Mean of three")):
        labels = dict(
            p="prediction",
            bias="bias",
            brier="Brier",
            binary="binary log loss",
            full="full-menu log loss",
            sd="within-view SD",
        )
        for field, x in stats[stage].items():
            title = labels[field] if field == "sd" else f"{label} · {labels[field]}"
            yield f"| {title} | {x['two']['mean']:.4f} | {x['one']['mean']:.4f} | {estimate(x['delta'])} |"
    yield ""
    loo = stats["single"]["brier"]["delta"]["leave_one"]
    if loo:
        yield f"Leaving out one hand at a time gives single-call Brier changes from {loo[0]:+.4f} to {loo[1]:+.4f}."
        yield ""
    r = stats["rank"]
    if r and r["ci"]:
        values = [
            f"{x:.3f} [{r['ci'][0][i]:.3f}, {r['ci'][1][i]:.3f}]"
            for i, x in enumerate(r["rates"])
        ]
        yield f"Three-call matched ranks are {values[0]} and {values[1]}. Support covers {r['pairs']} ordered hand pairs and {r['valid']} bootstrap samples. A sparse positive sample can conceal ranking errors."
    else:
        yield "No supported cross-hand rank interval."
    yield ""
    above, tied = (stats["margin"][k] for k in ("above", "tied"))
    yield f"The actor chose another bid on {above.get('nonjoins', 0)} comparisons where joining was the sole favorite and {tied.get('nonjoins', 0)} where it tied at the top. Each comparison here pairs one pricing stream with one label. These counts repeat offers."
    yield ""
    yield "| Join price vs best rival | Calls | Views | Hands | Actual rate | Predicted 2 → 1 | Brier change | Full log loss change |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|"
    for name, r in stats["margin"].items():
        if not r["n"]:
            yield f"| {name} | 0 | — | — | — | — | — | — |"
            continue
        yield f"| {name} | {r['n']} | {r['views']} | {r['joined']['n']} | {r['joined']['mean']:.3f} | {r['p']['two']['mean']:.3f} → {r['p']['one']['mean']:.3f} | {estimate(r['brier']['delta'])} | {estimate(r['full']['delta'])} |"


def table(s):
    yield "# Does sharper bid pricing improve response predictions?"
    yield ""
    yield f"Rust A asked on {s['asks']} of {s['deals']} openings. The first {s['retained']} supplied {s['n']} offers on {s['hands']} hands. All original responder decisions reproduced at 192 sweeps. The generation included {s['redeals']} redeals and {s['exchanges']} exchange steps."
    yield ""
    yield "Both scales price the same options on four worlds with width two. Scale one gives more weight to higher prices. Changes are one minus two. Negative changes favor sharpening for Brier and log losses. Log loss uses natural logs. Full-menu loss scores the exact chosen action, including passes and overcalls."
    yield ""
    yield "The primary comparison uses a single price call against the original response. Average losses over streams and offers within hand, then weight hands equally. Intervals use 10,000 paired hand resamples. A single offer can fall in different price groups across streams. Each group's rates average its calls within each contributing hand."
    for title, key in (
        ("Original choices", "original"),
        ("Three independent actor repeats per offer", "repeats"),
    ):
        yield ""
        yield "## " + title
        yield ""
        yield from section(s[key])
    yield ""
    yield "## Compute"
    yield ""
    x = s["costs"]
    yield f"All stages used {s['total']:,} tree visits. Generation used {x['teacher']:,}, parity checks {x['parity']:,}, independent choices {x['actor_repeats']:,}, scale two {x['two']:,} and scale one {x['one']:,}. These synthetic predictions do not measure speed, human behavior or seat points."
    yield ""
    yield "[All offers](offers.jsonl) · [Full interval and audit data](summary.json)"


def report(root, dest):
    info, games, offers = replay(root, "scale")
    checks = paired(root, info, offers, collect=True) if offers else None
    if offers:
        check(sealed_info(root) == info, "Volunteer seal changed during audit")
    s = summarize(games, offers)
    dest.mkdir()
    lines(dest / "offers.jsonl", offers)
    put(
        dest / "summary.json",
        dict(s, checks=checks, probe=info, reader=revision()),
    )
    lines(dest / "report.md", table(s))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    report(args.root, args.dest)
