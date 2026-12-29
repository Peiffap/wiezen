"""Diagnose two inspected strata with an additional A search at v2 sweep count."""

import argparse
import json
from pathlib import Path

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check
from experiments.ordered_study.downside import downside
from experiments.ordered_study.files import lines, put, read, revision, run
from rl.measurement import digest

from .panel import search
from .scoring import grouped, payoff, sensitivity

TARGETS = {"strong": "void", "shallow": "first"}


def selected(c):
    return TARGETS.get(c["generator"]) in c["stages"]


def read_panel(root, info):
    complete = json.loads((root / "complete.json").read_text())
    check(
        all(digest(root / name) == sha for name, sha in complete["files"].items()),
        "Modified archive",
    )
    check(
        json.loads((root / "choices/bank.manifest").read_text())["binary"] == info,
        "Different archive probe",
    )
    choices = grouped(root, "committed")
    outcomes = grouped(root, "settlement")
    alternatives = grouped(root, "alternatives")
    with (
        (root / "choices/bank.in").open() as f,
        (root / "choices/bank.out").open() as g,
    ):
        original = zip(f, blocks(g), strict=True)
        for c in read(root / "panel.jsonl"):
            key = c["id"]
            sealed = choices[key]
            evidence = {}
            for item in sealed:
                src, b = next(original)
                rep, arm, n = item["rep"], item["arm"], item["n"]
                check(
                    src.strip() == search(c, arm, "select", n, 9 + rep), "Wrong stream"
                )
                if selected(c):
                    d = decision(c, b, arm, "select", n)
                    check(
                        all(item[k] == d[k] for k in ("value", "choice", "visits")),
                        "Changed decision",
                    )
                    evidence[rep, arm] = d
            if selected(c):
                check(
                    c["phase"] == "play" and len(evidence) == 4, "Incomplete selection"
                )
                yield c, evidence, outcomes[key], sensitivity(alternatives[key])
        check(next(original, None) is None, "Excess search results")


def components(choices, settlements):
    """Reuse the original representative map, independent prices and repeat pairing."""

    def contrast(x, y):
        records = []
        for k in range(2):
            for name, a in zip((x, y), "AB", strict=True):
                d = choices[k, name]
                records.append(
                    dict(
                        rep=k,
                        arm=a,
                        n=d["draws"],
                        choice=d["choice"],
                        visits=d["visits"],
                        pricing=d["cost"]["outer"][-1],
                    )
                )
        return payoff(records, settlements)

    parts = [contrast(x, y) for x, y in (("A", "N"), ("N", "B"), ("A", "B"))]
    for k in range(2):
        check(
            abs(parts[0]["gains"][k] + parts[1]["gains"][k] - parts[2]["gains"][k])
            < 1e-10,
            "Inconsistent point changes",
        )
    return dict(zip(("count", "evidence", "total"), parts, strict=True))


def compact(d):
    return dict(
        choice=d["choice"],
        n=d["draws"],
        visits=d["visits"],
        evaluations=d["full"],
        eliminated=d["eliminated"],
        counts={a: s[0]["n"] for a, s in d["actions"].items() if a == s[0]["rep"]},
    )


def summarize(rows):
    if not rows:
        return None

    def metric(fn):
        return downside((r["cluster"], fn(r)) for r in rows)

    return dict(
        n=len(rows),
        sweeps=metric(lambda r: r["total"]["sweeps"]),
        reduced=sum(r["total"]["sweeps"] < 96 for r in rows),
        same=sum(r["total"]["sweeps"] == 96 for r in rows),
        extended=sum(r["total"]["sweeps"] > 96 for r in rows),
        **{
            k: dict(
                gain=metric(lambda r: r[k]["gain"]),
                changed=metric(lambda r: r[k]["flips"]),
            )
            for k in ("count", "evidence", "total")
        },
    )


def launch(study, dest):
    info = json.loads((study / "probe.json").read_text())
    cases = [
        row for i in range(4) for row in read_panel(study / f"assessment-0{i}", info)
    ]
    names = {c["id"] for c, *_ in cases}
    check(
        len(cases) == len(names) == 171
        and "261-5-shallow-6" in names
        and sum(c["generator"] == "strong" for c, *_ in cases) == 70,
        "Wrong post hoc panel",
    )
    dest.mkdir()
    put(
        dest / "source.json",
        dict(
            probe=info,
            harness=revision(),
            sources=[
                digest(study / f"assessment-0{i}/complete.json") for i in range(4)
            ],
        ),
    )
    plan = [
        search(c, "A", "select", d[k, "B"]["draws"], 9 + k)
        for c, d, *_ in cases
        for k in (0, 1)
    ]
    path = run(study, dest, "bank", plan)
    rows = []
    with path.open() as f:
        raw = blocks(f)
        for c, d, settlements, tag in cases:
            for k in (0, 1):
                n = d[k, "B"]["draws"]
                d[k, "N"] = decision(c, next(raw), "A", "select", n)
                check(d[k, "A"]["draws"] == 96, "Wrong control")
                if n == 96:
                    check(d[k, "N"] == d[k, "A"], "A did not reproduce")
            result = components(d, settlements)
            rows.append(
                dict(
                    id=c["id"],
                    cluster=c["cluster"],
                    generator=c["generator"],
                    contract=c["contract"],
                    played=c["played"],
                    prefix=c["prefix"],
                    sensitive=tag["sensitive"],
                    observation=c["observation"],
                    repeats=[
                        {a: compact(d[k, a]) for a in ("A", "N", "B")} for k in (0, 1)
                    ],
                    **result,
                )
            )
        check(next(raw, None) is None, "Extra decisions")
    lines(dest / "cases.jsonl", rows)
    summary = {}
    previous = json.loads((study / "summary.json").read_text())
    for arm, stage in TARGETS.items():
        subset = [r for r in rows if r["generator"] == arm]
        section = {
            name: summarize(
                [r for r in subset if flag is None or flag == r["sensitive"]]
            )
            for name, flag in (("all", None), ("sensitive", True), ("other", False))
        }
        check(
            section["all"]["total"]["gain"] == previous["stages"][stage][arm]["gain"],
            "Original estimate changed",
        )
        summary[arm] = section
    put(dest / "effects.json", summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    launch(args.study, args.destination)
