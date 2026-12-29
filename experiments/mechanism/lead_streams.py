"""Reserve exact request and derived keys before the opening-lead pilot."""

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

from .volunteer import teachers

BASE = 0xDD00
DEALS = 16
WORLDS = 128
CALLS = 4
DRAWS = 12
MASK = (1 << 64) - 1
V2 = 0x2FEE8749D38D86B4
ALIAS = 0x72616E6B706C6179
GOLDEN = 0x9E3779B97F4A7C15
EVENT = 0xC65348EF01259B71
STREAM = 0xD6E8FEB86659FD93
PREVIOUS = "f91ad907f25a473819bcb1355f56f4de0c7da059bdea57fd96d44b8b18059035"
COMPLETE = "e207c802ce9d2a03c63ee4c942f566a0fc6977b2c714c640d4f0936eac0586b2"
LABELS = "747374ea87f2eb03b16b75b7af935231eb881a505ee83c95ba00fcb790ed40dd"


def teacher_jobs():
    return teachers(BASE)[:DEALS]


def key(domain, i):
    check(0 <= i < DEALS, "Unknown pilot deal")
    return ((BASE + domain) << 48) + i


def bank_keys(i, repeat):
    check(repeat in (0, 1), "Unknown bank")
    return key(4 + repeat, i), key(6 + repeat, i), key(8 + repeat, 0) + 512 * i


def pricing_key(request, index):
    return request ^ V2 ^ EVENT ^ (index * GOLDEN & MASK)


def draw_keys(seed):
    # Draw zero uses the request seed. Count that identity once.
    for j in range(DRAWS):
        yield (seed + j * GOLDEN) & MASK
        yield seed ^ ((j + 1) * STREAM & MASK)


def pilot_keys():
    """Both branches intentionally use the same forecast streams, including skips."""
    yield key(10, 0)
    for i, job in enumerate(teacher_jobs()):
        deal, start, *_ = map(int, job.split())
        yield deal
        yield from range(start, start + 256)
        yield from draw_keys(key(2, i))
        yield key(2, i) ^ ALIAS
        yield key(3, i)
        for repeat in range(2):
            bank, price, first = bank_keys(i, repeat)
            yield price
            yield price ^ V2
            for index in range(256):
                yield pricing_key(price, index)
            for j in range(WORLDS):
                yield (bank + j * GOLDEN) & MASK
                for k in range(CALLS):
                    yield from draw_keys(first + CALLS * j + k)


def reserve(prior):
    check(
        not any(
            BASE <= (seed ^ xor) >> 48 < BASE + 32
            for seed in prior
            for xor in (0, ALIAS, V2)
        ),
        "Direct or companion domain collision",
    )
    seen = set()
    h = hashlib.sha256()
    for seed in pilot_keys():
        check(seed not in seen, "Repeated pilot key")
        check(
            all(seed ^ xor not in prior for xor in (0, ALIAS, V2)),
            "Prior key collision",
        )
        seen.add(seed)
        h.update(seed.to_bytes(8, "big"))
    return dict(count=len(seen), sha256=h.hexdigest())


def prior_inputs(previous, truth):
    """Only request files and seals. Never open prior predictions or labels."""
    check(
        digest(previous / "freeze.json") == PREVIOUS
        and digest(previous / "complete.json") == COMPLETE
        and digest(truth / "seal.json") == LABELS,
        "Wrong responder pins",
    )
    (plan,) = read(previous / "freeze.json")
    (done,) = read(previous / "complete.json")
    (seal,) = read(truth / "seal.json")
    ledger = previous / "ledger.jsonl"
    check(done["ledger"] == digest(ledger), "Wrong responder ledger")
    paths = []
    for entry in read(ledger):
        (name,) = [k for k in entry["hashes"] if k.endswith(".in")]
        src = previous / entry["name"] / name
        check(digest(src) == entry["hashes"][name], "Changed prior input")
        paths.append(src)
    src = truth / "truth.in"
    check(
        len(paths) == 8 and digest(src) == seal["hashes"][src.name],
        "Missing prior requests",
    )
    return plan["excluded"], [*paths, src]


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


def inventory(previous, truth, samplers, library, files):
    excluded, inputs = prior_inputs(previous, truth)
    check(digest(library) == LIBRARY, "Wrong position library")
    seeds = [row["seed"] for row in read(library)]
    check(len(seeds) == 3048, "Incomplete library")
    prior = set(seeds)
    hashes = []
    check(len(set(files)) == len(files), "Repeated inventory path")
    for path in files:
        hashes.append(digest(path))
        prior.update(historical_keys(path))
    check(
        not (Counter(excluded["files"]) - Counter(hashes)),
        "Missing historical request",
    )
    for path in inputs:
        hashes.append(digest(path))
        prior.update(historical_keys(path))
    extra = sampler_keys(samplers, excluded["samplers"])
    check(len(extra) == excluded["sampler_streams"], "Missing sampler keys")
    return dict(
        previous=PREVIOUS,
        complete=COMPLETE,
        labels=LABELS,
        library=LIBRARY,
        files=sorted(hashes),
        distinct=len(prior),
        sampler_streams=len(extra),
        reserved=reserve(prior | extra),
    )


def historical_keys(path):
    if path.name == "games.jsonl":
        return {row["seed"] for row in read(path)}
    tokens = re.findall(
        r"(?<!\w)(?:0[xX][a-fA-F0-9]{16}|[0-9]{15,20})(?!\w)", path.read_text()
    )
    return {
        value
        for s in tokens
        if (value := int(s, 16 if s[:2].lower() == "0x" else 10)) <= MASK
    }


def load_inventory(previous, truth, samplers, library, paths):
    files = [Path(p) for p in paths.read_text().splitlines()]
    return inventory(previous, truth, samplers, library, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("truth", type=Path)
    parser.add_argument("samplers", type=Path, nargs=3)
    parser.add_argument("library", type=Path)
    parser.add_argument("paths", type=Path)
    print(json.dumps(load_inventory(**vars(parser.parse_args())), sort_keys=True))
