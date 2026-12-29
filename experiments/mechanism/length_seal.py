"""Release synthetic replay labels only against an audited, complete assessment."""

import argparse
from pathlib import Path

from experiments.ordered_measure import PHASES, blocks, check, labels
from experiments.ordered_study.files import CAPPED_DRIVERS, put, read, run
from rl.measurement import digest

from . import length_cost as cost
from . import length_history as history
from . import length_panel as panel
from .panel import position

HARNESS = "113d1b0bae62a20164a0f1b3a863d799e4968b1e3ee6a979765be55bb2a12c99"
FREEZE = "2de214e61ff14689f7b335252f60687170fde2eba899dae15b946235e15b14a8"


def hashes(folder):
    return {
        f.name: digest(f) for f in sorted(folder.iterdir()) if f.name != "seal.json"
    }


def stages(views):
    yield "teachers", "mechanism", cost.teacher_jobs()
    for rep in range(5):
        inputs = list(panel.requests(views, rep))
        if inputs:
            yield f"banks-{rep}", "bank", inputs


def verified(root, complete):
    """The supplied digest must come from the separate full collection audit."""
    check(
        digest(root / "complete.json") == complete
        and not (root / "incomplete.json").exists(),
        "Unapproved completion",
    )
    (done,) = read(root / "complete.json")
    check(
        digest(root / "freeze.json") == done["freeze"] == FREEZE
        and digest(root / "ledger.jsonl") == done["ledger"],
        "Changed registration or ledger",
    )
    (plan,) = read(root / "freeze.json")
    info = plan["probe"]
    check(
        plan["design"] == panel.STUDY._asdict()
        and plan["cap"] == panel.LIMIT
        and plan["inputs"] == cost.teacher_jobs()
        and info["harness"] == HARNESS
        and info["revision"] == history.SOURCE
        and digest(root / "probe") == info["sha"] == history.PROBE
        and digest(root / "inventory.json") == plan["inventory"]
        and read(root / "probe.json") == [info],
        "Study pin mismatch",
    )
    entries = read(root / "ledger.jsonl")
    check(
        entries
        and all(entry["hashes"] == hashes(root / entry["name"]) for entry in entries),
        "Changed forecast files",
    )
    games, views, coverage = panel.trajectories(
        (root / "teachers/mechanism.out").read_text()
    )
    balance = panel.LIMIT
    for e, (name, kind, inputs) in zip(entries, stages(views), strict=True):
        folder = root / name
        src = folder / (kind + ".in")
        (meta,) = read(folder / (kind + ".manifest"))
        (end,) = read(folder / (kind + ".done"))
        check(
            e["name"] == name
            and e["kind"] == kind
            and e["rows"] == len(inputs)
            and src.read_bytes() == ("".join(line + "\n" for line in inputs)).encode()
            and meta["revision"] == HARNESS
            and meta["binary"] == info
            and meta["source"] == digest(src)
            and meta["event_keys"] == (kind == "bank")
            and meta["meter"] is None
            and meta["cmd"]
            == [
                str(root / "probe"),
                "--exact",
                CAPPED_DRIVERS[kind],
                "--ignored",
                "--test-threads=1",
                "--show-output",
            ]
            and end["output"] == digest(folder / (kind + ".out"))
            and end["prices"] is None,
            "Stage identity mismatch",
        )
        charge = cost.charge((folder / (kind + ".log")).read_text(), balance)
        check(
            e["before"] == balance == meta["cap"]
            and e["spent"] == charge
            and e["remaining"] == balance - charge,
            "Changed native debit",
        )
        if kind == "mechanism":
            check(
                coverage == done["coverage"] == e["detail"]
                and sum(g["visits"] for g in games) == charge,
                "Changed teacher coverage",
            )
        else:
            d = e["detail"]
            check(
                d["pairs"] * 2 == len(inputs)
                and d["A_visits"] + d["B_visits"] == charge,
                "Changed bank charge",
            )
        balance -= charge
    check(
        done["visits"] == panel.LIMIT - balance
        and done["remaining"] == balance
        and cost.matched(entries)["pairs"] == done["pairs"],
        "Unbalanced completion",
    )
    return games, views


def commands(views):
    return [position(c) for c in views]


def inspect(games, views, rows):
    """Reconcile identities, public constraints and original strength counts only."""
    original = {(g["cluster"], g["world"], g["generator"]): g for g in games}
    facts_by_frame = {}
    observer_facts = {}
    result = {}
    for c, block in zip(views, blocks(rows), strict=True):
        i, w = c["cluster"], c["world"]
        g = original[i, w, c["generator"]]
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
            and (
                int(block[1][2]),
                label["turned"],
                label["declaration"],
                label["caller"],
            )
            == (g["dealer"], g["turned"], g["declaration"], g["caller"])
            and label["events"] == [e for e in c["events"] if e[1] != 80],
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
        check(
            sum(x["T"] for x in facts.values()) == 13
            and sum(x["H"] for x in facts.values()) == 40
            and facts_by_frame.setdefault((i, w), facts) == facts
            and observer_facts.setdefault(i, facts[c["actor"]]) == facts[c["actor"]],
            "Changed original hand facts",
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
        meta["revision"] == source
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
        and "1 passed;" in (folder / "labels.log").read_text()
        and end["output"] == digest(out)
        and end["prices"] is None,
        "Changed replay job",
    )
    with out.open() as f:
        return inspect(games, views, f)


def release(root, complete, folder):
    source = cost.clean()
    games, views = verified(root, complete)
    check(
        views
        and folder.is_absolute()
        and not folder.resolve().is_relative_to(root.resolve())
        and not folder.resolve().is_relative_to(Path.cwd()),
        "Use a fresh external label directory",
    )
    folder.mkdir()
    run(root, folder, "labels", commands(views))
    files = hashes(folder)
    truth = read_labels(root, folder, games, views, source)
    check(
        cost.clean() == source
        and files == hashes(folder)
        and digest(root / "complete.json") == complete
        and digest(root / "probe") == history.PROBE,
        "Changed during replay",
    )
    put(
        folder / "seal.json",
        dict(
            source=source,
            complete=complete,
            freeze=FREEZE,
            views=len(truth),
            hashes=files,
        ),
    )
    return digest(folder / "seal.json")


def opened(root, complete, folder, seal, source):
    check(digest(folder / "seal.json") == seal, "Unapproved labels")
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
    return games, views, truth


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("folder", type=Path)
    print(release(**vars(p.parse_args())))
