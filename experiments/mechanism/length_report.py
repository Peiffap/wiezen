"""Write an independent report against approved forecast and replay digests."""

import argparse
from pathlib import Path
from statistics import mean

from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest

from . import length_cost as cost
from . import length_seal as seal
from . import length_summary as summary
from . import length_values as values


def contrast(group, k, ref="one-v2"):
    kind = "owner" if k in summary.OWNER else "strength"
    return group[kind]["changes"][ref][k]


def interval(row):
    lo, hi = row["interval"]
    return f"{row['delta']:+.6f} [{lo:+.6f}, {hi:+.6f}]"


def decision(group):
    if not group.get("owner"):
        return "No eligible owner forecasts. Retain Rust A."
    gates = [
        contrast(group, "loss"),
        contrast(group, "loss", "one-A"),
        contrast(group, "T", "one-A"),
        contrast(group, "H", "one-A"),
    ]
    if any(v["delta"] >= 0 for v in gates):
        return "The forecast criteria were not met. Retain Rust A."
    if any(v["interval"][1] >= 0 for v in gates):
        return "The forecast gains are inconclusive. Retain Rust A."
    return "The four forecast thresholds passed. Review controls and adverse shifts before any decision study. Retain Rust A."


def adverse(rows):
    tail = []
    for name, group in summary.by(
        [r for r in rows if r["repeat"] < 2 and r["cards"]], "id"
    ).items():
        for ref in ("v2", "A"):
            d = mean(summary.paired(r, ref=ref) for r in group)
            if d > 0:
                first = group[0]
                tail.append(
                    dict(
                        id=name,
                        cluster=first["cluster"],
                        generator=first["generator"],
                        stages=first["stages"],
                        contract=first["contract"],
                        m=first["m"],
                        reference=ref,
                        delta=d,
                    )
                )
    return sorted(tail, key=lambda t: -t["delta"])


def noise_table(noise):
    result = {}
    for metric in sorted({k for r in noise for k in r["metrics"]}):
        hands = summary.by([r for r in noise if metric in r["metrics"]], "cluster")
        result[metric] = dict(
            hands=len(hands),
            **{
                field: mean(
                    mean(r["metrics"][metric][field] for r in h) for h in hands.values()
                )
                for field in ("pricing_sd", "pricing_abs", "joint_abs")
            },
        )
    return result


def display(data):
    return "empty" if data is None else f"{data:+.6f}"


def markdown(groups, tail, noise, done):
    primary = next(
        g
        for g in groups
        if (g["generator"], g["stage"], g["scope"], g["band"])
        == ("strong", "first", "all", "all")
    )
    yield "# How much should a long auction count?"
    yield ""
    yield "**" + decision(primary) + "**"
    yield ""
    yield "The primary comparison is exponent 1 minus v2 owner log loss at the first voluntary play after 192-sweep bidding. Lower favors exponent 1. Dividing by the number of scored events instead of its square root reduces the influence of long histories. All individual prices and simulated hands are paired."
    yield ""
    if primary.get("owner"):
        d = contrast(primary, "loss")
        info = primary["owner_support"]
        yield f"The paired difference was **{interval(d)}** on {info['hands']} eligible hands and {info['views']} views. Of these hands, {d['positive']} got worse, {d['negative']} improved and {info['hands'] - d['positive'] - d['negative']} tied."
        yield ""
        yield "| Opening position | Eligible hands out of 24 | Change in loss |"
        yield "|---|---:|---:|"
        for pos, (count, effect) in enumerate(
            zip(info["positions"], d["positions"], strict=True), 1
        ):
            yield f"| {pos} | {count} | {display(effect)} |"
        yield ""
        yield f"Equal-position sensitivity {display(d['even'])}. Leave-one-hand range {d['loo']}. Both redraws qualified for {info['both']} hands."
        if primary["within"]:
            yield f"The mean absolute difference between their redraw effects was {mean(x['spread'] for x in primary['within']):.6f}."
        yield ""
        yield "| Measure | A | U | v2 | Exponent 1 | Change from v2 | Change from A |"
        yield "|---|---:|---:|---:|---:|---:|---:|"
        for key, title in (
            ("loss", "Owner loss at 0.001"),
            ("fine", "At 0.0001"),
            ("coarse", "At 0.01"),
            ("brier", "Owner Brier"),
            ("zero_rate", "True-owner zeros"),
            ("T", "Turned length RPS"),
            ("H", "High-card points RPS"),
        ):
            means = primary["owner" if key in summary.OWNER else "strength"]["means"]
            cols = " | ".join(f"{means[a][key]:.6f}" for a in summary.ARMS)
            yield f"| {title} | {cols} | {interval(contrast(primary, key))} | {interval(contrast(primary, key, 'one-A'))} |"
        yield ""
        for key, title in (("T", "Turned length"), ("H", "High-card points")):
            gain = -contrast(primary, key, "v2-A")["delta"]
            retained = -contrast(primary, key, "one-A")["delta"]
            if gain > 0:
                yield f"{title} retained {retained / gain:.1%} of the v2 improvement over A."
            else:
                yield f"{title} had no positive v2 gain over A to retain."
        yield ""
        for arm in ("v2", "one"):
            diag = primary["diagnostics"][arm]
            yield f"{arm} had median effective sample fraction {diag['ess_median']:.3f}, fifth percentile {diag['ess_fifth']:.3f}, minimum {diag['ess_min']:.3f} and largest single weight {diag['largest_weight']:.3f}."
        yield ""
    yield "## Coverage and controls"
    yield ""
    yield "The 96 independent hands had two compatible redraws each. Strong and shallow bidding used 192 and 12 sweeps. Public bidding was uniform among legal choices. All used Rust A card play. The common column uses only redraws reaching the same stage under all three generators."
    yield ""
    yield "| Generator | Stage | Hands | Owner views | Empty views | Change from v2 | Common change |"
    yield "|---|---|---:|---:|---:|---:|---:|"
    for g in groups:
        if g["band"] != "all" or g["scope"] != "all":
            continue
        common = next(
            c
            for c in groups
            if c["stage"] == g["stage"]
            and c["generator"] == g["generator"]
            and c["scope"] == "common"
            and c["band"] == "all"
        )
        a = interval(contrast(g, "loss")) if g.get("owner") else "empty"
        b = interval(contrast(common, "loss")) if common.get("owner") else "empty"
        yield f"| {g['generator']} | {g['stage']} | {g['owner_support']['hands']} | {g['owner_support']['views']} | {g['empty_views']} | {a} | {b} |"
    yield ""
    yield "Uniform auctions provide a control for voluntary bidding information. Later public actions may still reveal cards. All subgroup comparisons are descriptive."
    yield ""
    yield "## Largest increases in owner loss"
    yield ""
    yield "These are the worst individual views against v2 after averaging the two main banks. Group and repeat details remain in the downloads."
    yield ""
    for r in [x for x in tail if x["reference"] == "v2"][:8]:
        yield f"- {r['id']} · {r['contract']} · {', '.join(r['stages'])} · {r['m']} priced events · {r['delta']:+.6f}"
    yield ""
    yield "## Repeats and costs"
    yield ""
    if "paired-loss" in noise:
        n = noise["paired-loss"]
        yield f"Across {n['hands']} preassigned hands with owner support, changing only pricing seeds shifted the paired loss difference by {n['pricing_abs']:.6f} on average in absolute value. Changing both proposals and pricing shifted it by {n['joint_abs']:.6f}. These are descriptive scales. Only the two regular banks enter main results."
        yield ""
    yield f"The teachers and all proposal calls used {done['visits']:,} tree visits across {done['pairs']:,} bank pairs and 576 trajectories. The ledger bills both copies of A plus both ordered evaluations. U uses the same proposals without extra pricing. Comparisons here do not measure playing strength or elapsed speed."
    yield ""
    yield "Each main loss averages eligible cards or seats inside a bank, then streams within view, then redraws within hand. Intervals use 10,000 paired whole-hand resamples within opening position. Sparse positions may have little measurable variation. Raw diagnostic frequencies pool bank records. Strength estimates include views without uncertain owners."
    yield ""
    yield "[All stages, event bands, uncertainty and reliability](groups.jsonl) · [Per-bank records](banks.jsonl) · [Adverse views](adverse.jsonl) · [Repeat variation](noise.jsonl) · [Registration and support](summary.json)"


def report(root, complete, folder, seal_pin, out):
    source = cost.clean()
    _, views, truth = seal.opened(root, complete, folder, seal_pin, source)
    (done,) = read(root / "complete.json")
    rows = list(values.records(root, views, truth))
    check(len(rows) == done["pairs"], "Missing bank pairs")
    groups = summary.study(rows)
    tail = adverse(rows)
    repeats = summary.noise(rows)
    noise = noise_table(repeats)
    text = "\n".join(markdown(groups, tail, noise, done)) + "\n"
    check(
        out.is_absolute()
        and not any(
            out.resolve().is_relative_to(p.resolve())
            for p in (root, folder, Path.cwd())
        ),
        "Use a fresh external report directory",
    )
    check(
        cost.clean() == source
        and digest(folder / "seal.json") == seal_pin
        and seal.hashes(folder) == read(folder / "seal.json")[0]["hashes"],
        "Changed scoring inputs",
    )
    seal.verified(root, complete)
    check(cost.clean() == source, "Changed reader")
    out.mkdir()
    for name, items in (
        ("groups", groups),
        ("banks", rows),
        ("adverse", tail),
        ("noise", repeats),
    ):
        lines(out / (name + ".jsonl"), items)
    put(
        out / "summary.json",
        dict(
            source=source,
            complete=complete,
            labels=seal_pin,
            collection=done,
            noise=noise,
        ),
    )
    (out / "report.md").write_text(text)
    put(
        out / "seal.json",
        dict(
            source=source, complete=complete, labels=seal_pin, hashes=seal.hashes(out)
        ),
    )
    return digest(out / "seal.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("folder", type=Path)
    p.add_argument("seal_pin")
    p.add_argument("out", type=Path)
    print(report(**vars(p.parse_args())))
