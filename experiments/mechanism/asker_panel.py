"""Generate held-apart asker observations and seal searches before settlement."""

import argparse
import json
from pathlib import Path

from experiments.ordered_measure import check
from experiments.ordered_study.depth import job, save
from experiments.ordered_study.files import init, put, revision, stamp
from rl.measurement import digest

from . import panel, runner
from .askers import openings


def screens():
    return [
        f"{(0xDC74 << 48) + i} {(0xDC75 << 48) + i * 256} 192 0 1" for i in range(64)
    ]


def requests(selected):
    inputs = screens()
    for i in list(selected)[:32]:
        base, opening, *_ = inputs[i].split()
        for j in range(6):
            key = i * 256 + j
            t = f"{base}@5@{(0xDC76 << 48) + key}"
            bid = (0xDC77 << 48) + key * 256
            play = (0xDC78 << 48) + key * 256
            yield dict(
                cluster=i,
                world=j,
                token=t,
                bid=bid,
                play=play,
                opening=int(opening),
                generator="strong",
                text=f"{t} {bid} 192 4 A 12 256 {play} {opening}",
            )


def views(games):
    """Only take pre-action prefixes. No subsequent holdings or bids enter a request."""
    offers = []
    roles = []
    choices = []
    for g in games:
        prefix = []
        seen = set()
        for s in g["steps"]:
            c = dict(
                s,
                cluster=g["cluster"],
                world=g["world"],
                token=g["token"],
                opening=g["opening"],
                prefix=list(prefix),
                id=f"{g['cluster']}-{g['world']}-{s['turn']}",
            )
            if s["phase"] == "bid" and 54 in s["legal"] and s["groups"] > 1:
                offers.append(c)
            if s["phase"] == "play" and s["actor"] == g["observer"]:
                tags = []
                if "turn" not in seen:
                    tags.append("turn")
                if s["groups"] > 1 and "first" not in seen:
                    tags.append("first")
                seen.update(tags)
                c["stages"] = tags
                if "first" in tags:
                    choices.append(c)
                if tags and c["contract"] == "Vraag + meegaan":
                    roles.append(c)
            prefix.append(s["choice"])
    return offers, roles, choices


def offer_input(c, k):
    key = (c["cluster"] << 24) + (c["world"] << 12) + c["turn"]
    return f"{panel.position(c)} volunteer 1 {(0xDC7C << 48) + key * 4 + k} {((0xDC79 + k) << 48) + key} 4 2 2 0.05 0.5"


def predictions(root, folder, games):
    offers, roles, choices = views(games)
    for name, cases in (("offers", offers), ("roles", roles), ("panel", choices)):
        save(folder / (name + ".jsonl"), cases)
    if offers:
        job(
            root,
            folder / "volunteer",
            "bank",
            [offer_input(c, k) for c in offers for k in range(3)],
        )
    if roles:
        job(
            root,
            folder / "roles",
            "bank",
            [
                panel.search(c, a, "review", 96, w).replace(" paired ", " tricks ")
                for c in roles
                for w in (11, 12)
                for a in "AB"
            ],
        )
    if choices:
        allocations = runner.allocation(root, folder, choices)
        runner.select(root, folder, choices, allocations)


def seal(folder):
    return {
        str(p.relative_to(folder)): digest(p)
        for pattern in ("*.jsonl", "*/*.out", "*/*.manifest", "*/*.in")
        for p in sorted(folder.glob(pattern))
    }


def run(root, probe, source, sha, limit):
    from wiezen_core import _wiezen_core as native

    check(digest(probe) == sha, "Wrong probe")
    if not root.exists():
        init(root, probe, source, native)
    info = json.loads((root / "probe.json").read_text())
    check(
        info["sha"] == sha == digest(root / "probe") and info["revision"] == source,
        "Wrong source",
    )
    opening = job(root, root / "screen", "teacher", screens())
    selected, _ = openings(opening.read_text(), screens())
    jobs = list(requests(selected))
    print(
        stamp(),
        "screened",
        64,
        "qualified",
        len(selected),
        "redraws",
        len(jobs),
        flush=True,
    )
    for start in range(0, len(jobs), 48):
        i = start // 48
        if i >= limit:
            return
        batch = jobs[start : start + 48]
        folder = root / f"batch-{i}"
        folder.mkdir(exist_ok=True)
        marker = folder / "sealed.json"
        if marker.exists():
            check(
                json.loads(marker.read_text())["files"] == seal(folder),
                "Changed predictions",
            )
            continue
        teacher = job(root, folder / "teacher", "mechanism", [r["text"] for r in batch])
        text = teacher.read_text()
        games, _ = panel.parse(text, batch)
        first = [
            x.split()[2:15]
            for x in text.splitlines()
            if x.startswith("step ") and x.split()[2] == "0"
        ]
        check(
            first == [selected[r["cluster"]] for r in batch]
            and all(g["observer"] == g["steps"][0]["actor"] for g in games),
            "Opening replay mismatch",
        )
        save(folder / "games.jsonl", games)
        predictions(root, folder, games)
        put(marker, dict(files=seal(folder), revision=revision(), end=stamp()))
        print(stamp(), i, "forecasts sealed", len(batch), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("probe", type=Path)
    p.add_argument("source")
    p.add_argument("sha")
    p.add_argument("--limit", type=int, choices=range(1, 5), default=4)
    run(**vars(p.parse_args()))
