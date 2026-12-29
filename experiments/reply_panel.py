"""Reproduce the 56 private reply fixtures for the pinned af769ac meter."""

import argparse
import hashlib
import json
from pathlib import Path

from experiments.position_data import read
from experiments.quiet_pair import panel

SOURCE = "af769ace363c64cbedf50d9a9ac97fc6fb27c3394570995c0b1189164de636ac"
CASES = "9501b3bae759365c0f6c7487282d00df792948d1f01f5a739d6aff5aed73f275"
NATIVE = "2703d751f4ac8b00e9fbe1440cfc014ee648490d4b4927ff382599456338ac1f"


def native_line(c):
    prefix = ",".join(map(str, c["prefix"])) or "-"
    legal = ",".join(map(str, c["legal"]))
    return f"{c['id']} {c['phase']} {c['seed']} {prefix} {c['observation']} {c['stream']} {c['actor']} {legal}"


def export(library, out):
    ids = panel(library)
    data = read(library / "cases.jsonl")
    cases = [
        dict(data[i], stream=(50 << 56) + i, fixed=96)
        for i in ids
        if data[i]["phase"] in ("bid", "alone")
    ]
    if (
        len(cases) != 56
        or len({c["seed"] for c in cases}) != 56
        or any(c["split"] != "dev" or len(c["legal"]) < 2 for c in cases)
    ):
        raise ValueError("Invalid development panel")
    encoded = {
        "cases": "".join(native_line(c) + "\n" for c in cases).encode(),
        "cases.jsonl": "".join(json.dumps(c) + "\n" for c in cases).encode(),
    }
    for name, sha in (("cases", NATIVE), ("cases.jsonl", CASES)):
        if hashlib.sha256(encoded[name]).hexdigest() != sha:
            raise ValueError(f"Changed frozen {name}")
    out.mkdir()
    for name, payload in encoded.items():
        (out / name).write_bytes(payload)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("library", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    export(args.library, args.out)
