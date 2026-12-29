"""Audit a pinned fixed-work development comparison, including warmup parity."""

import argparse
import json
from collections import defaultdict
from math import isfinite
from pathlib import Path

import numpy as np

from experiments.fixed_build import HARNESS_REV, STUDIES
from experiments.position_data import read
from experiments.quiet_pair import LIBRARY, check_load, panel
from rl.measurement import digest


def validate(rows, cases, repeats=22):
    if len(rows) != len(cases) * repeats:
        raise ValueError("Incomplete panel")
    check_pairs(rows, cases)


def check_pairs(rows, cases):
    reference = {}
    for pos, r in enumerate(rows):
        k, i = divmod(pos, len(cases))
        c = cases[i]
        if (
            r["id"],
            r["phase"],
            r["repeat"],
            r["order"],
            r["stream"],
            r["changed"],
        ) != (
            c["id"],
            c["phase"],
            k,
            ("AB", "BA")[(i + k) % 2],
            (50 << 56) + c["id"],
            [],
        ):
            raise ValueError("Unexpected pair or changed work")
        for arm in "AB":
            data = dict(r[arm])
            for field in ("elapsed_ms", "wall_ms"):
                x = data.pop(field)
                if not isfinite(x) or x <= 0:
                    raise ValueError("Invalid duration")
            if (
                data["choice"] not in c["legal"]
                or data["draws"] != 32
                or not all(
                    isfinite(data[t])
                    for t in (
                        "value",
                        "positive",
                        "visits",
                        "full",
                        "eliminated",
                        "grouped",
                        "confirmations",
                    )
                )
                or data != reference.setdefault(i, data)
            ):
                raise ValueError("Non-time field changed within or across builds")


def cell(c):
    if c["source"] == "constructed":
        return c["phase"], c["scenario"]
    if c["phase"] == "play":
        return "ordinary_play", min(2, c["played"] // 16), c["played"] % 4
    return c["phase"], "ordinary", bool(c["prefix"])


def gain(ms):
    return 100 * (ms[..., 0] / ms[..., 1] - 1)


def bootstrap(times, cases, rng, *, by_source=False):
    # Each pair of adjacent rounds includes both orders for every case.
    blocks = times.reshape(-1, 2, len(cases), 2).sum(axis=(1, 2))
    case_totals = times.sum(axis=0)
    cells = defaultdict(list)
    for i, c in enumerate(cases):
        cells[(c["phase"], c["source"]) if by_source else cell(c)].append(i)
    time_samples = blocks[rng.integers(len(blocks), size=(10000, len(blocks)))].sum(
        axis=1
    )
    mix = np.zeros((10000, 2))
    for ids in cells.values():
        idx = rng.choice(ids, size=(10000, len(ids)))
        mix += case_totals[idx].sum(axis=1)
    return [np.percentile(gain(x), [2.5, 97.5]).tolist() for x in (time_samples, mix)]


def phase(rows, cases, rng, *, by_source=False, per_case=False):
    by_id = {c["id"]: c for c in cases}
    pairs = [p for p in rows if p["id"] in by_id and p["repeat"] >= 2]

    def times(field):
        return np.array([[p[a][field] for a in "AB"] for p in pairs])

    native = times("elapsed_ms")
    totals = native.sum(axis=0)
    seconds = totals / 1000
    matrix = native.reshape(-1, len(cases), 2)
    order, source = {}, {}
    for k in ("AB", "BA"):
        order[k] = gain(native[[p["order"] == k for p in pairs]].sum(axis=0))
    for k in ("ordinary", "constructed"):
        source[k] = gain(
            native[[by_id[p["id"]]["source"] == k for p in pairs]].sum(axis=0)
        )
    work = {
        key: sum(p["A"][key] for p in pairs)
        for key in ("draws", "visits", "full", "confirmations", "eliminated", "grouped")
    }
    visits = np.array([sum(p[a]["visits"] for p in pairs) for a in "AB"])
    timing, mix = bootstrap(matrix, cases, rng, by_source=by_source)
    report = dict(
        cases=len(cases),
        pairs=len(pairs),
        seconds=seconds.tolist(),
        ms=(totals / len(pairs)).tolist(),
        work=work,
        visits_s=(visits / seconds).tolist(),
        draws_s=(work["draws"] / seconds).tolist(),
        pct=gain(totals),
        timing=timing,
        case_mix=mix,
        rounds=np.percentile(gain(matrix.sum(axis=1)), [0, 50, 100]).tolist(),
        order=order,
        source=source,
        wall=gain(times("wall_ms").sum(axis=0)),
    )
    if visits[0] != visits[1]:
        work["visits"] = visits.tolist()
    if per_case:
        report["per_case"] = {
            c["id"]: dict(
                delta_ms=(t[1] - t[0]) / len(matrix),
                leave_one_out_pct=gain(totals - t),
            )
            for c, t in zip(cases, matrix.sum(axis=0), strict=True)
        }
    return report


def play_bands(rows, cases, rng):
    """Late bands are nested in play. Resample whole cases within source."""
    play = [c for c in cases if c["phase"] == "play"]
    bands = {}
    for lo, hi, count, ordinary in (
        (21, 52, 54, 24),
        (11, 20, 11, 8),
        (1, 10, 7, 4),
        (1, 20, 18, 12),
    ):
        subset = [c for c in play if lo <= 52 - c["played"] <= hi]
        if (
            len(subset) != count
            or sum(c["source"] == "ordinary" for c in subset) != ordinary
        ):
            raise ValueError("Unexpected play band")
        bands[f"{lo}-{hi}"] = phase(
            rows, subset, rng, by_source=True, per_case=hi == 10
        )
    return bands


def inspect(library, folder, hashes, study):
    ids = panel(library)
    data = read(library / "cases.jsonl")
    cases = [data[i] for i in ids]
    root = folder / "pair"
    settings = json.loads((root / "settings.json").read_text())
    if (
        settings["cases"] != ids
        or settings["library"] != LIBRARY
        or settings["draws"] != 32
        or settings["repeats"] != 22
        or settings["policy"] != "rust_a"
        or any(c["split"] != "dev" for c in cases)
        or len(set(c["seed"] for c in cases)) != 128
    ):
        raise ValueError("Unexpected panel settings")
    if set(hashes) != set(STUDIES[study]) or len(set(hashes.values())) != 2:
        raise ValueError("Unexpected study revisions")
    for arm, rev in zip("AB", STUDIES[study], strict=True):
        m = settings["builds"][arm]
        if (
            m["checkout"],
            m["dirty"],
            m["auction"],
            m["api"],
            m["declared_revision"],
            m["native"],
            m["rayon"],
            m["python"],
        ) != (
            HARNESS_REV,
            False,
            "clockwise_reopen_v1",
            14,
            rev,
            hashes[rev],
            "1",
            "3.15.3",
        ):
            raise ValueError("Build mismatch")
    rows = [
        json.loads(line) for line in (root / "pairs.jsonl").read_text().splitlines()
    ]
    return cases, rows


def parity_only(library, folder, study="27-29"):
    """Report only fixed-work agreement for an interrupted prefix of the panel."""
    from experiments.fixed_build import pins

    hashes = {}
    for rev, binary, sha in pins(folder.parent / "builds", study):
        if digest(binary) != sha:
            raise ValueError("Changed extension")
        hashes[rev] = sha
    cases, rows = inspect(library, folder, hashes, study)
    if not 0 < len(rows) <= 22 * len(cases):
        raise ValueError("Invalid pair count")
    check_pairs(rows, cases)
    return dict(
        pairs=len(rows),
        full_rounds=len(rows) // len(cases),
        cases=len({r["id"] for r in rows}),
        digest=digest(folder / "pair/pairs.jsonl"),
        timing="withheld",
    )


def analyze(library, folder, study="27-29"):
    root = folder / "pair"
    verified = json.loads((folder / "verified.json").read_text())
    hashes = verified["builds"]
    if (
        verified["pairs"] != digest(root / "pairs.jsonl")
        or verified["settings"] != digest(root / "settings.json")
        or verified["load"] != digest(folder / "load.jsonl")
    ):
        raise ValueError("Changed outputs after quiet run")
    check_load(folder)
    cases, rows = inspect(library, folder, hashes, study)
    validate(rows, cases)
    rng = np.random.default_rng(20261230)
    report = dict(
        digest=digest(root / "pairs.jsonl"),
        verified_pairs=len(rows),
        phases={
            k: phase(rows, [c for c in cases if k == "all" or c["phase"] == k], rng)
            for k in ("bid", "alone", "play", "all")
        },
    )
    if study == "31":
        report.update(
            study=study, builds=hashes, play_bands=play_bands(rows, cases, rng)
        )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("library", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("--study", choices=STUDIES, default="27-29")
    p.add_argument("--parity-only", action="store_true")
    args = p.parse_args()
    reader = parity_only if args.parity_only else analyze
    print(
        json.dumps(
            reader(args.library, args.folder, args.study), indent=2, allow_nan=False
        )
    )
