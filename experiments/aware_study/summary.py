"""Cross-policy comparisons on the sealed natural teacher series."""

import argparse
import json
from pathlib import Path

from experiments import aware_report, aware_review
from experiments.ordered_measure import check, estimate
from experiments.ordered_study.files import put, read

from .panel import LAYOUTS, PURE, N
from .run import STAGES, verify


def rates(games):
    """Report natural exposure per layout, including zero and forced cases."""
    result = {}
    for name in LAYOUTS:
        tables = [g for g in games if g["layout"] == name]
        keys = {(g["deal"], g["rep"]) for g in tables}
        check(
            len(keys) == len(tables) == 2 * N and {r for d, r in keys} == {0, 1},
            "Incomplete layout",
        )

        def flags(g):
            steps = g["steps"]
            bids = [s for s in steps if s["phase"] in ("Auction", "Alone")]
            return [
                int(g["status"] == "redeal"),
                int(any("54" in s["menu"] for s in bids)),
                int(any(s["action"] == "54" for s in bids)),
                int(any(s["phase"] == "Alone" and s["groups"] > 1 for s in bids)),
                int(any(s["action"] == "80" for s in bids)),
                int(g["status"] == "lead" and steps[-1]["groups"] == 1),
                g["visits"],
            ]

        result[name] = estimate((g["deal"], flags(g)) for g in tables)
    return result


def drift(choices):
    """Each matched view has two paired selections. Keep the two streams separate."""
    arms = ("G0", "G1", "G2")
    signals = []
    for group in zip(*(choices[a] for a in arms), strict=True):
        check(
            len(
                {
                    (v["deal"], v["prefix"], v["view"], v["actor"], tuple(v["prices"]))
                    for v in group
                }
            )
            == 1,
            "Unpaired choices",
        )
        x, y, z = [v["choice"] for v in group]
        p, q, r = [v["proxies"][4]["p"] for v in group]
        signals.append(
            (
                group[0],
                [
                    int(x != y),
                    int(y != z),
                    int(x != y and x == z),
                    aware_report.distance(p, q),
                    aware_report.distance(q, r),
                ],
            )
        )
    return aware_report.aggregate(signals)


def quality(choices, reviews):
    """Independent reviewed changes against v2, keeping all agreements."""
    result = {}
    for name, rows in reviews.items():
        data = aware_review.compare(choices, rows)
        result[name] = {a: d["summary"] for a, d in data.items()}
    return result


def work(rows):
    return aware_report.aggregate(
        (
            r,
            [
                r["work"]["visits"],
                r["work"]["standalone"],
                r["ess"],
                r["work"]["outer_calls"],
                r["work"]["outer_missing"],
                r["work"]["inner_calls"],
                r["work"]["inner_missing"],
            ],
        )
        for r in rows
    )


def assess(root):
    sha = json.loads((root / "source.json").read_text())["sha"]
    stages = {name: verify(root, name, sha)["visits"] for name in STAGES}
    parents = [
        [x[0] for x in aware_report.sources(root / name / "review.in")]
        for name in STAGES[:2]
    ]

    def load(name, arm):
        source = aware_report.sources(root / name / "review.in")
        inherited = {"G1": parents[0], "G2": parents[0] + parents[1]}.get(arm, [])
        return aware_report.parse(root / name / f"{arm}.out", arm, source, inherited)

    choices = {a: load("choices", a) for a in PURE}
    reviews = {a: load("review", a) for a in ("A", "V2")}
    for arm, rows in choices.items():
        for r, v in zip(rows, choices["V2"], strict=True):
            check(
                all(r[k] == v[k] for k in ("deal", "prefix", "actor", "view"))
                and list(r["prices"]) == list(v["prices"]),
                "Inconsistent matched menu",
            )
    result = dict(
        binary=sha,
        visits=stages,
        fit=[dict(labels=len(x), deals=len({y[0] for y in x})) for x in parents],
        rates=rates(read(root / "tables/games.jsonl")),
        views=len(choices["A"]) // 2,
        drift=drift(choices),
        work={a: work(v) for a, v in choices.items()},
        performance=quality(choices, reviews),
        forecasts={n: aware_report.compare(choices, n) for n in (1, 4)},
    )
    put(root / "results.json", result)
    return result


def format_result(result):
    def interval(v, k):
        if v["low"] is None:
            return f"{v['mean'][k]:.3f} (one deal)"
        return f"{v['mean'][k]:.3f} [{v['low'][k]:.3f}, {v['high'][k]:.3f}]"

    def table(headers, rows):
        return (
            "\n"
            + " | ".join(headers)
            + "\n"
            + " | ".join("---" for _ in headers)
            + "\n"
            + "".join(" | ".join(r) + "\n" for r in rows)
            + "\n"
        )

    text = f"""# Learning from previous auctions

Eight held-apart synthetic deals, two independent repeats and nine seat layouts. Every bid uses eight sweeps over the full menu at effort two. All seats use the same Rust A policy for exchanges and first leads. Outcomes describe exposure, with no full-game score. A uses its reference discount, V2 prices public bids, G0 adds history to private responses, and G1 and G2 transfer observations from a frozen earlier generation. A mixed layout lists seats one and two first. Intervals use 10,000 whole-deal resamples. No setting is selected on these data.

G0 and G1 supplied {result["fit"][0]["labels"]} and {result["fit"][1]["labels"]} labels respectively on two disjoint sets of eight fit deals. The matched panel contains {result["views"]} unique later decisions including unjoined offers. Every reported forecast and counterfactual choice on that panel used a separate stream.

## Natural trajectories

Rates use every game. A selected join can be displaced. An offer is counted when a legal menu contains a join. An acceptance concerns a separate unjoined decision.
"""
    text += table(
        [
            "Layout",
            "Redeal",
            "Join offered",
            "Join chosen",
            "Alone available",
            "Accepted",
            "Forced lead",
        ],
        ([k, *[f"{x:.1%}" for x in v["mean"][:6]]] for k, v in result["rates"].items()),
    )
    text += "## Matched forecasts and choices\n\nPositive log changes favor transfer. The reference forecast is the original four-world v2 proxy on the same actor view. Forecasts predict independent choices. Zero support means that menu reverted to the original forecast.\n"
    f = result["forecasts"][4]
    text += table(
        ["Actual choices", "G1 log change", "G2 log change"],
        ([a, *[interval(f[g]["cross"][a], 2) for g in ("G1", "G2")]] for a in PURE),
    )
    text += "Independent 128-sweep reviews at effort four measure seat point changes from V2, including agreements. Actor choices are made at equal sweeps, with different work. A lower repeat change means a more stable selection.\n"
    text += table(
        ["Player", "A review", "V2 review", "Repeat change", "Mean visits", "Mean ESS"],
        (
            [
                a,
                *[interval(result["performance"][v][a], 1) for v in ("A", "V2")],
                interval(f[a]["repeat"], 0),
                f"{result['work'][a]['mean'][0]:,.0f}",
                f"{result['work'][a]['mean'][2]:.2f}",
            ]
            for a in PURE
        ),
    )
    text += "## Drift and support\n\n"
    text += f"G0 to G1 changed {interval(result['drift'], 0)} of decisions and G1 to G2 changed {interval(result['drift'], 1)}. A switch followed by a return occurred on {interval(result['drift'], 2)}. Returning to a previous choice alone does not establish a cycle.\n\n"
    for a in ("G1", "G2"):
        text += f"{a} matched-menu fallback on four-world and one-world standalone forecasts was {f[a]['support']['mean'][2]:.1%} and {result['forecasts'][1][a]['support']['mean'][2]:.1%}.\n\n"
    text += (
        f"Probe SHA-256 {result['binary']}. [All estimates and costs](results.json)\n"
    )
    return text


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    root = p.parse_args().root
    with (root / "report.md").open("x") as f:
        f.write(format_result(assess(root)))
