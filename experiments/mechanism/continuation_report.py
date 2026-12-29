"""Read a separately verified assessment. Never score a pilot or call a search."""

import argparse
import json
import math
import subprocess
import sys
from itertools import groupby
from pathlib import Path
from statistics import mean

from experiments.ordered_measure import blocks, check
from experiments.ordered_study.costs import prices
from experiments.ordered_study.files import lines, put, read, revision
from rl.measurement import digest

from . import volunteer
from .asker_report import interval, ranks
from .continuation import ASSESS, Design, pair_cost
from .scale_report import score
from .volunteer_checks import priced
from .volunteer_report import estimate

ARMS = ("A-continue", "A-stand", "U-continue", "U-stand", "proxy")
FIELDS = ("p", "bias", "brier", "binary", "full")


def paired(c, block):
    costs = pair_cost(c, block)
    draws = block[2:18]
    menus = {}
    ess = {}
    for _, arm, branch, effective, action, points, p in block[18:]:
        name = arm + "-" + branch
        menus.setdefault(name, {})[int(action)] = float(p)
        ess[arm] = float(effective)
    stats = {}
    for arm in ("A", "U"):
        weights = [float(r[2]) if arm == "A" else 1.0 for r in draws]
        total = sum(weights)

        def average(f):
            return sum(w * f(r) for w, r in zip(weights, draws, strict=True)) / total

        check(
            math.isclose(ess[arm], total**2 / sum(w * w for w in weights)),
            "Wrong effective sample size",
        )
        stats[arm] = dict(
            ess=ess[arm],
            displaced=average(lambda r: r[3] == "0"),
            changed=average(lambda r: r[4] == "0"),
            seat_delta=average(lambda r: float(r[6]) - float(r[7])),
            gain=average(lambda r: float(r[6]) > float(r[7])),
            loss=average(lambda r: float(r[6]) < float(r[7])),
        )
        for branch, index in (("continue", 6), ("stand", 7)):
            (value,) = [
                float(r[5])
                for r in block[18:]
                if r[1:3] == [arm, branch] and r[4] == "54"
            ]
            check(
                math.isclose(value, average(lambda r: float(r[index])), abs_tol=1e-10),
                "Mismatched join price",
            )
    return dict(menus=menus, mechanism=stats, visits=costs)


def load(root):
    games, offers = volunteer.panel(
        (root / "auctions/teacher.out").read_text().splitlines(),
        ASSESS.jobs,
        limit=ASSESS.limit,
    )
    for c in offers:
        c.update(labels=[], streams=[])
    if not offers:
        return games, offers
    for k in range(ASSESS.repeats):
        with (root / f"label-{k}/bank.out").open() as f:
            labels = volunteer.validate(offers, f, False)
        proxy = root / f"proxy-{k}"
        meter = groupby(prices(proxy / "prices"), lambda r: int(r["case"]))
        with (
            (proxy / "bank.out").open() as h,
            (root / f"continuation-{k}/bank.out").open() as f,
        ):
            for i, (c, y, b, actor, (idx, rows)) in enumerate(
                zip(offers, labels, blocks(f), blocks(h), meter, strict=True)
            ):
                check(i == idx, "Wrong meter index")
                entry = paired(c, b)
                result = priced(c, actor, list(rows), 16, full=True)
                entry["menus"]["proxy"] = {a: p for a, (_, p) in result["menu"].items()}
                entry["visits"]["proxy"] = result["visits"]
                c["streams"].append(entry)
                c["labels"].append(y["choice"])
    return games, offers


def by_offer(c, repeat):
    labels = c["labels"] if repeat else [c["choice"]]
    result = {}
    for arm in ARMS:
        calls = [score(r["menus"][arm], labels) for r in c["streams"]]
        result[arm] = {f: mean(r[f] for r in calls) for f in FIELDS}
    return result


def compare(offers, repeat):
    rows = []
    rank_rows = []
    for c in offers:
        arm = by_offer(c, repeat)
        rows.append(
            dict(
                cluster=c["cluster"],
                turn=c["turn"],
                arms=arm,
                delta=arm["A-continue"]["brier"] - arm["A-stand"]["brier"],
            )
        )
        for y in c["labels"] if repeat else [c["choice"]]:
            rank_rows.append(
                dict(
                    cluster=c["cluster"],
                    prefix=c["prefix"],
                    legal=c["legal"],
                    joined=int(y == 54),
                    **{a: arm[a]["p"] for a in ARMS},
                )
            )
    contrasts = {}
    for a, b in (
        ("A-continue", "A-stand"),
        ("U-continue", "U-stand"),
        ("A-continue", "proxy"),
    ):
        contrasts[a + " minus " + b] = {
            field: interval(rows, lambda r: r["arms"][a][field] - r["arms"][b][field])
            for field in FIELDS
        }
    return dict(
        rate=interval(rank_rows, lambda r: r["joined"]),
        joins=sum(r["joined"] for r in rank_rows),
        rank=ranks(rank_rows, ARMS),
        contrasts=contrasts,
        arms={
            a: {
                field: interval(rows, lambda r: r["arms"][a][field]) for field in FIELDS
            }
            for a in ARMS
        },
        hands=[
            dict(cluster=i, offers=len(v), delta=mean(r["delta"] for r in v))
            for i, g in groupby(rows, lambda r: r["cluster"])
            if (v := list(g))
        ],
        offers=sorted(rows, key=lambda r: -r["delta"]),
    )


def summarize(games, offers, ledger):
    summary = dict(
        deals=len(games),
        openers=sum(g["actions"][0] == 53 for g in games),
        retained=sum(g["retained"] for g in games),
        hands=len({c["cluster"] for c in offers}),
        offers=len(offers),
        redeals=sum(g["end"] == "Done" for g in games),
        exchanges=sum(g["exchanges"] for g in games),
        total=sum(r["spent"] for r in ledger),
        costs={r["name"]: r["spent"] for r in ledger},
    )
    if not offers:
        return summary
    rows = [dict(cluster=c["cluster"], **s) for c in offers for s in c["streams"]]
    summary["mechanism"] = {
        a: {
            field: interval(rows, lambda r: r["mechanism"][a][field])
            for field in rows[0]["mechanism"][a]
        }
        for a in ("A", "U")
    }
    summary["visits"] = {}
    for arm in rows[0]["visits"]:
        costs = sorted(r["visits"][arm] for r in rows)
        summary["visits"][arm] = dict(
            total=sum(costs),
            mean=mean(costs),
            p95=costs[math.ceil(0.95 * len(costs)) - 1],
            maximum=max(costs),
        )
    summary["original"] = compare(offers, False)
    summary["fresh"] = compare(offers, True)
    return summary


def section(data):
    yield f"{data['joins']} joins. Equal-hand rate {estimate(data['rate'])}."
    yield ""
    yield "| Forecast | Join rate | Bias | Brier | Binary log loss | Full-menu log loss |"
    yield "|---|---:|---:|---:|---:|---:|"
    for name in ARMS:
        yield (
            f"| {name} | "
            + " | ".join(f"{data['arms'][name][k]['mean']:.5f}" for k in FIELDS)
            + " |"
        )
    yield ""
    yield "| Paired difference | Brier | Binary log loss | Full-menu log loss |"
    yield "|---|---:|---:|---:|"
    for name, stats in data["contrasts"].items():
        yield f"| {name} | " + " | ".join(estimate(stats[k]) for k in FIELDS[2:]) + " |"
    yield ""
    d = data["contrasts"]["A-continue minus A-stand"]["brier"]
    if d["leave_one"]:
        low, high = d["leave_one"]
        yield f"Leaving out one opener at a time gives {low:+.6f} to {high:+.6f}."
    rank = data["rank"]
    if rank and rank["ci"]:
        yield f"Same-menu ranks from mean forecast probabilities on {rank['pairs']} supported ordered hand pairs, with {rank['valid']} valid resamples."
        for i, name in enumerate(ARMS):
            yield f"- {name} {rank['rates'][i]:.3f} [{rank['ci'][0][i]:.3f}, {rank['ci'][1][i]:.3f}]"
    else:
        yield "Insufficient cross-hand support for a rank interval."
    yield ""
    yield "Largest increases in A join Brier loss, using zero-based deal and turn."
    cases = [row for row in data["offers"] if row["delta"] > 0]
    for r in cases[:3]:
        yield f"- Deal {r['cluster']}, turn {r['turn']}, {r['delta']:+.6f}."
    if not cases:
        yield "No increase observed."


def table(s):
    yield "# Does allowing later bids improve the join forecast?"
    yield ""
    yield f"{s['deals']} synthetic deals, {s['openers']} opening Vraag hands, {s['retained']} retained, {s['hands']} offering a response. {s['offers']} offers, {s['redeals']} redeals, {s['exchanges']} exchange steps. {s['total']:,} total visits."
    if not s["offers"]:
        yield "No eligible decisions. All comparisons are unavailable."
        return
    yield ""
    yield "A uses Rust A weighting and U uses equal weights. Stand resolves the partnership immediately. Continue allows later bids. The proxy uses different sampling and search. Only the matched stand contrast isolates continuing the auction."
    yield ""
    yield "Lower loss is better. The primary comparison is A continuing minus standing Brier against original choices. Average each stream’s loss within offer, offers within opener and then openers equally. Fresh labels use all nine forecast and response combinations. Intervals use 10,000 paired opening-hand resamples. Ranking compares different hands at the same prefix and menu. Sparse joins can mask ranking errors."
    for label, key in (
        ("Original responses", "original"),
        ("Three fresh labels per offer", "fresh"),
    ):
        yield ""
        yield "## " + label
        yield ""
        yield from section(s[key])
    yield ""
    yield "## Simulated partnership outcomes"
    for name, m in s["mechanism"].items():
        yield ""
        yield f"{name} · Effective samples {estimate(m['ess'])} of 16. Displacement probability {estimate(m['displaced'])}. Changed contract {estimate(m['changed'])}. Mean effect on the volunteer’s simulated seat points {estimate(m['seat_delta'])}. Positive on {m['gain']['mean']:.2%} and negative on {m['loss']['mean']:.2%} of weighted draws."
    yield ""
    yield "## Tree visits per forecast call"
    yield ""
    yield "| Work | Total | Mean | 95th percentile | Maximum |"
    yield "|---|---:|---:|---:|---:|"
    for name, x in s["visits"].items():
        yield f"| {name} | {x['total']:,} | {x['mean']:,.0f} | {x['p95']:,} | {x['maximum']:,} |"
    yield ""
    yield "Extra play is included in shadow. Visits describe work. Simulated seat effects do not measure gains in playing strength. Check both the fresh responses and full-menu losses before interpreting a Brier change."
    yield ""
    yield "[All offers and streams](offers.jsonl) · [Per-hand differences and intervals](summary.json)"


def report(harness, root, pin, seal, dest):
    check(
        digest(root / "freeze.json") == pin and digest(root / "complete.json") == seal,
        "Unverified manifest",
    )
    (plan,) = read(root / "freeze.json")
    check(Design(**plan["design"]) == ASSESS, "Refusing pilot")
    check(not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty reader")
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "experiments.mechanism.continuation",
        "audit",
        str(root),
        pin,
    ]
    checked = json.loads(subprocess.check_output(cmd, cwd=harness))
    check(
        read(root / "complete.json") == [checked]
        and checked["ledger"] == digest(root / "ledger.jsonl"),
        "Audit failed",
    )
    ledger = read(root / "ledger.jsonl")
    games, offers = load(root)
    check(
        digest(root / "complete.json") == seal
        and digest(root / "freeze.json") == pin
        and digest(root / "ledger.jsonl") == checked["ledger"]
        and all(
            digest(root / r["name"] / name) == sha
            for r in ledger
            for name, sha in r["hashes"].items()
        ),
        "Records changed after verification",
    )
    result = summarize(games, offers, ledger)
    check(
        result["total"] == checked["visits"]
        and result["offers"] == checked["support"]["offers"],
        "Changed support",
    )
    dest.mkdir()
    lines(dest / "offers.jsonl", offers)
    put(
        dest / "summary.json",
        dict(
            result,
            probe=plan["probe"],
            freeze=pin,
            seal=seal,
            ledger=checked["ledger"],
            reader=revision(),
        ),
    )
    lines(dest / "report.md", table(result))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("harness", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("pin")
    p.add_argument("seal")
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    report(args.harness, args.root.resolve(), args.pin, args.seal, args.dest)
