"""Recheck price streams on an inspected development panel, outside the primary study."""

import argparse
import json
import re
from pathlib import Path

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check
from experiments.ordered_study.files import init, lines, put, read, run
from rl.measurement import digest

from .panel import position

TESTS = ("table::ordered_probe::ordered_bank", "table::ordered_probe::ordered_streams")
SOURCE = "22a2bf0ee6a43a14b68db8d8f46e0f12615d357092bc3f1969516a611de657af"
SHA = "bbcda2c6bf395b665cf023521f0ecd0b2897712f9d222d2b1cd5870a896ff713"
PROTOCOL = Path(__file__).resolve().parents[2] / "docs/STREAM_DIAGNOSTIC.md"


def panel(study, tail):
    cases = []
    for i in range(4):
        folder = study / f"assessment-0{i}"
        hashes = json.loads((folder / "complete.json").read_text())["files"]
        file = folder / "panel.jsonl"
        check(digest(file) == hashes[file.name], "Changed input")
        rows = read(file)
        ids = set()
        for g in ("strong", "shallow"):
            for stage in ("later", "play"):
                eligible = [
                    c["id"]
                    for c in rows
                    if c["generator"] == g
                    and (stage in c["stages"] or stage == c["phase"])
                ]
                ids.update(eligible[:2])
        cases.extend(c for c in rows if c["id"] in ids)
    frozen = re.findall(r"^- `(\d+-\d+-\w+-\d+)`$", PROTOCOL.read_text(), re.M)
    check(len(cases) == 32 and [c["id"] for c in cases] == frozen, "Unexpected panel")
    c = json.loads((tail / "case.json").read_text())
    check(
        c["id"] == "d981000000000013-2"
        and c["seed"] == 0xD981000000000013
        and c["prefix"] == [53, 55],
        "Unexpected tail",
    )
    cases.append(
        dict(c, cluster=0xFFFF, token=str(c["seed"]), generator="tail", stages=["tail"])
    )
    return cases


def request(c, stream, rep, bank):
    # Reuse the same streams across redraws and generators of an observer turn.
    key = (c["cluster"] << 16) + c["turn"] * 16
    seed = ((0xDC60 + stream + (0 if bank else 2)) << 48) + key
    model = ((0xDC64 + 3 * stream + rep) << 48) + key
    mode = "outer 128" if bank else "paired 96"
    suffix = "" if bank else " B select 4 0 0"
    return f"{position(c)} {mode} {seed} {model} 4 2 2 0.05 0.5{suffix}"


def verify_bank(a, b, *, same_seed=True):
    """Match the first price, every proposed world and historical actor view."""

    def identity(row):
        if row[0] == "case" and not same_seed:
            return row[2:]
        if row[0] == "world":
            return row[:4] if same_seed else row[:3]
        if row[0] == "event":
            return row[:7]
        if row[0] in ("mass", "owner", "forecast") and (
            row[1] == "B" or (row[1] == "A" and not same_seed)
        ):
            return row[:3] if row[0] == "owner" else row[:2]
        return row

    changed = 0
    for x, y in zip(a, b, strict=True):
        check(identity(x) == identity(y), "Unmatched proposal, view or control")
        if same_seed and x[0] in ("world", "event") and x[1] == "0":
            check(x == y, "First proposal changed")
        if x[0] == "event" and x[7] != y[7]:
            changed += 1
    return changed


def paired(root, name, requests):
    def one(j):
        folder = root / f"{name}-{j}"
        folder.mkdir()
        return run(root, folder, "bank", requests, exact_test=TESTS[j])

    p, q = one(0), one(1)
    with p.open() as a, q.open() as b:
        yield from zip(blocks(a), blocks(b), strict=True)


def launch(study, tail, probe, root):
    from wiezen_core import _wiezen_core as native

    check(digest(probe) == SHA, "Incorrect release")
    cases = panel(study, tail)
    init(root, probe, SOURCE, native)
    lines(root / "cases.jsonl", cases)
    put(
        root / "design.json",
        dict(
            tests=TESTS,
            sha=SHA,
            protocol=digest(PROTOCOL),
            panel=digest(root / "cases.jsonl"),
            ordinal="accepted proposal, zero-based across stages",
        ),
    )
    controls = [
        "0 - outer 8 301 401 4 2 2 0.05 0.5",
        "0 53 outer 8 301 401 4 2 2 0.05 0.5",
        "0 53 paired 17 501 401 4 2 2 0.05 0.5 A select 4 0 0",
    ]
    empty, informative, reference = paired(root, "control", controls)
    check(
        empty[0] == empty[1]
        and reference[0] == reference[1]
        and verify_bank(*informative) > 0,
        "Control failed",
    )
    changes = 0
    for i in range(0, len(cases), 8):
        batch = cases[i : i + 8]
        jobs = [(c, s, r) for c in batch for s in range(2) for r in range(3)]
        for bank in (True, False):
            name = ("forecast" if bank else "selection") + str(i)
            stream = paired(root, name, [request(*job, bank) for job in jobs])
            for (c, _, _), pair in zip(jobs, stream, strict=True):
                if bank:
                    changes += verify_bank(*pair)
                else:
                    for side in pair:
                        decision(c, side, "B", "select", 96)
    check(changes > 0, "Missing price contrast")
    put(
        root / "complete.json",
        dict(
            cases=len(cases),
            changed_events=changes,
            design=digest(root / "design.json"),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("study", "tail", "probe", "root"):
        p.add_argument(key, type=Path)
    launch(**vars(p.parse_args()))
