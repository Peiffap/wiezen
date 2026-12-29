"""Read-only inventory of earlier requests and deterministic stream reservations."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ARCHIVE = "113d1b0bae62a20164a0f1b3a863d799e4968b1e3ee6a979765be55bb2a12c99"
INVENTORY = "8eb44e792a29494c36c6bd204092d8181bf184c2499c84a1c27cfd9c61282ca4"
COMPLETE = "4f0f853510b2c36dba3a546525c22ce30770fed65dcd9f4a2f8a75fa0c8d9ac9"
LABELS = "c30e7234fa93bd998e021f57edd0932023515f476b9e17ba9d526005f5dc7efe"
REPLAY = "048ff21995f394d9e207b1f68712ad5954c584e82721cc96b33c25e15e9a9e8e"


PILOT_INVENTORY = "58e2d947884308528fba7aba9e3c220c948271d6366b608e401347c81fb640b5"
PILOT_COMPLETE = "42626d39c65c6ee1bebea1f80c50f45ec848445449268cf631be18e726f8da82"
PILOT_KEYS = dict(
    count=226640,
    sha256="2853cd7deed1ddadf6dc3ed93b9f60f3f7ce365deb7c77a2dbf21924c6d6c717",
)


def reservation_id(keys):
    seen = set()
    h = hashlib.sha256()
    for key in keys:
        if key in seen:
            raise ValueError("Duplicate reservation")
        seen.add(key)
        h.update(key.to_bytes(8, "big"))
    return dict(count=len(seen), sha256=h.hexdigest())


def archived_reader(archive):
    def git(*args):
        return subprocess.check_output(["git", "-C", archive, *args], text=True).strip()

    if not (
        sys.flags.isolated
        and "experiments" not in sys.modules
        and git("rev-parse", "HEAD") == ARCHIVE
        and not git("status", "--porcelain")
    ):
        raise ValueError("Expected clean isolated #201 checkout")
    sys.path.insert(0, str(archive))
    from experiments.mechanism import length_history

    return length_history


def requests(base):
    from experiments.ordered_measure import check
    from experiments.ordered_study.files import read
    from rl.measurement import digest

    root = base / "study"
    truth = base / "truth"
    check(
        digest(root / "complete.json") == COMPLETE
        and digest(root / "inventory.json") == INVENTORY
        and digest(truth / "seal.json") == LABELS,
        "Changed auction length seals",
    )
    (done,) = read(root / "complete.json")
    (old,) = read(root / "inventory.json")
    (seal,) = read(truth / "seal.json")
    check(
        digest(root / "ledger.jsonl") == done["ledger"]
        and digest(root / "freeze.json") == done["freeze"] == seal["freeze"]
        and seal["complete"] == COMPLETE
        and read(root / "freeze.json")[0]["inventory"] == INVENTORY,
        "Changed forecast ledger",
    )
    inputs = []
    for entry in read(root / "ledger.jsonl"):
        name = entry["kind"] + ".in"
        path = root / entry["name"] / name
        check(digest(path) == entry["hashes"][name], "Changed forecast input")
        inputs.append(path)
    replay = truth / "labels.in"
    check(
        len(inputs) == 6 and digest(replay) == seal["hashes"]["labels.in"] == REPLAY,
        "Missing forecast or replay request",
    )
    return old, [*inputs, replay]


def control_keys(paths, panel):
    """Include the short decimal control seeds and their derived streams."""
    for line in paths[0].read_text().splitlines():
        token, bid, _, _, _, _, limit, play = line.split()
        base, _, frame = map(int, token.split("@"))
        yield base
        yield frame
        yield from range(int(bid), int(bid) + int(limit))
        for j in range(53):
            card = int(play) + j
            yield card
            if j < 52:
                yield card ^ panel.ALIAS
    for path in paths[1:]:
        for line in path.read_text().splitlines():
            token, _, *values = line.split()
            n, bank, price, perm, iid = map(int, values)
            base, _, frame = map(int, token.split("@"))
            yield base
            yield frame
            for q in range(n):
                yield (bank + q * panel.GOLDEN) & panel.MASK
                root = price ^ (q * panel.GOLDEN & panel.MASK)
                yield root
                yield root ^ 0x3F122B82
            for j in range(256):
                yield panel.event_key(price, j)
            for b in range(8):
                yield perm + b
                yield iid + b


def pilot_requests(root, reconstructed):
    """Use only the two request files and metadata bound by the #212 seal."""
    from experiments.ordered_measure import check
    from experiments.ordered_study.files import read
    from rl.measurement import digest

    check(digest(root / "complete.json") == PILOT_COMPLETE, "Wrong Vraag pilot")
    (done,) = read(root / "complete.json")
    check(
        done["passed"]
        and digest(root / "ledger.jsonl") == done["ledger"]
        and digest(root / "freeze.json") == done["freeze"]
        and read(root / "freeze.json")[0]["inventory"]
        == digest(root / "inventory.json")
        == PILOT_INVENTORY
        and read(root / "inventory.json") == [reconstructed],
        "Changed Vraag pilot inventory or ledger",
    )
    paths = []
    for kind, entry in zip(
        ("mechanism", "bank"), read(root / "ledger.jsonl"), strict=True
    ):
        name = kind + ".in"
        path = root / kind / name
        check(
            entry["kind"] == kind and digest(path) == entry["hashes"][name],
            "Changed Vraag pilot input",
        )
        paths.append(path)
    return paths


def inventory(
    archive,
    base,
    lead,
    paths,
    library,
    responders,
    pilot,
    samplers,
    controls,
    vraag,
    assessment,
):
    h = archived_reader(archive)
    import experiments.mechanism
    from experiments.ordered_measure import check
    from experiments.ordered_study.files import read
    from rl.measurement import digest

    # Only the new stream definitions come from this checkout.
    experiments.mechanism.__path__.append(
        str(Path(__file__).resolve().parent / "mechanism")
    )
    from experiments.mechanism import vraag_controls
    from experiments.mechanism import vraag_panel as panel

    check(
        [f.read_text() for f in controls]
        == [s for _, s in vraag_controls.inputs(pilot=True)]
        and [f.read_text() for f in assessment]
        == [s for _, s in vraag_controls.inputs()],
        "Invalid synthetic requests",
    )
    old, extra = requests(base)
    previous, files = h.prior_requests(
        lead, [Path(line) for line in paths.read_text().splitlines()]
    )
    files.extend(h.pilot_inputs(pilot, files))
    check(
        len(files) == 740
        and sorted(map(digest, files)) == old["files"]
        and digest(library) == old["library"]
        and digest(responders) == previous["previous"]
        and read(responders)[0]["excluded"]["samplers"] == old["samplers"],
        "Incomplete prior requests",
    )
    actual = {r["seed"] for r in read(library)}
    for path in files:
        actual.update(h.historical_keys(path))
    check(len(actual) == old["distinct"], "Prior key count")
    inputs = files + extra + controls
    # Six legacy meter checks intentionally link to the original case files.
    # Preserve the pinned multiset. Only the new additions must be fresh.
    earlier = {p.resolve() for p in files}
    added = {p.resolve() for p in extra + controls}
    check(
        len(added) == len(extra) + len(controls) and not added & earlier,
        "Duplicate added request",
    )
    for path in extra + controls:
        actual.update(h.historical_keys(path))
    synthetic = set(control_keys(controls, panel))
    sampled = h.sampler_keys(samplers, old["samplers"])
    check(len(sampled) == old["sampler_streams"] == 883, "Incomplete sampler streams")
    prior = actual | sampled | synthetic
    check(
        not any(
            panel.PILOT.base <= (seed ^ mask) >> 48 < panel.PILOT.base + 16
            for seed in prior
            for mask in (0, panel.ALIAS, h.V2)
        ),
        "Used Vraag namespace",
    )

    reserved = set()
    for spec, count, pin in [
        ((0xDD00, 16, 128, 4, 12), 410097, previous["archived"]),
        ((0xDD20, 16, 64, 1, 1), 18929, previous["pilot_keys"]),
        ((0xDD30, 144, 64, 1, 1), 170353, previous["reserved"]["sha256"]),
    ]:
        check(
            h.record(h.old_leads(*spec), reserved) == dict(count=count, sha256=pin),
            "Lead reservations",
        )
    check(
        len(reserved) == old["lead_slots"] == 599379
        and h.record(h.panel.reservation(h.panel.PILOT), reserved)
        == old["pilot_slots"]
        == h.PILOT_KEYS
        and h.record(h.panel.reservation(), reserved) == old["reserved"],
        "Changed dd40 or dd50 reservation",
    )
    reserved.update(prior)
    dd60 = set()
    new = h.record(panel.PILOT.reservation(), dd60, reserved)
    check(new == PILOT_KEYS, "Incomplete pilot reservation")
    reconstructed = dict(
        archive=ARCHIVE,
        previous=INVENTORY,
        complete=COMPLETE,
        labels=LABELS,
        library=old["library"],
        files=sorted(map(digest, inputs)),
        added=list(map(digest, extra)),
        controls=list(map(digest, controls)),
        samplers=old["samplers"],
        distinct=len(actual),
        sampler_streams=len(sampled),
        synthetic_streams=len(synthetic),
        lead_slots=old["lead_slots"],
        dd40=old["pilot_slots"],
        dd50=old["reserved"],
        reserved=new,
    )

    later = pilot_requests(vraag, reconstructed)
    added = later + assessment
    check(
        len({p.resolve() for p in added}) == len(added)
        and not {p.resolve() for p in added} & {p.resolve() for p in inputs},
        "Duplicate assessment input",
    )
    for path in added:
        actual.update(h.historical_keys(path))
    synthetic.update(control_keys(assessment, panel))
    reserved.update(dd60)
    reserved.update(actual)
    reserved.update(synthetic)
    check(
        not any(
            panel.STUDY.base <= (seed ^ mask) >> 48 < panel.STUDY.base + 16
            for seed in actual | sampled | synthetic
            for mask in (0, panel.ALIAS, h.V2)
        ),
        "Used assessment namespace",
    )
    study = h.record(panel.STUDY.reservation(), set(), reserved)
    check(study["count"] == 1359840, "Incomplete assessment reservation")
    return dict(
        reconstructed,
        pilot=PILOT_COMPLETE,
        pilot_inventory=PILOT_INVENTORY,
        dd60=new,
        reserved=study,
        distinct=len(actual),
        synthetic_streams=len(synthetic),
        files=sorted(reconstructed["files"] + list(map(digest, added))),
        pilot_requests=list(map(digest, later)),
        pilot_controls=reconstructed["controls"],
        controls=list(map(digest, assessment)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "base", "lead", "paths", "library", "responders", "pilot"):
        p.add_argument(name, type=Path)
    p.add_argument("samplers", type=Path, nargs=3)
    p.add_argument("controls", type=Path, nargs=5)
    p.add_argument("vraag", type=Path)
    p.add_argument("assessment", type=Path, nargs=5)
    args = p.parse_args()
    if not sys.flags.isolated:
        os.execv(sys.executable, [sys.executable, "-I", "-B", __file__, *sys.argv[1:]])
    print(json.dumps(inventory(**vars(args)), sort_keys=True))
