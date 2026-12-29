"""Read-only assessment of the sealed voluntary opening leads."""

import argparse
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest

from . import lead_metrics as metrics
from . import lead_seal as seal
from .lead_cost import clean


def estimate(item):
    if not item:
        return "no scoreable deals"
    result = f"{item['mean']:+.6f}"
    if item["low"] is not None:
        result += f" [{item['low']:+.6f}, {item['high']:+.6f}]"
    return result


def narrative(data):
    yield "# Evidence from a voluntary opening lead"
    total = data["collection"]
    sample = total["coverage"]
    yield f"The 144 auctions yielded {total['complete_deals']} physical openings including {sample['voluntary']} voluntary and {sample['forced']} compulsory leads. Both repeats ran on both branches. All stages together used {total['visits']:,} tree visits."
    yield "The teacher uses 12 sweeps and the control draws a legal physical card uniformly from the same hand. Each hypothetical leader makes one sweep. B uses bidding evidence. S mixes the estimated physical lead probability equally with uniform mass. R uses the raw estimate and returns to B when the bank has no support."
    yield "The primary comparison is S minus B on the teacher branch. Negative values mean lower owner log loss. Loss is in natural log units per uncertain remaining card. Average first across cards in each bank, then repeats, then deals with equal weight. Brackets show descriptive 95% intervals from 10,000 paired whole-deal resamples. Empty sets are counted separately."
    for branch in ("teacher", "uniform"):
        entry = data[branch]
        support = entry["support"]
        yield "## " + branch.title() + " leads"
        yield f"{support['deals']} voluntary deals including {entry['coincident']} coincident cards and {entry['single_group']['deals']} one-group leaders. {entry['forced']['deals']} compulsory deals are identity controls only."
        if not support["banks"]:
            continue
        yield f"{support['hits']} proposals supported the observed group. {support['all_zero']} of {support['banks']} banks had no raw support. The mean bidding weight on misses was {support['mean_miss_mass']:.2%}."
        for which, title in (
            ("full", "All eligible cards"),
            ("common", "Cards eligible on both branches"),
        ):
            group = entry[which]
            yield f"### {title}"
            yield f"{group['deals'] - group['empty']} scored deals and {group['empty']} empty sets."
            if not group.get("arms"):
                continue
            delta = group["smooth_minus_bids"]
            main = delta["log"]
            yield f"**S minus B {estimate(main)}** at 0.001 uniform mass over feasible owners. {main['better']} improved, {main['same']} unchanged and {main['worse']} worsened."
            if main["leave_one_out"]:
                lo, hi = main["leave_one_out"]
                yield f"Omitting one deal at a time gives {lo:+.6f} to {hi:+.6f}."
            yield f"At 0.0001 the contrast was {estimate(delta['fine'])}. At 0.01 it was {estimate(delta['coarse'])}. R minus B was {estimate(group['raw_minus_bids'])} overall and {estimate(group['raw_supported_only'])} using supported repeats only."
            yield (
                "| Arm | Mean loss | Unfloored true-owner zeros | Mean absolute repeat gap |\n|---|---:|---:|---:|\n"
                + "\n".join(
                    f"| {a} | {r['loss']:.6f} | {r['true_owner_zeros']} | {r['repeat_gap']:.6f} |"
                    for a, r in group["arms"].items()
                )
            )
            if main["worst"]:
                yield (
                    "Largest adverse S changes by zero-based deal number were "
                    + ", ".join(
                        f"{r['deal']} ({r['loss']:+.6f})" for r in main["worst"]
                    )
                    + "."
                )
        yield (
            "| Arm | Mean effective sample size | Mean largest weight | Mean visits | Mean visits per effective sample |\n|---|---:|---:|---:|---:|\n"
            + "\n".join(
                f"| {a} | {e['ess']:.2f} | {e['peak']:.2%} | {e['visits']:,.0f} | {e['per_effective']:,.0f} |"
                for a, e in support["effort"].items()
            )
        )
    yield "## Paired control"
    yield f"On common cards the teacher contrast minus the uniform contrast was {estimate(data['teacher_minus_uniform_common'])}. A uniform lead reveals ownership but carries no intended strategy. Investigate any apparent uniform gain before attributing teacher gains to strategic evidence."
    yield "Zeros count card observations across both repeats. Effective sample size measures how widely the normalized weights are spread. Work averages cover all voluntary banks. S and R share the same lead searches and bids. Their costs cannot be added. These diagnostics do not establish decision quality, seat points or speed."


def report(root, complete, truth, pin, out):
    source = clean()
    summary, views, actual = seal.load(root, complete, truth, pin)
    rows = metrics.unpack(root, views, actual)
    data = metrics.summarize(rows, summary)
    ledger = read(root / "ledger.jsonl")
    check(
        summary["visits"]
        == sum(e["spent"] for e in ledger[:2])
        + sum(b["cost"]["visits"] for row in rows for b in row["banks"]),
        "Cost mismatch",
    )
    text = "\n\n".join(narrative(data)) + "\n"
    check(
        clean() == source
        and not any(out.is_relative_to(p) for p in (root, truth, Path.cwd())),
        "Changed reader or unsafe output path",
    )
    check(
        digest(root / "complete.json") == complete
        and digest(root / "ledger.jsonl") == summary["ledger"]
        and digest(root / "freeze.json") == seal.FREEZE
        and digest(truth / "seal.json") == pin
        and seal.hashes(truth) == read(truth / "seal.json")[0]["hashes"]
        and all(e["hashes"] == seal.hashes(root / e["name"]) for e in ledger),
        "Inputs changed while scoring",
    )
    out.mkdir()
    lines(out / "branches.jsonl", rows)
    put(out / "summary.json", data)
    (out / "report.md").write_text(text)
    put(
        out / "manifest.json",
        dict(
            reader=source,
            freeze=seal.FREEZE,
            complete=complete,
            truth=pin,
            hashes=seal.hashes(out),
        ),
    )
    return digest(out / "manifest.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "complete", "truth", "pin", "out"):
        p.add_argument(name, type=Path if name in ("root", "truth", "out") else str)
    a = p.parse_args()
    print(
        report(a.root.resolve(), a.complete, a.truth.resolve(), a.pin, a.out.resolve())
    )
