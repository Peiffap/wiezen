"""Verify the Rust price meter, then attribute direct and nested visits."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from experiments.ordered_measure import blocks, check
from experiments.position_report import BIDS
from rl.measurement import digest

from .depth import search
from .files import lines, position, read, revision, run, stream


def chosen(folder, cohort):
    cases = read(folder / "panel.jsonl")
    check(all(c["cohort"] == cohort for c in cases), "Wrong source cohort")
    for stage, n in (
        ("later", 4),
        ("alone", 2),
        ("early", 2),
        ("middle", 2),
        ("late", 2),
    ):
        rows = [c for c in cases if c["stages"][0] == stage][:n]
        check(len(rows) == n, "Insufficient cases")
        yield from rows


def job_rows(mode, folder, native):
    if mode in ("natural", "deeper"):
        for c in chosen(folder, mode):
            for e in (4, 16):
                yield dict(
                    id=c["id"],
                    stage=c["stages"][0],
                    seed=c["seed"],
                    effort=e,
                    rep=0,
                    text=search(c, 0, 96, e, 0xD9A0),
                )
        return
    if mode == "stress":
        for c in read(folder / "panel.jsonl"):
            check(c["cohort"] == mode, "Wrong stress panel")
            if c["stages"][0] not in ("displaced", "solo"):
                continue
            for k in range(2):
                for e in (4, 16):
                    yield dict(
                        id=c["id"],
                        stage=c["stages"][0],
                        seed=c["seed"],
                        effort=e,
                        rep=k,
                        text=f"{position(c)} outer 32 {stream(c, 0xD9A4, k)} {stream(c, 0xD9A5, k)} {e} 2 2 0.05 0.5",
                    )
        return
    check(mode == "actor", "Unknown mode")
    seeds = [
        15659015904367652374,
        15659015904369045070,
        15659015904369658418,
        15659015904369690370,
        16938319673528428889,
        16938319673530296036,
    ]
    for i in range(128):
        seed = (0xD981 << 48) + i
        legal = native.position_view(seed, [])[2]
        if 53 in legal and len(legal) >= 27:
            seeds.append(seed)
        if len(seeds) == 10:
            break
    check(len(seeds) == 10, "Missing ordinary hands")
    for i, seed in enumerate(seeds):
        c = dict(seed=seed, id=f"{seed:016x}-0", prefix=[])
        for k in range(4):
            for e in (4, 16):
                yield dict(
                    id=c["id"],
                    stage="strong" if i < 6 else "ordinary",
                    seed=seed,
                    effort=e,
                    rep=k,
                    text=f"{position(c)} actor 1 {stream(c, 0xD9A6, k)} {stream(c, 0xD9A7, k)} {e} 2 2 0.05 0.5",
                )


NAMES = {act: name for name, ids in BIDS.items() for act in ids} | {
    80: "Accept",
    81: "Decline",
}
HIGH = {"Solo", "Solo slim", "Abondance 11", "Abondance 12"}
FIELDS = "case call observer event actor observed action status worlds visits trials nested cache invites iw iv it accepts aw av at proved points probability tickets".split()


def prices(path):
    with path.open() as f:
        check(f.readline().split() == FIELDS, "Wrong price schema")
        for line in f:
            yield dict(zip(FIELDS, line.split(), strict=True))


MODES = {"full": 0, "cut": 1, "share": 2, "both": 3}


def meter(base, panel, setting):
    full, cut = [base / (panel + "-" + k) for k in ("full", setting)]
    cs = read(base / (panel + ".jsonl"))
    check(
        (full / "bank.in").read_text().splitlines() == [c["text"] for c in cs],
        "Wrong input",
    )
    for folder, mode in ((full, "full"), (cut, setting)):
        manifest = json.loads((folder / "bank.manifest").read_text())
        check(
            manifest["meter"] == MODES[mode]
            and manifest["source"]
            == digest(full / "bank.in")
            == digest(folder / "bank.in")
            and manifest["binary"] == json.loads((base / "probe.json").read_text()),
            "Mixed meter inputs or builds",
        )
        info = json.loads((folder / "bank.done").read_text())
        check(
            info["prices"] == digest(folder / "prices")
            and info["output"] == digest(folder / "bank.out"),
            "Changed telemetry",
        )
    sums = defaultdict(Counter)
    charges = defaultdict(Counter)
    table = defaultdict(Counter)
    rows = defaultdict(list)
    events = {}
    for x, y in zip(prices(full / "prices"), prices(cut / "prices"), strict=True):
        check(
            all(
                x[k] == y[k] for k in FIELDS if k not in ("visits", "trials", "proved")
            ),
            "Different stream, price or work",
        )
        i = int(x["case"])
        c = cs[i]
        check(
            x["proved"] == "0"
            and (
                x == y
                or (
                    y["proved"] == "1"
                    and y["visits"] == y["trials"] == "0"
                    and int(x["trials"]) == int(x["worlds"])
                    and int(x["action"]) in [*range(56, 72), *range(74, 78), 79]
                )
            ),
            "Unproved change",
        )
        check(
            int(x["iw"]) + int(x["aw"]) == int(x["nested"])
            and int(x["it"]) + int(x["at"]) <= int(x["trials"]),
            "Nested mismatch",
        )
        if x["status"] in ("own", "fixed"):
            check(int(x["visits"]) == 0, "Skipped work")
            continue
        key = (i, x["call"], x["event"])
        menu = events.setdefault(key, {})
        check(x["action"] not in menu, "Duplicate price")
        menu[x["action"]] = (x["observed"], float(x["probability"]))
        family = NAMES[int(x["action"])]
        high = family in HIGH
        v = int(x["visits"])
        w = int(y["visits"])
        nested = int(x["iv"]) + int(x["av"])
        check(v >= w >= nested, "Cost grew or invalid nested work")
        check(float(x["probability"]) > 0, "Lost support")
        observed = x["action"] == x["observed"]
        stat = Counter(
            count=1,
            visits=v,
            cut=w,
            saved=v - w,
            nested=nested,
            iv=int(x["iv"]),
            av=int(x["av"]),
            direct=v - nested,
            cache=int(x["cache"]),
            observed=int(observed),
            observed_visits=v * observed,
            proved=int(y["proved"]),
        )
        for key in ("All", family, "High" if high else "Other"):
            sums[c["effort"], key].update(stat)
            table[i, key].update(stat)
        if panel == "actor":
            rows[c["seed"], c["effort"], c["rep"]].append(
                (int(x["action"]), float(x["points"]), float(x["probability"]))
            )
    for menu in events.values():
        observed = {p[0] for p in menu.values()}
        check(
            len(observed) == 1
            and (observed == {"-"} or observed <= menu.keys())
            and abs(sum(p[1] for p in menu.values()) - 1) < 1e-10,
            "Menu support mismatch",
        )
    with (full / "bank.out").open() as a_file, (cut / "bank.out").open() as b_file:
        outputs = list(zip(blocks(a_file), blocks(b_file), strict=True))
    check(
        len(outputs) == len(cs) and {i for i, _ in table} == set(range(len(cs))),
        "Incomplete meter",
    )
    for i, (a, b) in enumerate(outputs):
        check(a[0] == b[0], "Changed observation")
        c = cs[i]
        raw = table[i, "All"]
        if panel in ("natural", "deeper"):
            for z, k in ((a, "visits"), (b, "cut")):
                visits = int(next(r[1] for r in z if r[0] == "work"))
                evidence = int(next(r[-1] for r in z if r[:2] == ["cost", "outer"]))
                check(evidence == raw[k], "Unreconciled pricing cost")
                charges[c["effort"]][k] += visits
                table[i, "All"]["total_" + k] = visits
            check(
                raw["total_visits"] - raw["total_cut"] == raw["saved"],
                "Unexplained savings",
            )
            check(
                [r for r in a if r[0] not in ("work", "cost")]
                == [r for r in b if r[0] not in ("work", "cost")],
                "Decision changed",
            )
        if panel == "actor":
            check(a == b, "Actor menu changed")
        if panel == "stress":
            check(
                [r for r in a if r[0] in ("mass", "owner", "support")]
                == [r for r in b if r[0] in ("mass", "owner", "support")],
                "Bank changed",
            )
    return dict(
        cost={
            str(e): {f: dict(v) for (a, f), v in sums.items() if a == e}
            for e in (4, 16)
        },
        totals=charges,
        cases=[
            dict(c, measures={f: dict(v) for (j, f), v in table.items() if i == j})
            for i, c in enumerate(cs)
        ],
        actors=[
            dict(seed=str(s), depth=d, rep=r, menu=menu)
            for (s, d, r), menu in rows.items()
        ],
    )


def collect(root, panel, source, native):
    pin = json.loads((root / "probe.json").read_text())
    check(
        pin["bridge"] == digest(native.__file__) and pin["harness"] == revision(),
        "Changed study identity",
    )
    rows = list(job_rows(panel, source, native))
    check(
        rows and len({r["text"] for r in rows}) == len(rows),
        "Empty or repeated requests",
    )
    lines(root / (panel + ".jsonl"), rows)
    for mode, code in [("off", None), *MODES.items()]:
        path = root / (panel + "-" + mode)
        path.mkdir()
        result = run(root, path, "bank", [r["text"] for r in rows], meter=code)
        if mode == "full":
            check(
                digest(result) == digest(root / (panel + "-off") / "bank.out"),
                "Meter altered result",
            )
        elif code:
            lines(path / "summary.json", [meter(root, panel, mode)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("panel", choices=("natural", "deeper", "actor", "stress"))
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    from wiezen_core import _wiezen_core as native

    check(args.panel == "actor" or args.source is not None, "Source panel required")
    collect(args.study.resolve(), args.panel, args.source, native)
