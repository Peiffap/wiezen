"""One fixed native workload at a time. Seal actions before labels or evaluation."""

import json
from collections import Counter
from pathlib import Path

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check
from experiments.ordered_study.depth import job, save
from experiments.ordered_study.files import put, revision, stamp
from rl.measurement import digest

from . import panel


def searches(study, root, name, plan):
    path = job(
        study,
        root / name,
        "bank",
        (panel.search(c, a, m, n, w, alt) for c, a, m, n, w, alt in plan),
    )
    with path.open() as f:
        for (c, a, m, n, w, alt), block in zip(plan, blocks(f), strict=True):
            result = decision(c, block, a, m, n)
            if m == "fixed":
                check(
                    not result["confirmations"]
                    and all(
                        list(v) == [0] and v[0]["n"] == n
                        for v in result["actions"].values()
                    ),
                    "Partial fixed menu",
                )
            yield result


def invariance(study, root, cases):
    first = {}
    for c in cases:
        for stage in c["stages"]:
            first.setdefault(stage, c)
    plan = [(c, arm, alt) for c in first.values() for arm in "AB" for alt in (None, 0)]
    path = job(
        study,
        root / "invariance",
        "bank",
        (panel.search(c, arm, "select", 96, 9, alt) for c, arm, alt in plan),
    )
    with path.open() as f:
        last = None
        for (_, arm, alt), block in zip(plan, blocks(f), strict=True):
            if alt is None:
                last = block
            else:
                check(
                    last[0][2:] == block[0][2:] and last[1:] == block[1:],
                    f"Hidden redraw affected {arm} selection",
                )
    return len(plan) // 2


def effort(a, b):
    check(min(a, b) >= 0, "Negative work")
    return max(2, round(96 * a / b)) if a and b else 96


def allocation(study, root, cases):
    plan = [
        (c, a, "select", 96, 8, None)
        for i, c in enumerate(cases)
        for a in ("AB" if i % 2 else "BA")
    ]
    costs = {}
    for (c, arm, *_), r in zip(plan, searches(study, root, "cost", plan), strict=True):
        costs[c["id"], arm] = r["visits"]
    result = []
    for c in cases:
        a, b = [costs[c["id"], arm] for arm in "AB"]
        result.append(
            dict(id=c["id"], a=a, b=b, n=effort(a, b), matchable=min(a, b) > 0)
        )
    save(root / "allocation.jsonl", result)
    return result


def select(study, root, cases, design):
    plan = [
        (c, a, "select", 96 if a == "A" else x["n"], 9 + k, None)
        for i, (c, x) in enumerate(zip(cases, design, strict=True))
        for k in (0, 1)
        for a in ("AB" if (i + k) % 2 else "BA")
    ]
    data = []
    for (c, arm, _, n, w, _), s in zip(
        plan, searches(study, root, "choices", plan), strict=True
    ):
        stages = s["actions"][s["choice"]]
        data.append(
            dict(
                id=c["id"],
                arm=arm,
                rep=w - 9,
                n=n,
                choice=s["choice"],
                value=s["value"],
                visits=s["visits"],
                pricing=s["cost"]["outer"][-1],
                ess=stages[max(stages)]["ess"],
            )
        )
    save(root / "committed.jsonl", data)
    return sum(r["visits"] for r in data)


def fixed(study, root, cases, alternate):
    plan = [
        (c, "A", "fixed", 16 if alternate else 32, (4 if alternate else 6) + k, alt)
        for c in cases
        for alt in ((0, 1) if alternate else (None,))
        for k in (0, 1)
    ]
    name = "alternatives" if alternate else "settlement"
    records = []
    for (c, _, _, _, w, alt), r in zip(
        plan, searches(study, root, name, plan), strict=True
    ):
        records.append(
            dict(
                id=c["id"],
                rep=w % 2,
                alternate=alt,
                choice=r["choice"],
                visits=r["visits"],
                values={str(a): v[0]["value"] for a, v in r["actions"].items()},
                reps={str(a): v[0]["rep"] for a, v in r["actions"].items()},
            )
        )
    save(root / (name + ".jsonl"), records)
    return sum(r["visits"] for r in records)


def run(study: Path, name, start, count, worlds, *, teacher_only=False):
    check(name and Path(name).name == name and name not in (".", ".."), "Invalid batch")
    info = json.loads((study / "probe.json").read_text())
    check(digest(study / "probe") == info["sha"], "Changed native binary")
    root = study / name
    root.mkdir(exist_ok=True)
    check(not (root / "complete.json").exists(), "Finished batch")
    requests = list(panel.designs(start, count, worlds))
    save(root / "requests.jsonl", requests)
    teacher = job(study, root / "teacher", "mechanism", [r["text"] for r in requests])
    games, cases = panel.parse(teacher.read_text(), requests)
    save(root / "games.jsonl", games)
    save(root / "panel.jsonl", cases)
    costs = dict(
        games=len(games),
        views=len(cases),
        teacher=sum(g["visits"] for g in games),
        stages=Counter(s for c in cases for s in c["stages"]),
    )
    print(stamp(), name, costs, flush=True)
    check(cases, "No eligible roots")
    if teacher_only:
        return
    costs["invariance"] = invariance(study, root, cases)
    job(study, root / "forecast", "bank", map(panel.bank_input, cases))
    design = allocation(study, root, cases)
    costs["pilot"] = sum(r["a"] + r["b"] for r in design)
    costs["decisions"] = select(study, root, cases, design)
    print(stamp(), name, "choices sealed", costs["decisions"], flush=True)
    costs["sensitivity"] = fixed(study, root, cases, True)
    costs["continuations"] = fixed(study, root, cases, False)
    job(study, root / "truth", "labels", map(panel.position, cases))
    costs["end"] = stamp()
    costs["harness"] = revision()
    costs["files"] = {
        str(p.relative_to(root)): digest(p)
        for pattern in ("*.jsonl", "*/*.out", "*/*.manifest", "*/*.in")
        for p in sorted(root.glob(pattern))
    }
    put(root / "complete.json", costs)
    print(
        stamp(),
        name,
        "completed",
        costs["sensitivity"],
        costs["continuations"],
        flush=True,
    )
