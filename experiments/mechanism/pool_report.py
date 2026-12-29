"""Score frozen native forecasts by hand and reconcile shared work."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import mean, stdev

import numpy as np

from experiments.ordered_study.files import lines, put, read, revision

from .asker_report import interval, ranks
from .pool_checks import COUNTS, GROUPS, NAMES
from .pools import load
from .scale_report import score
from .volunteer_report import estimate

ARMS = ("block0", "continuous", "points", "probabilities")
CONTRASTS = (
    ("probabilities", "points"),
    ("continuous", "block0"),
    ("points", "continuous"),
)
ERRORS = ("brier", "binary", "full")


def losses(c, labels):
    """Average stream losses, not probabilities, for one response opportunity."""
    row = dict(
        cluster=c["cluster"], turn=c["turn"], joined=mean(int(a == 54) for a in labels)
    )
    for arm in ARMS:
        calls = [
            score({a: p for a, (_, p) in r["menus"][arm].items()}, labels)
            for r in c["pools"]
        ]
        row[arm] = {k: mean(s[k] for s in calls) for k in calls[0]}
        row[arm]["sd"] = stdev(s["p"] for s in calls)
    return row


def contrast(rows, a, b):
    out = {}
    for key in ERRORS:
        effects = [
            dict(cluster=r["cluster"], turn=r["turn"], change=r[a][key] - r[b][key])
            for r in rows
        ]
        out[key] = interval(effects, lambda r: r["change"])
        out[key]["largest_losses"] = sorted(
            (x for x in effects if x["change"] > 0), key=lambda x: -x["change"]
        )[:5]
    return out


def margin(menu):
    gap = menu[54][0] - max(v for a, (v, _) in menu.items() if a != 54)
    return "above" if gap > 0 else "tied" if gap == 0 else "below"


def favorites(offers, labels, arm):
    counts = Counter()
    for c, actions in zip(offers, labels, strict=True):
        groups = Counter(margin(p["menus"][arm]) for p in c["pools"])
        counts.update(groups)
        missed = sum(a != 54 for a in actions)
        for key in ("above", "tied"):
            counts["mistaken_" + key] += groups[key] * missed
            counts["all_three_" + key] += int(groups[key] == 3) * missed
    return dict({k: 0 for k in ("below", "tied", "above")}, **counts)


def analyze(offers, repeat):
    if not offers:
        return None
    labels = [
        [r["choice"] for r in c["actor_repeats"]] if repeat else [c["choice"]]
        for c in offers
    ]
    rows = [losses(c, ys) for c, ys in zip(offers, labels, strict=True)]
    ranking = [
        dict(
            cluster=c["cluster"],
            prefix=c["prefix"],
            legal=c["legal"],
            joined=int(y == 54),
            **{a: r[a]["p"] for a in ARMS},
        )
        for c, r, ys in zip(offers, rows, labels, strict=True)
        for y in ys
    ]
    arms = {}
    for a in ARMS:
        arms[a] = {k: interval(rows, lambda r: r[a][k]) for k in rows[0][a]}
        by_hand = {}
        for r in rows:
            by_hand.setdefault(r["cluster"], []).append(r[a]["p"])
        arms[a]["hand_sd"] = (
            stdev(mean(ps) for ps in by_hand.values()) if len(by_hand) > 1 else None
        )
    return dict(
        joins=sum(r["joined"] for r in ranking),
        labels=len(ranking),
        observed=interval(rows, lambda r: r["joined"]),
        arms=arms,
        changes={a: contrast(rows, a, b) for a, b in CONTRASTS},
        rank=ranks(ranking, ARMS),
        favorites={a: favorites(offers, labels, a) for a in NAMES},
    )


def distribution(values):
    if not values:
        return None
    return dict(
        n=len(values),
        zero=values.count(0),
        mean=mean(values),
        median=float(np.median(values)),
        p95=float(np.percentile(values, 95)),
        maximum=max(values),
    )


def work(games, offers):
    calls = [r["calls"] for c in offers for r in c["pools"]]
    groups = {
        "continuous": ("continuous",),
        "reset": GROUPS,
        "control4": ("control4",),
        "control16": ("control16",),
    }
    actual = {
        k: {m: sum(r[g][m] for r in calls for g in group) for m in (*COUNTS, "direct")}
        for k, group in groups.items()
    }
    bills = dict(
        teacher=sum(g["visits"] for g in games),
        parity=sum(c["visits"] for c in offers),
        repeats=sum(r["visits"] for c in offers for r in c["actor_repeats"]),
        **{k: v["visits"] for k, v in actual.items()},
    )
    for c in offers:
        c["cost"] = {
            k: sum(r["calls"][g]["visits"] for r in c["pools"] for g in gs)
            for k, gs in dict(groups, first=("block0",)).items()
        }
    costs = [c["cost"] for c in offers]
    return dict(
        visits=bills,
        total=sum(bills.values()),
        charges=actual,
        per_view={k: distribution([x[k] for x in costs]) for k in costs[0]}
        if costs
        else {},
        reset_over_continuous=distribution(
            [x["reset"] / x["continuous"] for x in costs if x["continuous"]]
        ),
        zero_denominators=sum(x["continuous"] == 0 for x in costs),
        calls=len(calls),
    )


def summary(games, offers):
    return dict(
        deals=len(games),
        asks=sum(g["actions"][0] == 53 for g in games),
        retained=sum(g["retained"] for g in games),
        offers=len(offers),
        hands=len({c["cluster"] for c in offers}),
        redeals=sum(g["end"] == "Done" for g in games),
        exchanges=sum(g["exchanges"] for g in games),
        original=analyze(offers, False),
        repeats=analyze(offers, True),
        work=work(games, offers),
    )


def section(s):
    if s is None:
        yield "No eligible responses."
        return
    yield f"{s['joins']} joins among {s['labels']} responses. Equal-hand rate {estimate(s['observed'])}."
    yield ""
    yield "| Forecast | Predicted | Bias | Brier | Binary log loss | Full log loss | Within-view SD | Between-hand SD |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|"
    for arm, a in s["arms"].items():
        values = " | ".join(f"{a[k]['mean']:.4f}" for k in ("p", "bias", *ERRORS, "sd"))
        hand = f"{a['hand_sd']:.4f}" if a["hand_sd"] is not None else "—"
        yield f"| {arm} | {values} | {hand} |"
    yield ""
    yield "| Change | Join Brier [95%] | Binary log loss [95%] | Full-menu log loss [95%] |"
    yield "|---|---:|---:|---:|"
    for a, b in CONTRASTS:
        values = " | ".join(estimate(s["changes"][a][k]) for k in ERRORS)
        yield f"| {a} − {b} | {values} |"
    primary = s["changes"]["probabilities"]["brier"]
    if primary["leave_one"]:
        low, high = primary["leave_one"]
        yield ""
        yield f"Omitting one hand at a time gives primary Brier changes from {low:+.4f} to {high:+.4f}."
    for k in ERRORS:
        losses = s["changes"]["probabilities"][k]["largest_losses"]
        if losses:
            yield ""
            yield (
                f"Largest increases in {k} loss by hand/turn were "
                + ", ".join(
                    f"{r['cluster']}/{r['turn']} ({r['change']:+.4f})" for r in losses
                )
                + "."
            )
    r = s["rank"]
    yield ""
    if r and r["ci"]:
        entries = [
            f"{a} {r['rates'][i]:.3f} [{r['ci'][0][i]:.3f}, {r['ci'][1][i]:.3f}]"
            for i, a in enumerate(ARMS)
        ]
        yield (
            f"Matched ranks on {r['pairs']} ordered pairs of distinct hands with the same prefix and menu were "
            + ", ".join(entries)
            + ". These use three-stream mean probabilities and half credit for ties."
        )
    else:
        yield "No supported cross-hand rank interval."
    yield ""
    yield "| Join vs best rival | Below | Tied | Above | Mistaken strict / tied | All three strict / tied |"
    yield "|---|---:|---:|---:|---:|---:|"
    for arm, r in s["favorites"].items():
        yield f"| {arm} | {r['below']} | {r['tied']} | {r['above']} | {r['mistaken_above']} / {r['mistaken_tied']} | {r['all_three_above']} / {r['all_three_tied']} |"
    yield ""
    yield "Below, tied and above count price calls. Mistakes count stream and label pairs where the actor chose another action. Persistence counts nonjoin labels where all three streams made the same kind of mistake. Both pooled forecasts share the same mean price vector."


def table(s):
    yield "# Should the model average prices or probabilities?"
    yield ""
    yield f"Of {s['deals']} synthetic auctions, {s['asks']} opened Vraag. We kept the first {s['retained']} and found {s['offers']} opportunities on {s['hands']} hands. All original responder decisions reproduced at 192 sweeps. The full generation included {s['redeals']} redeals and {s['exchanges']} exchange steps."
    yield ""
    yield "Block0 uses the first four worlds. Continuous uses all 16 in order. Points converts the mean of four separate four-world price vectors to probabilities. Probabilities averages the four converted forecasts. The primary contrast uses identical work. A negative change favors the first named forecast."
    yield ""
    yield "Brier measures squared join-probability error. Binary log loss scores joining versus all alternatives. Full-menu log loss scores the exact response. Both use natural logs. We average losses across three streams per view, then offers within each hand. Each hand counts once. Intervals use 10,000 paired hand resamples. Repeat checks use every stream against all three new labels."
    for key, title in (
        ("original", "Original responses"),
        ("repeats", "Independent actor repeats"),
    ):
        yield ""
        yield "## " + title
        yield ""
        yield from section(s[key])
    w = s["work"]
    yield ""
    yield "## Search work"
    yield ""
    yield f"All stages used {w['total']:,} visits including {w['visits']['teacher']:,} for generation, {w['visits']['parity']:,} for replay and {w['visits']['repeats']:,} for independent labels."
    yield ""
    yield "| Calls | Visits | Direct | Invitation | Acceptance | Samples started | Nested worlds | Tree starts | Cancellations |"
    yield "|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    for name, r in w["charges"].items():
        yield (
            f"| {name} | "
            + " | ".join(
                f"{r[k]:,}"
                for k in (
                    "visits",
                    "direct",
                    "invite",
                    "accept",
                    "sample_calls",
                    "nested_worlds",
                    "tree_starts",
                    "cancellations",
                )
            )
            + " |"
        )
    yield ""
    yield "Reset includes all four blocks once. The first block and both pooling methods add no extra visits. The shared root draw is counted with continuous. The two controls repeat ordinary pricing. Only the two pooled methods are matched by construction."
    yield ""
    yield "| Visits per view over three streams | Mean | Median | 95th percentile | Max | Zero |"
    yield "|---|---:|---:|---:|---:|---:|"
    for k, d in w["per_view"].items():
        yield f"| {k} | {d['mean']:,.1f} | {d['median']:,.1f} | {d['p95']:,.1f} | {d['maximum']:,} | {d['zero']} |"
    ratio = w["reset_over_continuous"]
    if ratio:
        yield ""
        yield f"Reset / continuous visit ratios have median {ratio['median']:.4f}, 95th percentile {ratio['p95']:.4f} and maximum {ratio['maximum']:.4f}. Undefined ratios due to zero continuous cost account for {w['zero_denominators']} views."
    yield ""
    yield "These are synthetic forecasts. Live playing strength, seat points, human behavior and speed remain unmeasured here."
    yield ""
    yield "[All views and per-call costs](offers.jsonl) · [Full interval data](summary.json)"


def report(root, pin, out):
    games, offers = load(root, pin)
    s = summary(games, offers)
    out.mkdir()
    lines(out / "offers.jsonl", offers)
    put(
        out / "summary.json",
        dict(s, pin=pin, probe=read(root / "probe.json")[0], reader=revision()),
    )
    lines(out / "report.md", table(s))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("pin")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    report(args.root, args.pin, args.out)
