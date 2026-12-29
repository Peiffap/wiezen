"""Reserve exact request and derived keys before the opening-lead assessment."""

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

BASE = 0xDD30
DEALS = 144
PILOT_FREEZE = "98579b1e39e84725cdbedefa77cdb6f72a175fc69992d01f38223b7e03bb5a6c"
PILOT_FILES = "8275124417bd02741a9909ac7b855db70d8a377ad03cfcda6122579d672aa064"
PILOT_LOG = "1a20f40ffb334af39ff5f49cfc9fa205c0f37722a55e55aba7f2e494fc1f5398"
PILOT_DONE = "cdbd070e782c3bc8e5ec560465d559f417e63de7d06107e7685929c0c6a996b1"
PILOT_KEYS = "5922d02ce4f6c31716b76541cd7dd820003b2a70f0513c284bd6ca226e824ac2"
WORLDS = 64
CALLS = 1
DRAWS = 1
TEACHER_DRAWS = 12
# Identical requests, separately retained from both native preflights.
SMOKE = (
    "ae5c43a6b87e18657fa52bbadb17f79e1c36524b683c0bddc20b63d6df8b6650",
    "018a0732bbe8ba1a3f4e978946ab104e57d757cbd6fcfcc43d999a01e940aeb5",
    "bbc09b8f8aac001ffc486c344c85720f8165e652fd161c1208b09a65b5a7c334",
    "c72ef62013f50b55a2852291d6bd62cc2aa10595de2d562de803e9b007ae6c8c",
)
OLD_KEYS = "5214e28658d5065de9ceec8aac063c060bbcc1af714d9fe10e2bb3cd3a6469b2"
OLD_FILES = "bad1c98c4dac2fddca296601d13ccd814988a42063c2ab04dc26ce23537d0afe"
OLD_FREEZE = "fffbd6e8c9b79c180c3e8e7fb9de6beeeba9951b7e1fffda01262ff5d1fc8953"
OLD_LOG = "40a87312d92c526e352d12feb41e2e45f7e717ec51e7bbbedf9ca5b9612eb913"
OLD_STOP = "57fb775c6b53c1136ddbdc79ac115fe95f7c7153b90a71f0076873a78dfc2a2d"
OLD_LAST_INPUT = "afc5b1f8962ad7767d13c7e6a37d063b52ca11455c2c5a28d5e8610a9dd76446"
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


def key(domain, i, base=BASE):
    check(0 <= i < DEALS, "Unknown deal")
    return ((base + domain) << 48) + i


def bank_keys(i, repeat, base=BASE, stride=WORLDS):
    check(repeat in (0, 1), "Unknown bank")
    return (
        key(4 + repeat, i, base),
        key(6 + repeat, i, base),
        key(8 + repeat, 0, base) + stride * i,
    )


def pricing_key(request, index):
    return request ^ V2 ^ EVENT ^ (index * GOLDEN & MASK)


def draw_keys(seed, draws):
    # Draw zero uses the request seed. Count that identity once.
    for j in range(draws):
        yield (seed + j * GOLDEN) & MASK
        yield seed ^ ((j + 1) * STREAM & MASK)


def reserved_keys(base=BASE, deals=DEALS, worlds=WORLDS, calls=CALLS, draws=DRAWS):
    """Both branches intentionally use the same forecast streams, including skips."""
    yield key(10, 0, base)
    for i, job in enumerate(teachers(base)[:deals]):
        deal, start, *_ = map(int, job.split())
        yield deal
        yield from range(start, start + 256)
        yield from draw_keys(key(2, i, base), TEACHER_DRAWS)
        yield key(2, i, base) ^ ALIAS
        yield key(3, i, base)
        for repeat in range(2):
            bank, price, first = bank_keys(i, repeat, base, worlds * calls)
            yield price
            yield price ^ V2
            for index in range(256):
                yield pricing_key(price, index)
            for j in range(worlds):
                yield (bank + j * GOLDEN) & MASK
                for k in range(calls):
                    yield from draw_keys(first + calls * j + k, draws)


def archived_keys():
    """Recover every reserved key, even for skipped or interrupted banks."""
    seen = set()
    for seq, expected, size in (
        (reserved_keys(0xDD00, 16, 128, 4, 12), OLD_KEYS, 410097),
        (reserved_keys(0xDD20, 16), PILOT_KEYS, 18929),
    ):
        start = len(seen)
        h = hashlib.sha256()
        for seed in seq:
            h.update(seed.to_bytes(8, "big"))
            seen.add(seed)
        check(
            len(seen) - start == size and h.hexdigest() == expected,
            "Changed prior reservation",
        )
    return seen


def reserve(prior):
    check(
        not any(
            BASE <= (seed ^ xor) >> 48 < BASE + 16
            for seed in prior
            for xor in (0, ALIAS, V2)
        ),
        "Direct or companion domain collision",
    )
    old = archived_keys()
    seen = set()
    h = hashlib.sha256()
    for seed in reserved_keys():
        check(seed not in seen, "Repeated assessment key")
        check(
            all(seed ^ xor not in prior for xor in (0, ALIAS, V2)),
            "Prior key collision",
        )
        check(
            all(
                (seed ^ xor) not in old and not 0xDD00 <= (seed ^ xor) >> 48 < BASE
                for xor in (0, ALIAS, V2)
            ),
            "Archived lead collision",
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


def lead_inputs(root, domain, pins, expected):
    """Check request digests in a pinned lead ledger without opening any forecasts."""
    check(
        all(digest(root / name) == pin for name, pin in pins.items()),
        f"Changed {domain} archive",
    )
    (inventory,) = read(root / "inventory.json")
    files = []
    for row in read(root / "ledger.jsonl"):
        name = row["kind"] + ".in"
        path = root / row["name"] / name
        check(digest(path) == row["hashes"][name], f"Changed {domain} request")
        files.append(path)
    check(len(files) == len(set(files)) == expected, f"Missing {domain} requests")
    return inventory["files"], files


def archived_inputs(root):
    """Include the four completed requests and the failed call."""
    pins = {
        "freeze.json": OLD_FREEZE,
        "inventory.json": OLD_FILES,
        "ledger.jsonl": OLD_LOG,
        "incomplete.json": OLD_STOP,
    }
    hashes, files = lead_inputs(root, "dd00", pins, 4)
    (stop,) = read(root / "incomplete.json")
    last = root / stop["stage"] / "lead_bank.in"
    check(digest(last) == OLD_LAST_INPUT, "Missing failed dd00 input")
    return hashes, [*files, last]


def pilot_inputs(root):
    """Check all paired requests via the completed pilot's ledger, without outputs."""
    pins = {
        "freeze.json": PILOT_FREEZE,
        "inventory.json": PILOT_FILES,
        "ledger.jsonl": PILOT_LOG,
        "complete.json": PILOT_DONE,
    }
    return lead_inputs(root, "dd20", pins, 54)


def inventory(previous, truth, stopped, pilot, samplers, library, files):
    excluded, inputs = prior_inputs(previous, truth)
    check(digest(library) == LIBRARY, "Wrong position library")
    seeds = [row["seed"] for row in read(library)]
    check(len(seeds) == 3048, "Incomplete library")
    prior = set(seeds)
    seen = set()
    hashes = []

    def include(paths):
        for path in paths:
            # Six recorded meter inputs alias earlier cases. Preserve request paths,
            # including aliases, while deduplicating the keys themselves.
            check(path not in seen, "Repeated inventory path")
            seen.add(path)
            hashes.append(digest(path))
            prior.update(historical_keys(path))

    include(files)
    check(
        not (Counter(excluded["files"]) - Counter(hashes)), "Missing historical request"
    )
    include(inputs)
    old_hashes, old_inputs = archived_inputs(stopped)
    check(
        not (Counter(old_hashes) + Counter(SMOKE) - Counter(hashes)),
        "Missing old or new controls",
    )
    include(old_inputs)
    pilot_hashes, requests = pilot_inputs(pilot)
    check(not (Counter(pilot_hashes) - Counter(hashes)), "Missing dd20 exclusions")
    include(requests)
    extra = sampler_keys(samplers, excluded["samplers"])
    check(len(extra) == excluded["sampler_streams"], "Missing sampler keys")
    return dict(
        pilot=PILOT_DONE,
        pilot_requests=PILOT_LOG,
        pilot_keys=PILOT_KEYS,
        previous=PREVIOUS,
        stopped=OLD_STOP,
        archived=OLD_KEYS,
        archived_requests=OLD_LOG,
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


def load_inventory(previous, truth, stopped, pilot, samplers, library, paths):
    files = [Path(p) for p in paths.read_text().splitlines()]
    return inventory(previous, truth, stopped, pilot, samplers, library, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("truth", type=Path)
    parser.add_argument("stopped", type=Path)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("samplers", type=Path, nargs=3)
    parser.add_argument("library", type=Path)
    parser.add_argument("paths", type=Path)
    print(json.dumps(load_inventory(**vars(parser.parse_args())), sort_keys=True))
