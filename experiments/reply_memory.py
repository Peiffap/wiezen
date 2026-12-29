"""Audit two serial, fixed-work allocation logs. Never use instrumented timings."""

import argparse
import json
import math
import struct
from pathlib import Path
from statistics import median

from experiments.reply_panel import CASES, NATIVE, SOURCE
from rl.measurement import digest

FIELDS = """id phase engine observation choice value_bits positive_bits initial
confirmations full eliminated visits spare_in peak_above peak_with_spare requested
requests reallocs net spare_out residual paused trees prefixes saves resumes""".split()
MATCH = """id phase observation choice value_bits positive_bits initial confirmations
full eliminated""".split()
METRICS = """visits requested requests reallocs peak_above peak_with_spare paused
trees prefixes saves resumes spare_in spare_out net""".split()
ARMS = ("rust_a", "bounded_replies")


def number(bits):
    return struct.unpack(">d", bits.to_bytes(8, "big"))[0]


def verified_log(path, name):
    text = path.read_text()
    if (
        text.count(f"test table::private_heap::{name} ... ok") != 1
        or text.count("test result: ok. 1 passed; 0 failed;") != 1
    ):
        raise ValueError(f"Missing or repeated native test {name}")
    return text.splitlines()


def parse(path, arm):
    rows = []
    spare = 0
    verified = 0
    for line in verified_log(path, "measure_private_heap"):
        if line.startswith("verified "):
            if line != "verified 56" or len(rows) != 56:
                raise ValueError("Incomplete native verification")
            verified += 1
        if not line.startswith("memory "):
            continue
        row = dict(zip(FIELDS, line.split()[1:], strict=True))
        for field in FIELDS:
            if field in ("phase", "engine", "observation"):
                continue
            row[field] = int(row[field])
            if field != "net" and row[field] < 0:
                raise ValueError(f"Negative {field}")
        row["draws"] = row["initial"] + row["confirmations"]
        row["value"] = number(row["value_bits"])
        row["positive"] = number(row["positive_bits"])
        if (
            row["engine"] != arm
            or row["full"] == 0
            or row["draws"] != 96
            or not math.isfinite(row["value"])
            or not 0 <= row["positive"] <= 1
            or row["spare_in"] != spare
            or row["peak_with_spare"] != spare + row["peak_above"]
            or row["peak_with_spare"] < max(row["spare_out"], row["paused"])
            or row["requested"] < row["peak_above"]
            or row["reallocs"] > row["requests"]
            or row["net"] != row["spare_out"] - spare
            or row["residual"] != 0
            or row["saves"] < row["resumes"]
            or (arm == "rust_a" and any(row[k] for k in ("paused", "saves", "resumes")))
        ):
            raise ValueError(
                f"Invalid allocation or work accounting for {arm} at {row['id']}"
            )
        spare = row["spare_out"]
        rows.append(row)
    if verified != 1 or len(rows) != 56:
        raise ValueError("Missing or repeated native test")
    return rows


def pair(cases, left, right):
    rows = []
    for i, (c, a, b) in enumerate(zip(cases, left, right, strict=True)):
        if (
            any(a[k] != b[k] for k in MATCH)
            or any(a[k] != c[k] for k in ("id", "phase", "observation"))
            or a["choice"] not in c["legal"]
            or b["visits"] > a["visits"]
        ):
            raise ValueError(f"Changed work or observation at case {c['id']}")
        rows.append(
            dict(
                id=c["id"], phase=c["phase"], stream=c["stream"], cold=i == 0, A=a, B=b
            )
        )
    return rows


def stats(values, ids):
    # Nearest-rank p95 retains the largest observations on small panels.
    peak = max(values)
    return dict(
        median=median(values),
        p95=sorted(values)[math.ceil(0.95 * len(values)) - 1],
        maximum=peak,
        ids=[i for i, x in zip(ids, values, strict=True) if x == peak],
    )


def summarize(rows):
    ids = [r["id"] for r in rows]
    metrics = {}
    for k in METRICS:
        a, b = ([r[arm][k] for r in rows] for arm in "AB")
        changes = [y - x for x, y in zip(a, b, strict=True)]
        metrics[k] = dict(A=stats(a, ids), B=stats(b, ids), change=stats(changes, ids))
        if k in ("visits", "requested", "requests", "reallocs", "saves", "resumes"):
            metrics[k]["totals"] = [sum(a), sum(b)]
    return dict(n=len(rows), metrics=metrics)


def audit(panel, logs, out):
    paths = [
        panel / "cases",
        panel / "cases.jsonl",
        *(logs / f"{arm}.log" for arm in ARMS),
    ]
    paths.extend([logs / "heap-test", logs / "known.log"])
    hashes = {p.name: digest(p) for p in paths}
    verified_log(logs / "known.log", "count_known_allocations")
    if hashes["cases"] != NATIVE or hashes["cases.jsonl"] != CASES:
        raise ValueError("Wrong reply panel")
    cases = list(map(json.loads, paths[1].read_text().splitlines()))
    rows = pair(cases, *(parse(logs / f"{arm}.log", arm) for arm in ARMS))
    groups = {
        "all": rows,
        "steady": rows[1:],
        "steady_bid": [r for r in rows[1:] if r["phase"] == "bid"],
    }
    for phase in ("bid", "alone"):
        groups[phase] = [r for r in rows if r["phase"] == phase]
    result = dict(
        base_revision=SOURCE,
        files=hashes,
        cold=rows[0],
        groups={k: summarize(g) for k, g in groups.items()},
    )
    out.mkdir()
    (out / "memory.jsonl").write_text(
        "".join(json.dumps(r, allow_nan=False) + "\n" for r in rows)
    )
    (out / "summary.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", type=Path)
    p.add_argument("logs", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    audit(args.panel, args.logs, args.out)
