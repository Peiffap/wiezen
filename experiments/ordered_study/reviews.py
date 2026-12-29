"""Frozen paired decisions, common exhaustive reviews and control identities."""

import math
from statistics import mean

from experiments.ordered_decisions import decision, price
from experiments.ordered_measure import blocks, check

from .files import lines, position, read, run, stream


def inputs(c, mode, rep, n, arms):
    domain = {"select": 0xD989, "review": 0xD98A}[mode]
    seed = stream(c, domain, rep)
    likelihood = seed ^ 0x2FEE8749D38D86B4
    for arm in arms if (rep + int(c["id"][:16], 16)) % 2 == 0 else arms[::-1]:
        policy = arm if arm != "constant" else "B"
        mixture = "1" if arm == "constant" else "0.05"
        yield dict(
            id=c["id"],
            seed=seed,
            arm=arm,
            policy=policy,
            rep=rep,
            n=n,
            mode=mode,
            text=f"{position(c)} paired {n} {seed} {likelihood} 4 2 2 {mixture} 0.5 {policy} {mode} 4 0 0",
        )


def parse(folder, cases):
    index = read(folder / "instructions.jsonl")
    lookup = {c["id"]: c for c in cases}
    rows = []
    for cmd, block in zip(index, blocks((folder / "bank.out").open()), strict=True):
        case = lookup[cmd["id"]]
        row = decision(case, block, cmd["policy"], cmd["mode"], cmd["n"])
        rows.append(
            dict(
                row,
                id=case["id"],
                seed=case["seed"],
                stream=cmd["seed"],
                arm=cmd["arm"],
                rep=cmd["rep"],
            )
        )
    return rows


def equal(x, y):
    if isinstance(x, dict):
        return (
            isinstance(y, dict)
            and x.keys() == y.keys()
            and all(equal(x[k], y[k]) for k in x)
        )
    if isinstance(x, float):
        return y is not None and math.isclose(x, y, abs_tol=1e-8)
    return x == y


def preflight(rows, off):
    lookup = {(r["id"], r["rep"], r["arm"]): r for r in rows}
    for ref in off:
        key = ref["id"], ref["rep"]
        a = lookup[*key, "A"]
        for field in (
            "choice",
            "value",
            "positive",
            "visits",
            "full",
            "draws",
            "eliminated",
            "grouped",
            "confirmations",
        ):
            check(
                equal(a[field], ref[field]), f"{key} {field} {a[field]} vs {ref[field]}"
            )
        for act, ev, n in ref["actions"]:
            st = a["actions"][act]
            check(
                equal(st[max(st)]["value"], ev) and st[max(st)]["n"] == n,
                f"action {key} {act}",
            )
        u = lookup[*key, "U"]
        ctrl = lookup[*key, "constant"]
        for field in (
            "choice",
            "value",
            "positive",
            "actions",
            "comparisons",
            "full",
            "draws",
            "eliminated",
            "grouped",
            "confirmations",
        ):
            check(
                equal(u[field], ctrl[field]),
                f"{key} {field} uniform vs constant mismatch",
            )
    check(len(lookup) == len(rows) == len(off) * 4, "Incomplete preflight")
    print(
        f"Preflight passed {len(off)} paired A vs pinned Rust A and U vs constant comparisons, including action prices, stage allocation and A visits."
    )


def execute(study, folder, cases, mode, n, arms):
    folder.mkdir()
    specs = [
        cmd for c in cases for i in range(2) for cmd in inputs(c, mode, i, n, arms)
    ]
    lines(folder / "instructions.jsonl", specs)
    run(study, folder, "bank", [s["text"] for s in specs])
    return parse(folder, cases)


def baseline(native, folder, cases):
    out = folder / "off.jsonl"
    with out.open("x") as f:
        import json

        for c in cases:
            for i in range(2):
                seed = stream(c, 0xD989, i)
                result = native.position_search(
                    c["seed"],
                    c["prefix"],
                    c["observation"],
                    "rust_a",
                    1,
                    seed,
                    8,
                    comparisons=True,
                    trace_bids=True,
                )
                print(
                    json.dumps(
                        dict(result, id=c["id"], rep=i, stream=seed), allow_nan=False
                    ),
                    file=f,
                    flush=True,
                )
    return read(out)


def select(study, cohort, blocks):
    cases = []
    for p in sorted(study.glob("*/accepted")):
        cases.extend(c for c in read(p.parent / "panel.jsonl") if c["cohort"] == cohort)
    prior = {c["id"] for f in study.glob("price-*/panel.jsonl") for c in read(f)}
    cases = [c for c in cases if c["id"] not in prior]
    cases.sort(key=lambda c: (c["seed"], c["turn"]))
    wanted = {"later": 4, "alone": 2, "early": 2, "middle": 2, "late": 2}
    selected = []
    for stage, n in wanted.items():
        cell = [c for c in cases if stage in c["stages"]]
        selected.extend(cell[: n * blocks])
    check(len(selected) == len({c["id"] for c in selected}) and selected, "Selection")
    return selected


def choices(cases, rows):
    lookup = {(r["id"], r["rep"], r["arm"]): r for r in rows}
    check(len(rows) == len(lookup) == 4 * len(cases), "Missing paired runs")
    for c in cases:
        yield (
            c,
            [
                (lookup[c["id"], rep, "A"], lookup[c["id"], rep, "B"])
                for rep in range(2)
            ],
        )


def check_reviews(cases, rows, review, arm):
    lookup = {(r["id"], r["rep"]): r for r in review}
    check(len(lookup) == len(review) == 2 * len(cases), "Incomplete review coverage")
    for c, pairs in choices(cases, rows):
        rv = [lookup[c["id"], i] for i in range(2)]
        check(all(r["arm"] == arm and r["draws"] == 512 for r in rv), "Review mode")
        check(
            len({r["stream"] for r in rv + [p[0] for p in pairs]}) == 4,
            "Non-independent review",
        )
        check(all(a["stream"] == b["stream"] for a, b in pairs), "Unpaired selections")
        result = price(pairs, rv)
        info = dict(
            id=c["id"],
            seed=c["seed"],
            cohort=c["cohort"],
            stage=c["stages"][0],
            phase=c["phase"],
            arm=arm,
            choices=[[a["choice"], b["choice"]] for a, b in pairs],
            favorites=[r["choice"] for r in rv],
            gains=[r["prices"] for r in result],
            visits=[sum(p[i]["visits"] for p in pairs) for i in range(2)],
            full=[sum(p[i]["full"] for p in pairs) for i in range(2)],
            evidence_visits=sum(p[1]["cost"]["outer"][3] for p in pairs),
        )
        for key in ("gain", "change", "opposed", "loss_a", "loss_b", "risk"):
            info[key] = mean(r[key] for r in result)
        teacher = rv[0]["actions"][c["choice"]][0]["rep"]
        info["teacher"] = c["choice"]
        info["teacher_rep"] = teacher
        for idx, r in enumerate(("a", "b")):
            info["repeat_" + r] = int(
                pairs[0][idx]["choice"] != pairs[1][idx]["choice"]
            )
        info["favorite_flip"] = int(rv[0]["choice"] != rv[1]["choice"])
        info["cost_fraction"] = info["evidence_visits"] / max(1, info["visits"][1])
        info["teacher_match"] = mean(r["choice"] == teacher for r in rv)
        info["teacher_value"] = mean(r["actions"][c["choice"]][0]["value"] for r in rv)
        yield info
