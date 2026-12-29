"""Read the verified forecast and truth seals. Never call a native driver."""

import argparse
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put
from rl.measurement import digest

from .responder_checks import ARMS
from .responder_metrics import EFFORTS, summarize, unpack
from .responder_seal import FREEZE, clean_revision, load


def estimate(m):
    ci = m["ci"]
    suffix = f" [{ci[0]:+.5f}, {ci[1]:+.5f}]" if ci else ""
    return f"{m['mean']:+.5f}" + suffix


def narrative(summary):
    support = summary["collection"]["support"]
    yield "# Private replies to an opening Vraag"
    primary = summary["4"]["all"]["scores"]
    yield f"**Four-world join disagreement changed by {estimate(primary['delta_base.join'])} against the original teacher, and by {estimate(primary['delta_base.repeat_join'])} against three new choices per offer.**"
    yield f"{support['deals']} starts, {support['openers']} retained opening hands, {support['offers']} offers on {summary['4']['all']['hands']} hands. All native calls together used {summary['collection']['visits']:,} tree visits. Original decisions use Rust A at 192 sweeps. The labels describe this finite teacher’s behavior."
    yield "The main comparison is the change in disagreement on whether to join, conditioned minus baseline at four worlds. Negative differences favor conditioning. Each opening hand has equal weight after averaging individual stream losses per offer and offers per hand. Brackets give descriptive 95% intervals from 10,000 paired opening-hand resamples."
    yield "Baseline uses unweighted deals. Unit checks the same calculation with constant weights. Conditioned weights the responder’s sampled deals using earlier actions. Independent uses weights from a separate sample. A forecast is a deterministic choice for each stream. The teacher can also change its choice when given a new stream."
    for n in EFFORTS:
        part = summary[str(n)]
        scores = part["all"]["scores"]
        yield f"## {n} worlds × {2 if n == 4 else 3} nested width"
        yield "| Arm | Join disagreement | Against repeats | False join | Miss | Any action mismatch | Mean ESS | Mean visits |"
        yield "|---|---:|---:|---:|---:|---:|---:|---:|"
        for arm in ARMS:
            yield (
                "| "
                + arm
                + " | "
                + " | ".join(
                    f"{scores[arm + '.' + key]['mean']:.4f}"
                    for key in (
                        "join",
                        "repeat_join",
                        "false_join",
                        "miss",
                        "action",
                        "ess",
                        "visits",
                    )
                )
                + " |"
            )
        yield "False joins and misses are fractions of all offers under the same weighting. ESS is the effective number of weighted draws. Work includes likelihood scoring. Both depth and width change between efforts."
        yield "| Conditioned minus | Original join mismatch | Repeat join mismatch | Full action | Turned-suit loss | High-card loss |"
        yield "|---|---:|---:|---:|---:|---:|"
        for control in ("base", "independent"):
            yield (
                "| "
                + control
                + " | "
                + " | ".join(
                    estimate(scores["delta_" + control + "." + key])
                    for key in ("join", "repeat_join", "action", "T", "H")
                )
                + " |"
            )
        leave = scores["delta_base.join"]["omit"]
        if leave:
            yield f"Leaving one opener out at a time gives {leave[0]:+.5f} to {leave[1]:+.5f} for the original join contrast."
        yield f"Teacher pairwise join disagreement was {scores['teacher_join']['mean']:.4f} across all four choices and {scores['repeat_teacher_join']['mean']:.4f} among the three independent labels. The original join fraction was {scores['observed']['mean']:.4f}. Ranked losses compare distributions against the original asker’s hand. Each threshold contributes one squared cumulative probability error."
        yield "### Weight concentration and decision stability"
        yield "| Arm | Mean largest weight share | Mean scoring visits | Join changes between streams | Mean join margin | Exact margin ties |"
        yield "|---|---:|---:|---:|---:|---:|"
        for arm in ARMS:
            yield (
                "| "
                + arm
                + " | "
                + " | ".join(
                    f"{scores[arm + '.' + field]['mean']:.4f}"
                    for field in (
                        "max_share",
                        "score_visits",
                        "seed_disagreement",
                        "margin",
                        "ties",
                    )
                )
                + " |"
            )
        yield "### Conditioned minus baseline by forecast stream and independent teacher"
        yield "| Forecast stream | Repeat 1 | Repeat 2 | Repeat 3 |"
        yield "|---|---:|---:|---:|"
        for i in range(3):
            yield (
                f"| {i + 1} | "
                + " | ".join(
                    estimate(scores[f"delta_base.pair_{i}_{j}"]) for j in (1, 2, 3)
                )
                + " |"
            )
        rank = part["margin"]["rank"]
        if rank:
            yield (
                f"Within matched ordered prefixes and menus, {rank['comparisons']} join versus nonjoin comparisons involved {rank['clusters']} opening hands. Mean margins ranked the joining responder higher at rates "
                + ", ".join(
                    f"{a} {v:.4f}" for a, v in zip(ARMS, rank["rates"], strict=True)
                )
                + ". Each distinct ordered hand pair receives equal weight. Ties count half."
            )
        else:
            yield "No matched cross-hand margin comparison had both classes."
        yield "| Slice | Hands | Offers | Original join change | Repeat join change |"
        yield "|---|---:|---:|---:|---:|"
        for key in ("actor", "asker", "order"):
            for value, group in part[key].items():
                name = {
                    "actor": "Responder seat",
                    "asker": "Asker seat",
                    "order": "Offer",
                }[key]
                if not group:
                    yield f"| {name} {value} | 0 | 0 | — | — |"
                    continue
                g = group["scores"]
                yield f"| {name} {value} | {group['hands']} | {group['offers']} | {g['delta_base.join']['mean']:+.4f} | {g['delta_base.repeat_join']['mean']:+.4f} |"
        if part["adverse"]:
            worst = part["adverse"][0]
            yield f"{len(part['adverse'])} views showed more join errors against either the original or the repeat labels. The highest original change among them was {worst['original']:+.4f} on opening hand {worst['cluster']}, turn {worst['turn']} (repeat change {worst['repeats']:+.4f})."
        else:
            yield "No view had a higher join disagreement against either set of labels."
    yield "## Scope"
    yield "Costs differ across arms. This comparison measures teacher agreement and hidden-hand forecasts. Playing strength and point gains require separate matched-budget decisions and paired continuations. All subgroups are descriptive."
    yield "[Every offer and stream](offers.jsonl) · [Losses, ranks, support, intervals, adverse cases and pins](summary.json)"


def report(root, complete, truth, pin, out):
    source = clean_revision()
    offers, facts, collection = load(root, complete, truth, pin)
    rows = list(unpack(root, offers, facts))
    result = dict(
        collection=collection,
        complete=complete,
        truth=pin,
        reader=source,
        freeze=FREEZE,
    )
    for n in EFFORTS:
        result[str(n)] = summarize(rows, n)
    check(clean_revision() == source, "Reader changed during scoring")
    out.mkdir()
    lines(out / "offers.jsonl", rows)
    put(out / "summary.json", result)
    paragraphs = []
    for line in narrative(result):
        if line.startswith("|") and paragraphs and paragraphs[-1].startswith("|"):
            paragraphs[-1] += "\n" + line
        else:
            paragraphs.append(line)
    (out / "report.md").write_text("\n\n".join(paragraphs) + "\n")
    put(out / "hashes.json", {p.name: digest(p) for p in sorted(out.iterdir())})
    return digest(out / "hashes.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("truth", type=Path)
    p.add_argument("pin")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    print(report(args.root.resolve(), args.complete, args.truth, args.pin, args.out))
