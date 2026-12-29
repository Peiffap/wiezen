"""Rebuild excluded request streams without reading predictions or labels."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import read
from experiments.quiet_pair import LIBRARY
from rl.measurement import digest

from . import length_panel as panel

INVENTORY = "137c0aaff14894405c6e4014d6525f7141a2d6ec04b45a0d239bac9756362182"
COMPLETE = "f0232644db56769bffe4d78e05e622d9711a33e5e6f969508da3954febbad183"
LABELS = "351dee7e099a486ecb001e8a61fbd44c60c79a16c0af4f5d9d316fd632c25458"
PILOT_COMPLETE = "fb7dc86f0fa5a3652e771a29de8d29c03561a7479e4dc7ed31d9c3453c2dd2d2"
PILOT_INVENTORY = "34f1b5fddea17b774c1ffca857d8f862cb1de0c722a7498f27d90583849f046b"
PILOT_FREEZE = "1f36fba87a48083a9b1e179bc54fb33fd465b458c2ea1ab8d7115280ce618c2a"
PILOT_KEYS = dict(
    count=325296,
    sha256="e7a08eb3646d3218deecfae8bb6826afab2f2f4a9cf4558495da0a3d0e1ef6aa",
)
SOURCE = "4ad6fecc9134e7f33d585d5712ff804aa50ebb44e88261d67399c3038cd6265e"
PROBE = "d6da40139892fbb864313a8855836923b181dfee48b7db2e084b4d1e7c3d6a69"
V2 = 0x2FEE8749D38D86B4


def old_leads(base, n, worlds, calls, draws):
    """Include skipped slots and the stopped dd00 bank in original wire order."""

    def sweep(seed, count):
        for j in range(count):
            yield (seed + j * panel.GOLDEN) & panel.MASK
            yield seed ^ ((j + 1) * 0xD6E8FEB86659FD93 & panel.MASK)

    def key(word, i):
        return ((base + word) << 48) + i

    yield key(10, 0)
    for i in range(n):
        yield key(0, i)
        yield from range(key(1, 256 * i), key(1, 256 * (i + 1)))
        yield from sweep(key(2, i), 12)
        yield key(2, i) ^ panel.ALIAS
        yield key(3, i)
        for rep in range(2):
            price = key(6 + rep, i)
            yield price
            yield price ^ V2
            for j in range(256):
                yield panel.event_key(price ^ V2, j)
            for j in range(worlds):
                yield (key(4 + rep, i) + j * panel.GOLDEN) & panel.MASK
                for k in range(calls):
                    yield from sweep(key(8 + rep, (i * worlds + j) * calls + k), draws)


def record(keys, seen, prior=None):
    h = hashlib.sha256()
    start = len(seen)
    for seed in keys:
        check(seed not in seen, "Duplicate reservation")
        if prior is not None:
            check(
                all(seed ^ x not in prior for x in (0, panel.ALIAS, V2)),
                "Prior key overlap",
            )
        seen.add(seed)
        h.update(seed.to_bytes(8, "big"))
    return dict(count=len(seen) - start, sha256=h.hexdigest())


def prior_requests(lead, files):
    root = lead / "study"
    truth = lead / "truth"
    check(
        digest(root / "inventory.json") == INVENTORY
        and digest(root / "complete.json") == COMPLETE
        and digest(truth / "seal.json") == LABELS,
        "Unknown lead records",
    )
    (done,) = read(root / "complete.json")
    (labels,) = read(truth / "seal.json")
    (inventory,) = read(root / "inventory.json")
    check(
        digest(root / "ledger.jsonl") == done["ledger"]
        and digest(root / "freeze.json") == done["freeze"],
        "Changed lead ledger",
    )
    check(
        not Counter(inventory["files"]) - Counter(digest(f) for f in files),
        "Missing historical requests",
    )
    paths = list(files)
    ledger = read(root / "ledger.jsonl")
    check(len(ledger) == 290, "Missing lead requests")
    for e in ledger:
        name = e["kind"] + ".in"
        path = root / e["name"] / name
        check(digest(path) == e["hashes"][name], "Changed lead request")
        paths.append(path)
    path = truth / "lead_truth.in"
    check(digest(path) == labels["hashes"][path.name], "Changed label request")
    paths.append(path)
    check(len(set(paths)) == len(paths), "Repeated request path")
    return inventory, paths


def historical_keys(path):
    if path.name == "games.jsonl":
        return {r["seed"] for r in read(path)}
    tokens = re.findall(
        r"(?<!\w)(?:0[xX][a-fA-F0-9]{16}|[0-9]{15,20})(?!\w)", path.read_text()
    )
    return {
        n
        for s in tokens
        if (n := int(s, 16 if s[:2].lower() == "0x" else 10)) <= panel.MASK
    }


def sampler_keys(folders, pins):
    result = set()
    for pair, root in zip(("outer", "private", "picker"), folders, strict=True):
        for stage, pin in zip(("smoke", "counts"), pins[pair], strict=True):
            folder = root / stage
            check(digest(folder / "seal.json") == pin, "Wrong sampler seal")
            meta = json.loads((folder / "seal.json").read_text())
            for suffix, col in (("views", 3), ("micro", 5), ("search", 5)):
                if pair == "picker" and suffix == "search":
                    continue
                path = folder / ("before." + suffix)
                check(
                    digest(path) == meta["hashes"][path.name], "Changed sampler input"
                )
                result.update(
                    int(row.split()[col])
                    for row in path.read_text().splitlines()
                    if row.startswith(("row ", "view "))
                )
    check(all(0xDC40 <= k >> 48 <= 0xDC4F for k in result), "Bad sampler domain")
    return result


def pilot_inputs(root, inputs):
    check(
        digest(root / "complete.json") == PILOT_COMPLETE
        and digest(root / "inventory.json") == PILOT_INVENTORY
        and digest(root / "freeze.json") == PILOT_FREEZE,
        "Changed pilot pins",
    )
    (done,) = read(root / "complete.json")
    (inventory,) = read(root / "inventory.json")
    (plan,) = read(root / "freeze.json")
    check(
        done["freeze"] == PILOT_FREEZE
        and digest(root / "ledger.jsonl") == done["ledger"]
        and plan["probe"]["sha"] == PROBE
        and plan["probe"]["revision"] == SOURCE
        and plan["inputs"] == [job["text"] for job in panel.designs(panel.PILOT)]
        and inventory["reserved"] == PILOT_KEYS
        and not Counter(inventory["files"]) - Counter(digest(p) for p in inputs),
        "Incomplete pilot exclusions",
    )
    requests = []
    for entry in read(root / "ledger.jsonl"):
        name = entry["kind"] + ".in"
        path = root / entry["name"] / name
        check(digest(path) == entry["hashes"][name], "Changed pilot input")
        requests.append(path)
    check(
        len(requests) == 6 and len(set(inputs + requests)) == len(inputs) + 6,
        "Missing pilot inputs",
    )
    return requests


def inventory(lead, files, library, responders, samplers, pilot):
    old, inputs = prior_requests(
        lead, [Path(line) for line in files.read_text().splitlines()]
    )
    inputs.extend(pilot_inputs(pilot, inputs))
    check(digest(library) == LIBRARY, "Changed position library")
    prior = {r["seed"] for r in read(library)}
    for path in inputs:
        prior.update(historical_keys(path))
    actual = len(prior)
    check(digest(responders) == old["previous"], "Changed sampler source")
    pins = read(responders)[0]["excluded"]["samplers"]
    extra = sampler_keys(samplers, pins)
    check(
        len(extra) == old["sampler_streams"] == 883
        and all(0xDC40 <= k >> 48 <= 0xDC4F for k in extra),
        "Incomplete sampler streams",
    )
    prior.update(extra)
    lead_keys = set()
    for params, key, count in [
        ((0xDD00, 16, 128, 4, 12), old["archived"], 410097),
        ((0xDD20, 16, 64, 1, 1), old["pilot_keys"], 18929),
        ((0xDD30, 144, 64, 1, 1), old["reserved"]["sha256"], 170353),
    ]:
        check(
            record(old_leads(*params), lead_keys) == dict(count=count, sha256=key),
            "Changed lead reservations",
        )
    lead_slots = len(lead_keys)
    check(
        record(panel.reservation(panel.PILOT), lead_keys) == PILOT_KEYS,
        "Changed pilot reservation",
    )
    check(
        not any(
            panel.BASE <= (seed ^ x) >> 48 < panel.BASE + 16
            for seed in prior
            for x in (0, panel.ALIAS, V2)
        ),
        "Used study domain",
    )
    return dict(
        previous=INVENTORY,
        complete=COMPLETE,
        labels=LABELS,
        library=LIBRARY,
        files=sorted(digest(p) for p in inputs),
        distinct=actual,
        samplers=pins,
        sampler_streams=len(extra),
        lead_slots=lead_slots,
        pilot=PILOT_COMPLETE,
        pilot_slots=PILOT_KEYS,
        reserved=record(panel.reservation(), set(), prior | lead_keys),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("lead", "files", "library", "responders"):
        p.add_argument(name, type=Path)
    p.add_argument("pilot", type=Path)
    p.add_argument("samplers", type=Path, nargs=3)
    print(json.dumps(inventory(**vars(p.parse_args())), sort_keys=True))
