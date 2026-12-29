"""One native replay per registered view, separately sealed before scoring."""

import argparse
from pathlib import Path

from experiments.ordered_measure import PHASES, blocks, check, labels
from experiments.ordered_study.files import put, read, run
from rl.measurement import digest

from . import vraag_assessment as cost
from . import vraag_checks as checks
from . import vraag_panel as panel
from .panel import position

HARNESS = "52e704a53ccbbcc816b7cd2acb717cc1bc01d79687d8e16a2e34c74d9caa4043"
FREEZE = "fc195d1a89ca7a90586d24d5dc9b606ea5bc2aa0c222965dacfdfa28779b945e"


def hashes(folder):
    return {
        f.name: digest(f) for f in sorted(folder.iterdir()) if f.name != "seal.json"
    }


def verified(root, complete):
    """Require the independent audit's digest, full ledgers and both work gates."""
    check(
        digest(root / "complete.json") == complete
        and not (root / "incomplete.json").exists(),
        "Unapproved completion",
    )
    (done,) = read(root / "complete.json")
    check(
        done["freeze"] == digest(root / "freeze.json") == FREEZE
        and done["ledger"] == digest(root / "ledger.jsonl")
        and done["passed"] is True
        and done["gates"]
        == checks.gate(done["groups"]["strong"])
        == {"I": True, "C": True},
        "Incomplete or failed work gate",
    )
    (plan,) = read(root / "freeze.json")
    info = plan["probe"]
    check(
        info["harness"] == HARNESS
        and plan["cap"] == panel.LIMIT
        and info["revision"] == cost.SOURCE
        and read(root / "probe.json") == [info]
        and info["sha"] == digest(root / "probe") == cost.PROBE
        and digest(root / "inventory.json") == plan["inventory"] == cost.EXCLUSIONS
        and plan["inputs"] == cost.inputs(),
        "Study pin mismatch",
    )
    games, views, coverage = panel.trajectories(
        (root / "mechanism/mechanism.out").read_text()
    )
    check(views and coverage == done["coverage"], "Changed teacher coverage")
    balance = panel.LIMIT
    for entry, (kind, commands) in zip(
        read(root / "ledger.jsonl"),
        (("mechanism", plan["inputs"]), ("bank", list(panel.requests(views)))),
        strict=True,
    ):
        folder = root / kind
        spent = cost.verify_stage(folder, kind, info, commands, balance)
        check(
            entry["kind"] == kind
            and entry["hashes"] == cost.files(folder)
            and entry["before"] == balance
            and entry["spent"] == spent
            and entry["remaining"] == balance - spent
            and entry["rows"] == len(commands)
            and entry["output_bytes"] == (folder / (kind + ".out")).stat().st_size,
            "Stage identity or charge mismatch",
        )
        if kind == "mechanism":
            check(
                entry["detail"] == coverage
                and sum(g["visits"] for g in games) == spent,
                "Changed teacher debit",
            )
        else:
            check(
                entry["detail"]
                == {
                    a: sum(done["groups"][g][a + "_visits"] for g in checks.GENERATORS)
                    for a in checks.ARMS
                }
                and sum(entry["detail"].values()) == spent,
                "Changed bank debit",
            )
        balance -= spent
    check(
        done["remaining"] == balance and done["visits"] == panel.LIMIT - balance,
        "Unbalanced study",
    )
    return games, views


def commands(views):
    return [position(c) for c in views]


def inspect(games, views, rows):
    """Only these later auction prefixes have all 52 original cards in hand."""
    frames = {}
    hands = {}
    result = {}
    for c, block in zip(views, blocks(rows), strict=True):
        g = games[panel.slot(c)]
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
                "view",
            ]
            + ["facts"] * 4,
            "Incomplete label rows",
        )
        label = labels(c, block[:8])
        _, seat, phase, contract, played, groups = block[8]
        check(
            (
                int(seat),
                PHASES[phase],
                contract.replace("_", " "),
                int(played),
                int(groups),
                label["voids"],
            )
            == (
                c["actor"],
                c["phase"],
                c["contract"],
                c["played"],
                c["groups"],
                c["voids"],
            )
            and c["phase"] == "bid"
            and c["played"] == 0
            and label["primary"] == label["partner"] == "-"
            and (
                int(block[1][2]),
                label["turned"],
                label["declaration"],
                label["caller"],
            )
            == (g["dealer"], g["turned"], g["declaration"], g["caller"])
            and label["events"] == [(s, a) for s, a, _ in c["events"]],
            "Changed label context",
        )
        facts = {}
        for _, p, t, h in block[9:]:
            p, t, h = int(p), int(t), int(h)
            check(
                p == len(facts) and 0 <= t <= 13 and 0 <= h <= 37,
                "Invalid seat or count",
            )
            facts[p] = {"T": t, "H": h}
        owners = label["known"] | label["truth"]
        i, w = c["cluster"], c["world"]
        observer = {card for card, p in label["known"].items() if p == c["actor"]}
        frame = (owners, label["known"], label["feasible"], facts)
        check(
            all(list(owners.values()).count(p) == 13 for p in range(4))
            and sum(x["T"] for x in facts.values()) == 13
            and sum(x["H"] for x in facts.values()) == 40
            and frames.setdefault((i, w), frame) == frame
            and hands.setdefault(i, (observer, facts[c["actor"]]))
            == (observer, facts[c["actor"]]),
            "Changed original hand or frame",
        )
        check(c["id"] not in result, "Repeated view")
        result[c["id"]] = (label, facts)
    return result


def read_labels(root, folder, games, views, source):
    src = folder / "labels.in"
    out = folder / "labels.out"
    (meta,) = read(folder / "labels.manifest")
    (end,) = read(folder / "labels.done")
    check(
        set(hashes(folder))
        == {"labels." + x for x in ("manifest", "in", "out", "log", "done")}
        and meta["revision"] == source
        and meta["binary"] == read(root / "probe.json")[0]
        and meta["source"] == digest(src)
        and src.read_bytes() == "".join(x + "\n" for x in commands(views)).encode()
        and meta["cmd"]
        == [
            str(root / "probe"),
            "ordered_labels",
            "--ignored",
            "--nocapture",
            "--test-threads=1",
        ]
        and meta["meter"] is None
        and "cap" not in meta
        and "test result: ok. 1 passed; 0 failed;"
        in (folder / "labels.log").read_text()
        and end["output"] == digest(out)
        and end["prices"] is None,
        "Changed replay job",
    )
    with out.open() as f:
        return inspect(games, views, f)


def support(records, label):
    for (owners, _), _ in records.values():
        check(
            owners.keys() == label["truth"].keys()
            and all(
                prob == 0 or label["feasible"][card] & (1 << seat)
                for card, ps in owners.items()
                for seat, prob in enumerate(ps)
            ),
            "Missing card or impossible owner mass",
        )


def paired(root, views, truth):
    """Stream a single view at a time through the original bank checks."""
    with (root / "bank/bank.out").open() as f:
        for index, c in enumerate(views):
            base = {}
            bank = []
            label, facts = truth[c["id"]]
            for r in range(panel.REPEATS):
                price = panel.STUDY.seeds(panel.slot(c), r)[1]
                checks.bank(
                    f,
                    index * panel.REPEATS + r,
                    c,
                    price,
                    panel.PROPOSALS,
                    base,
                    capture=bank,
                )
                support(bank[-1]["records"], label)
            yield c, bank, label, facts
        check(next(f, None) is None, "Extra bank rows")


def release(root, complete, folder):
    source = cost.clean()
    games, views = verified(root, complete)
    check(
        folder.is_absolute()
        and folder == root.parent / "truth"
        and not folder.resolve().is_relative_to(Path.cwd()),
        "Expected fresh sibling truth directory",
    )
    folder.mkdir()
    run(root, folder, "labels", commands(views))
    files = hashes(folder)
    truth = read_labels(root, folder, games, views, source)
    count = sum(1 for _ in paired(root, views, truth))
    verified(root, complete)
    check(
        cost.clean() == source and files == hashes(folder) and len(views) == count,
        "Changed during replay",
    )
    put(
        folder / "seal.json",
        dict(
            source=source, complete=complete, freeze=FREEZE, views=count, hashes=files
        ),
    )
    return digest(folder / "seal.json")


def opened(root, complete, folder, pin, source):
    check(digest(folder / "seal.json") == pin, "Unapproved labels")
    (info,) = read(folder / "seal.json")
    check(
        info["complete"] == complete
        and info["freeze"] == FREEZE
        and info["source"] == source
        and hashes(folder) == info["hashes"],
        "Changed label files or reader",
    )
    games, views = verified(root, complete)
    truth = read_labels(root, folder, games, views, source)
    check(len(truth) == info["views"], "Label count")
    return views, truth


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("folder", type=Path)
    print(release(**vars(p.parse_args())))
