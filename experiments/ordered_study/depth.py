"""Fixed-width depth comparison on an existing independent review panel."""

import json
from statistics import mean

from experiments.ordered_decisions import decision
from experiments.ordered_measure import bank, blocks, check, labels, score
from rl.measurement import digest

from .files import lines, position, read, run, stream
from .panels import case
from .reviews import parse


def job(study, folder, kind, inputs):
    f = folder / (kind + ".in")
    inputs = list(inputs)
    if f.exists():
        check(f.read_text().splitlines() == inputs, "Changed job")
        m = json.loads((folder / (kind + ".manifest")).read_text())
        o = json.loads((folder / (kind + ".done")).read_text())
        out = folder / (kind + ".out")
        check(
            digest(f) == m["source"]
            and m["binary"] == json.loads((study / "probe.json").read_text())
            and digest(out) == o["output"],
            "Malformed output",
        )
        return out
    folder.mkdir(exist_ok=True)
    return run(study, folder, kind, inputs)


def search(c, rep, n, effort, domain, arm="B"):
    seed = stream(c, domain, rep)
    return f"{position(c)} paired {n} {seed} {seed ^ 0x2FEE8749D38D86B4} {effort} 2 2 0.05 0.5 {arm} select 4 0 0"


def controls(study, source, native):
    root = study / "gate"
    controls = []
    for i in range(128):
        seed = (0xD981 << 48) + i
        v = native.position_view(seed, [])
        if 53 in v[2] and len(v[2]) >= 27:
            controls.append(
                dict(case(native, seed, v, "opening", "control"), id=f"{seed:016x}-0")
            )
        if len(controls) == 4:
            break
    check(len(controls) == 4, "Missing unrestricted openings")
    sample = source / "preflight"
    cs = read(sample / "panel.jsonl")
    old = [r for r in parse(sample / "select", cs) if r["arm"] == "A"]
    check(len(old) == 48 == 2 * len(cs), "Missing control panel")
    index = {c["id"]: c for c in cs}
    cmds = [search(index[r["id"]], r["rep"], 8, 4, 0xD989, "A") for r in old]
    cmds += [search(c, 0, 24, e, 0xD9A0) for c in controls for e in (4, 16)]
    output = iter(blocks(job(study, root, "bank", cmds).open()))
    for r in old:
        row = decision(index[r["id"]], next(output), "A", "select", 8)
        check(all(row[k] == r[k] for k in row), "A parity")
    for c in controls:
        a, b = [decision(c, next(output), "B", "select", 24) for _ in range(2)]
        check(a == b and a["cost"]["outer"][-1] == 0, "Empty prefix changed search")
    check(next(output, None) is None, "Extra control records")
    if not (root / "passed").exists():
        (root / "passed").touch()
        print(
            f"Relative v2 depth gate passed {len(old)} exact A reproductions and four empty-opening controls."
        )


def save(path, rows):
    if path.exists():
        check(read(path) == rows, "Changed allocation or panel")
    else:
        lines(path, rows)


def reviewers(folder, cases):
    out = {}
    for arm, sub in (("A", "review"), ("B", "ordered_review")):
        path = folder / sub
        m = json.loads((path / "bank.manifest").read_text())
        check(
            m["binary"] == json.loads((folder.parent / "probe.json").read_text())
            and digest(path / "bank.in") == m["source"]
            and digest(path / "bank.out")
            == json.loads((path / "bank.done").read_text())["output"],
            "Reviewer identity",
        )
        rows = parse(path, cases)
        for c in cases:
            rv = sorted([r for r in rows if r["id"] == c["id"]], key=lambda r: r["rep"])
            check(
                len(rv) == 2
                and all(
                    r["arm"] == arm
                    and r["draws"] == 512
                    and r["mode"] == "review"
                    and r["stream"] == stream(c, 0xD98A, k)
                    for k, r in enumerate(rv)
                ),
                "Review mismatch",
            )
            out[c["id"], arm] = rv
    return out


def pilot(root, cases):
    plan = [
        (c, e) for i, c in enumerate(cases) for e in ((4, 16) if i % 2 else (16, 4))
    ]
    file = job(
        root.parent,
        root / "pilot",
        "bank",
        (search(c, 0, 96, e, 0xD9A0) for c, e in plan),
    )
    cost = {}
    for (c, e), b in zip(plan, blocks(file.open()), strict=True):
        cost[c["id"], e] = decision(c, b, "B", "select", 96)["visits"]
    allocation = []
    for c in cases:
        a, b = [cost[c["id"], e] for e in (4, 16)]
        check(a > 0 and b > 0, "No pilot work")
        allocation.append(
            dict(id=c["id"], v4=a, v16=b, count=max(2, min(192, round(96 * a / b))))
        )
    save(root / "allocation.jsonl", allocation)
    return allocation


def measure(root, cases, allocation, rv):
    plan = []
    for i, (c, x) in enumerate(zip(cases, allocation, strict=True)):
        for k in (0, 1):
            arms = [(4, 96), (16, 96)]
            if x["count"] != 96:
                arms.append((16, x["count"]))
            for e, n in arms[:: 1 if (i + k) % 2 else -1]:
                plan.append((c, k, e, n))
    file = job(
        root.parent,
        root / "selection",
        "bank",
        (search(c, k, n, e, 0xD9A1) for c, k, e, n in plan),
    )
    choices = {}
    for (c, k, e, n), b in zip(plan, blocks(file.open()), strict=True):
        choices[c["id"], k, e, n] = decision(c, b, "B", "select", n)
    file = job(
        root.parent,
        root / "forecast",
        "bank",
        (
            f"{position(c)} outer {n} {stream(c, 0xD9A2, k)} {stream(c, 0xD9A3, k)} {e} 2 2 0.05 0.5"
            for c, k, e, n in plan
        ),
    )
    truth = job(root.parent, root / "labels", "labels", map(position, cases))
    ts = {
        c["id"]: labels(c, b) for c, b in zip(cases, blocks(truth.open()), strict=True)
    }
    rows = {}
    keys = {}
    for (c, k, e, n), b in zip(plan, blocks(file.open()), strict=True):
        id = c["id"]
        f = bank(c, b, n)
        old = keys.setdefault((id, k), f["keys"])
        shared = min(n, len(old))
        check(old[:shared] == f["keys"][:shared], "Unequal proposals")
        if len(old) < n:
            keys[id, k] = f["keys"]
        forecasts = score(c, f, ts[id])
        y = choices[id, k, e, n]
        stages = y["actions"][y["choice"]]
        last = stages[max(stages)]
        result = dict(
            id=id,
            stage=c["stages"][0],
            seed=c["seed"],
            cohort=c["cohort"],
            played=c["played"],
            contract=c["contract"],
            rep=k,
            depth=e,
            n=n,
            visits=y["visits"],
            pricing=y["cost"]["outer"][-1],
            choice=y["choice"],
            value=y["value"],
            full=y["full"],
            final_n=last["n"],
            ess=last["ess"],
            bank=forecasts["B"],
            cards=forecasts["cards"],
        )
        for arm in "AB":
            reviews = rv[id, arm]
            vals = [r["actions"][y["choice"]][0]["value"] for r in reviews]
            favorite = [
                r["actions"][o["choice"]][0]["value"]
                for r, o in zip(reviews, reviews[::-1])
            ]
            result[arm] = dict(prices=vals, loss=mean(favorite) - mean(vals))
        rows[id, k, e, n] = result
    ordered = [
        dict(rows[c["id"], k, e, n], policy=label)
        for c, x in zip(cases, allocation)
        for k in (0, 1)
        for label, e, n in (
            ("four", 4, 96),
            ("sixteen", 16, x["count"]),
            ("fixed", 16, 96),
        )
    ]
    save(root / "scores.jsonl", ordered)
    print(
        f"v2 depth {root.name} reconciled {len(cases)} paired decisions, two streams, both reviewers and separate matched owner banks."
    )


def compare(study, folder):
    check((study / "gate/passed").exists(), "Unverified build")
    check(folder.name.startswith("price-"), "Use a paired review directory")
    root = study / folder.name.removeprefix("price-")
    check(
        root.parent == study and root.name not in (".", "..", "gate"), "Invalid batch"
    )
    root.mkdir(exist_ok=True)
    cases = read(folder / "panel.jsonl")
    used = {
        r["id"]
        for p in study.glob("*/panel.jsonl")
        if p.parent != root
        for r in read(p)
    }
    check(cases and not any(c["id"] in used for c in cases), "Empty or repeated panel")
    save(root / "panel.jsonl", cases)
    rv = reviewers(folder, cases)
    alloc = pilot(root, cases)
    measure(root, cases, alloc, rv)
