"""Verify the frozen forecasts before separate, synthetic asker-label release."""

import argparse
import subprocess
from dataclasses import asdict
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.files import CAPPED_DRIVERS, put, read, revision, run
from rl.measurement import digest

from . import responder as study

GENERATION = "04aa010aa37b3d1b100fa67538e9d5d168caada42698504265098cefa1f564fe"
FREEZE = "f91ad907f25a473819bcb1355f56f4de0c7da059bdea57fd96d44b8b18059035"


def verified(root, complete):
    """Require the independent completion pin and recheck all source and stage hashes."""
    check(
        digest(root / "complete.json") == complete
        and digest(root / "freeze.json") == FREEZE
        and not (root / "incomplete.json").exists(),
        "Wrong completion or freeze",
    )
    (plan,) = read(root / "freeze.json")
    (summary,) = read(root / "complete.json")
    probe = plan["probe"]
    check(
        summary["freeze"] == FREEZE
        and plan["design"] == asdict(study.ASSESS)
        and plan["inputs"] == study.ASSESS.jobs
        and probe["harness"] == GENERATION
        and read(root / "probe.json") == [probe]
        and digest(root / "probe") == probe["sha"]
        and summary["ledger"] == digest(root / "ledger.jsonl"),
        "Source or ledger mismatch",
    )
    entries = read(root / "ledger.jsonl")
    check(
        [item["name"] for item in entries]
        == [
            "auctions",
            "parity",
            "label-0",
            "label-1",
            "label-2",
            "replies-0",
            "replies-1",
            "replies-2",
        ],
        "Missing assessment stages",
    )
    left = study.ASSESS.cap
    for entry in entries:
        folder = root / entry["name"]
        check(
            {p.name: digest(p) for p in folder.iterdir()} == entry["hashes"],
            "Changed stage",
        )
        check(
            entry["before"] == left
            and 0 <= entry["spent"] <= left
            and entry["remaining"] == left - entry["spent"],
            "Unbalanced stage",
        )
        left -= entry["spent"]
    check(
        left == summary["remaining"] and summary["visits"] == study.ASSESS.cap - left,
        "Wrong final balance",
    )
    _, support, offers = study.work(
        "auctions", root / "auctions" / "teacher.out", [], study.ASSESS
    )
    check(support == summary["support"] and len(offers) > 0, "No verified offers")
    for name, rows in study.requests(offers, study.ASSESS):
        kind = "replies" if name.startswith("replies") else "bank"
        check(
            (root / name / (kind + ".in")).read_text().splitlines() == rows,
            "Changed comparison requests",
        )
    return summary, offers


def facts(path, offers):
    rows = path.read_text().splitlines()
    check(rows and rows[-1] == f"verified {len(offers)}", "Missing truth count")
    result = []
    by_hand = {}
    for i, (c, line) in enumerate(zip(offers, rows[:-1], strict=True)):
        kind, index, key, actor, asker, t, h = line.split()
        check(
            (kind, int(index), key, int(actor), int(asker))
            == ("facts", i, c["observation"], c["actor"], c["asker"])
            and 0 <= int(t) <= 13
            and 0 <= int(h) <= 37,
            "Wrong truth view or range",
        )
        value = (int(t), int(h))
        check(
            by_hand.setdefault(c["cluster"], value) == value,
            "Changed asker facts within one hand",
        )
        result.append(value)
    return result


def clean_revision():
    check(not subprocess.check_output(["git", "status", "--porcelain"]), "Dirty reader")
    return revision()


def release(root, complete, out):
    summary, offers = verified(root, complete)
    source = clean_revision()
    out.mkdir()
    run(
        root,
        out,
        "truth",
        study.reply_requests(offers, study.ASSESS, 0),
        cap=summary["remaining"],
    )
    check(
        study.charge((out / "truth.log").read_text(), summary["remaining"]) == 0,
        "Unexpected search during truth export",
    )
    facts(out / "truth.out", offers)
    verified(root, complete)
    check(clean_revision() == source, "Reader changed during export")
    put(
        out / "seal.json",
        dict(
            complete=complete,
            reader=source,
            hashes={p.name: digest(p) for p in sorted(out.iterdir())},
        ),
    )
    return digest(out / "seal.json")


def load(root, complete, folder, pin):
    summary, offers = verified(root, complete)
    check(digest(folder / "seal.json") == pin, "Unverified truth")
    (seal,) = read(folder / "seal.json")
    (manifest,) = read(folder / "truth.manifest")
    (done,) = read(folder / "truth.done")
    check(
        seal["complete"] == complete
        and seal["hashes"]
        == {p.name: digest(p) for p in folder.iterdir() if p.name != "seal.json"}
        and manifest["binary"] == read(root / "probe.json")[0]
        and manifest["revision"] == seal["reader"]
        and manifest["cmd"]
        == [
            str(root / "probe"),
            "--exact",
            CAPPED_DRIVERS["truth"],
            "--ignored",
            "--test-threads=1",
            "--show-output",
        ]
        and manifest["cap"] == summary["remaining"]
        and manifest["meter"] is None
        and digest(folder / "truth.in")
        == manifest["source"]
        == digest(root / "replies-0" / "replies.in")
        and digest(folder / "truth.out") == done["output"]
        and study.charge((folder / "truth.log").read_text(), summary["remaining"]) == 0,
        "Changed truth artifacts",
    )
    return offers, facts(folder / "truth.out", offers), summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("complete")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    print(release(args.root.resolve(), args.complete, args.out.resolve()))
