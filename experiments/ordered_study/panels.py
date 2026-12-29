"""Choose synthetic roots from native menus and join truth only after prediction."""

from experiments.ordered_measure import bank, blocks, check, labels, score
from experiments.ordered_panel import FIELDS, replay, specification

from .files import lines, position, read, run, stream


def case(native, seed, view, name, cohort):
    r = dict(zip(FIELDS, view, strict=True))
    check(native.position_view(seed, r["prefix"]) == view, "Rebuild failed")
    return dict(r, stages=[name], seed=seed, cohort=cohort)


def structured(native, pilot):
    cohort = "preflight" if pilot else "stress"
    names = (
        ["later", "reopened", "alone", "lead", "void", "late"]
        if pilot
        else [
            "opening",
            "passes",
            "joined",
            "prior-pass",
            "displaced",
            "suit-upgrade",
            "alone",
            "void",
            "swapped",
            "refused",
            "open",
            "multi",
            "troel",
            "troela",
            "piccolo",
            "abondance",
            "solo",
            "closed",
        ]
    )
    for k, name in enumerate(names):
        n = 0
        for offset in range(4096):
            seed = ((0xD980 if pilot else 0xD983) << 48) + (k << 24) + offset
            fixed = {
                "later": [52, 53],
                "passes": [52, 52, 52],
                "joined": [53, 54, 52, 52],
                "prior-pass": [52, 52, 53, 52],
                "displaced": [72, 64, 52],
                "lead": [53, 54, 52, 52],
            }
            if name in fixed:
                try:
                    v = native.position_view(seed, fixed[name])
                except ValueError:
                    continue
            elif name == "suit-upgrade":
                # Fixed synthetic fixtures. Rust replays the complete supplied prefix.
                raises = {0: 59, 2: 57, 4: 58, 5: 59}
                if offset not in raises:
                    continue
                v = native.position_view(seed, [56, raises[offset], 52])
            else:
                v = native.position_case(seed, name)
            if v is None or len(v[2]) < 2 or v[3] == "exchange":
                continue
            r = case(native, seed, v, name, cohort)
            groups = len(v[2])
            if r["phase"] == "play":
                profile = native.position_search(
                    seed,
                    v[0],
                    v[6],
                    "rust_a",
                    1,
                    (0xD99F << 48) + (seed & ((1 << 48) - 1)) + (int(pilot) << 40),
                    1,
                )
                groups = len(set(profile["representatives"]))
            if groups < 2:
                continue
            r["groups"] = groups
            yield r
            n += 1
            if n == 4:
                break
        check(n == 4, "Missing " + name)


def prepare(study, native, root, cohort, start, count):
    if cohort in ("preflight", "stress"):
        cases = list(structured(native, cohort == "preflight"))
    else:
        inputs = [
            " ".join(map(str, specification(cohort, i)))
            for i in range(start, start + count)
        ]
        teacher = run(study, root, "teacher", inputs)
        games, cases = replay(
            teacher.read_text().splitlines(), cohort, start, count, native.position_view
        )
        lines(root / "deals.jsonl", games)
    seen = set()
    for c in cases:
        key = (c["seed"], tuple(c["prefix"]))
        check(key not in seen, "Duplicate observation")
        seen.add(key)
        c["id"] = f"{c['seed']:016x}-{len(c['prefix'])}"
    lines(root / "panel.jsonl", cases)
    print(
        f"{root.name} locked {len(cases)} observations on {len(set(c['seed'] for c in cases))} eligible deals."
    )
    return cases


def bank_input(c, rep, width):
    return f"{position(c)} outer {width} {stream(c, 0xD987, rep)} {stream(c, 0xD988, rep)} 4 2 2 0.05 0.5"


def measure(study, root, cases, width):
    inputs = [bank_input(c, i, width) for c in cases for i in range(2)]
    check(len(set(x.split()[4] for x in inputs)) == len(inputs), "Stream collision")
    run(study, root, "bank", inputs)
    sealed = root / "sealed"
    sealed.mkdir()
    run(study, sealed, "labels", [position(c) for c in cases])
    analyze(root, width)


def analyze(root, width):
    cases = read(root / "panel.jsonl")
    sealed = root / "sealed"
    lab = blocks((sealed / "labels.out").open())
    forecasts = blocks((root / "bank.out").open())
    result = []
    for c in cases:
        t = labels(c, next(lab))
        rows = []
        for i in range(2):
            f = bank(c, next(forecasts), width)
            rows.append(score(c, f, t))
        result.append(
            dict(
                id=c["id"],
                seed=c["seed"],
                cohort=c["cohort"],
                stages=c["stages"],
                void=any(t["voids"]),
                actor=c["actor"],
                contract=c["contract"],
                played=c["played"],
                bids=t["events"],
                phase=c["phase"],
                banks=rows,
            )
        )
    check(next(lab, None) is None and next(forecasts, None) is None, "Trailing case")
    lines(root / "scores.jsonl", result)
    print(
        f"{root.name} all {len(result)} roots reconciled on two independent banks of {width} proposals."
    )
