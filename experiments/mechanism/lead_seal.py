"""Export labels only after an independently checked, complete forecast ledger."""

import argparse
from pathlib import Path

from experiments.ordered_measure import blocks, check, labels
from experiments.ordered_study.files import CAPPED_DRIVERS, position, put, read, run
from rl.measurement import digest

from . import lead_checks as checks
from . import lead_cost as study
from . import lead_streams as streams
from .volunteer import panel

FREEZE = "cc6523e864a17d0d33bddff7bd5f688b557cd5c5513d7d19f770f150fb702ce7"
GENERATION = "af6271f92ac2d9adf1ce6a5052884cc0454130ebbcbdd4d782d29d2f472235f5"
TRUTH = "lead_truth"


def verified(root, complete):
    check(
        digest(root / "complete.json") == complete
        and digest(root / "freeze.json") == FREEZE
        and read(root / "probe.json")[0]["harness"] == GENERATION,
        "Unverified forecast completion",
    )
    summary = study.execute(root, FREEZE, audit=True, generator=GENERATION)
    games, _ = panel(
        (root / "auctions" / "teacher.out").read_text().splitlines(),
        streams.teacher_jobs(),
    )
    active = [g for g in games if g["end"] == "Play"]
    check(active and len(active) == summary["complete_deals"], "Missing openings")
    pairs = checks.pairs(
        active, (root / "openings" / "lead_pair.out").read_text().splitlines()
    )
    # One physical label per branch shared by both repeats, including coincident leads.
    views = [view for i, (_, view, _, _) in enumerate(checks.jobs(pairs)) if i % 4 < 2]
    check(len(views) == summary["pairs"], "Missing branch")
    return summary, views


def parse_label(view, block):
    check(
        [r[0] for r in block]
        == [
            "case",
            "public",
            "voids",
            "legal",
            "bids",
            "known",
            "feasible",
            "truth",
            "actual",
            *["facts"] * 4,
        ],
        "Wrong truth layout",
    )
    # The pair's legal count describes the leader, not the next player's menu.
    menu = list(map(int, block[3][1:]))
    check(
        0 < len(menu) == len(set(menu)) <= 13 and set(menu) <= set(range(52)),
        "Bad observer menu",
    )
    label = labels(dict(view, played=1, legal=menu), block[:8])
    _, leader, groups, size = block[8]
    leader, groups, size = map(int, (leader, groups, size))
    legal = view["legal"]
    check(
        leader == view["leader"]
        and 1 <= groups <= legal
        and 1 <= size <= legal - groups + 1
        and (groups == 1) == (size == legal),
        "Bad actual group",
    )
    facts = [tuple(map(int, row[1:])) for row in block[9:]]
    check(
        [p for p, _, _ in facts] == list(range(4))
        and all(0 <= t <= 13 and 0 <= h <= 37 for _, t, h in facts)
        and sum(t for _, t, _ in facts) == 13
        and sum(h for _, _, h in facts) == 40,
        "Bad hand facts",
    )
    card = view["prefix"][-1]
    owners = label["known"] | label["truth"] | {card: leader}
    check(
        set(owners) == set(range(52))
        and all(list(owners.values()).count(p) == 13 for p in range(4))
        and all(label["known"].get(c) == view["actor"] for c in menu)
        and card not in menu,
        "Invalid physical replay",
    )
    return dict(label=label, groups=groups, size=size, menu=menu), (
        owners,
        groups,
        facts,
        block[1],
    )


def inspect(folder, views):
    rows = []
    previous = None
    for view, block in zip(
        views, blocks((folder / "lead_truth.out").read_text().splitlines()), strict=True
    ):
        result, identity = parse_label(view, block)
        if len(rows) % 2:
            check(identity == previous, "Different pre-lead hands")
            if view["teacher"] == view["uniform"]:
                check(rows[-1] == result, "Coincident labels differ")
        previous = identity
        rows.append(result)
    return rows


def hashes(folder):
    return {
        f.name: digest(f) for f in sorted(folder.iterdir()) if f.name != "seal.json"
    }


def validate(root, summary, folder, views, source):
    (manifest,) = read(folder / "lead_truth.manifest")
    (done,) = read(folder / "lead_truth.done")
    path = folder / "lead_truth.in"
    check(
        manifest["revision"] == source
        and manifest["binary"] == read(root / "probe.json")[0]
        and manifest["cmd"]
        == [
            str(root / "probe"),
            "--exact",
            CAPPED_DRIVERS[TRUTH],
            "--ignored",
            "--test-threads=1",
            "--show-output",
        ]
        and manifest["cap"] == summary["remaining"]
        and manifest["meter"] is None
        and done["prices"] is None
        and digest(path) == manifest["source"]
        and path.read_text() == "".join(position(v) + "\n" for v in views)
        and digest(folder / "lead_truth.out") == done["output"]
        and study.charge((folder / "lead_truth.log").read_text(), summary["remaining"])
        == 0,
        "Changed truth or nonzero charge",
    )
    return inspect(folder, views)


def release(root, complete, out):
    source = study.clean()
    summary, views = verified(root, complete)
    check(
        study.clean() == source
        and not out.is_relative_to(root)
        and not out.is_relative_to(Path.cwd()),
        "Reader changed or unsafe export path",
    )
    out.mkdir()
    run(root, out, TRUTH, [position(v) for v in views], cap=summary["remaining"])
    validate(root, summary, out, views, source)
    verified(root, complete)
    check(study.clean() == source, "Reader changed before sealing")
    put(
        out / "seal.json",
        dict(complete=complete, reader=source, branches=len(views), hashes=hashes(out)),
    )
    return digest(out / "seal.json")


def load(root, complete, folder, pin):
    check(digest(folder / "seal.json") == pin, "Unverified truth")
    (seal,) = read(folder / "seal.json")
    check(
        seal["complete"] == complete and seal["hashes"] == hashes(folder),
        "Changed label seal",
    )
    summary, views = verified(root, complete)
    check(len(views) == seal["branches"], "Different branch count")
    return summary, views, validate(root, summary, folder, views, seal["reader"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    print(release(args.root.resolve(), args.complete, args.out.resolve()))
