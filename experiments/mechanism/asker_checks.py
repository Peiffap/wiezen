"""Audit synchronized native rows and keep outcomes separate until all views are fixed."""

import json
from math import isclose
from statistics import mean

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check, header
from experiments.ordered_study.depth import job
from experiments.ordered_study.files import put, read, revision
from rl.measurement import digest

from . import runner
from .asker_panel import requests, screens, seal
from .askers import openings


def price_menu(c, rows):
    menu = {}
    for tag, seat, a, ev, prob in rows:
        check(
            tag == "price"
            and int(seat) == c["actor"]
            and int(a) not in menu
            and 0 < float(prob) < 1,
            "Invalid price",
        )
        menu[int(a)] = float(ev), float(prob)
    check(
        list(menu) == c["legal"] and isclose(sum(p for _, p in menu.values()), 1),
        "Incomplete menu",
    )
    return menu


def volunteer(c, rows):
    header(c, rows)
    summary = rows[-1]
    check(
        len(summary) == 4 and summary[:2] == ["volunteer", str(c["actor"])],
        "Missing volunteer",
    )
    menu = price_menu(c, rows[1:-1])
    p, m = map(float, summary[2:])
    check(
        menu[54][1] == p
        and isclose(
            m,
            menu[54][0] - max(v for a, (v, _) in menu.items() if a != 54),
            abs_tol=1e-10,
        ),
        "Inconsistent join",
    )
    return p, m


def role(c, rows, arm):
    result = decision(
        c, [r for r in rows if r[0] not in ("joined", "tricks")], arm, "review", 96
    )
    action = result["actions"][c["choice"]][0]
    key = [str(action["rep"]), "0"]
    (joined,) = [r for r in rows if r[0] == "joined" and r[1:3] == key]
    actor, asker, partner = map(int, joined[3:6])
    n, w, w2, *totals = map(float, joined[7:])
    check(
        actor == asker == c["actor"]
        and partner in range(4)
        and partner != actor
        and joined[6] == "-"
        and len(totals) == 4
        and n == 96
        and w > 0
        and w2 > 0
        and isclose(w * w / w2, action["ess"])
        and isclose(sum(totals), 13 * w),
        "Invalid role totals",
    )
    hist = {}
    for r in rows:
        if r[0] == "tricks" and r[1:3] == key:
            seat = int(r[3])
            values = [float(x) / w for x in r[4:]]
            check(
                seat in (asker, partner)
                and seat not in hist
                and len(values) == 14
                and min(values) >= 0
                and isclose(sum(values), 1)
                and isclose(
                    sum(i * p for i, p in enumerate(values)),
                    totals[seat] / w,
                    abs_tol=1e-10,
                ),
                "Invalid role distribution",
            )
            hist[seat] = values
    check(set(hist) == {asker, partner}, "Missing role")
    return dict(
        asker=asker,
        volunteer=partner,
        hist=hist,
        p=action["positive"],
        ess=action["ess"],
        visits=result["visits"],
    )


def views(folder):
    for kind, reader in (("offers", "volunteer"), ("roles", "roles")):
        cases = read(folder / (kind + ".jsonl"))
        if not cases:
            continue
        with (folder / reader / "bank.out").open() as f:
            it = blocks(f)
            for c in cases:
                if kind == "offers":
                    p, m = zip(*(volunteer(c, next(it)) for _ in range(3)), strict=True)
                    yield (
                        kind,
                        dict(
                            **c,
                            ps=p,
                            ms=m,
                            p=mean(p),
                            margin=mean(m),
                            joined=int(c["choice"] == 54),
                        ),
                    )
                else:
                    both = [
                        {arm: role(c, next(it), arm) for arm in "AB"} for _ in range(2)
                    ]
                    yield kind, dict(**c, forecasts=both)
            check(next(it, None) is None, "Unexpected rows")


def folders(root):
    check((root / "screen/teacher.done").is_file(), "Missing screen")
    screen = job(root, root / "screen", "teacher", screens())
    selected, _ = openings(screen.read_text(), screens())
    expected = list(requests(selected))
    check(expected, "No qualifying openings")
    out = []
    for i in range(0, len(expected), 48):
        folder = root / f"batch-{i // 48}"
        marker = json.loads((folder / "sealed.json").read_text())
        check(marker["files"] == seal(folder), "Modified batch")
        games = read(folder / "games.jsonl")
        check(
            [g["text"] for g in games] == [r["text"] for r in expected[i : i + 48]],
            "Missing redraws",
        )
        # Audit all proposals and distributions before requesting settlement.
        for _ in views(folder):
            pass
        out.append(folder)
    return out


def evaluate(root):
    check(
        digest(root / "probe") == json.loads((root / "probe.json").read_text())["sha"],
        "Wrong binary",
    )
    batches = folders(root)
    for folder in batches:
        dest = root / ("evaluation-" + folder.name)
        dest.mkdir(exist_ok=True)
        choices = read(folder / "panel.jsonl")
        if choices:
            runner.fixed(root, dest, choices, False)
        games = read(folder / "games.jsonl")
        path = job(
            root,
            dest / "actual",
            "joined_settlement",
            [
                g["token"] + " " + ",".join(str(s["choice"]) for s in g["steps"])
                for g in games
            ],
        )
        marker = dest / "complete.json"
        if marker.exists():
            check(
                json.loads(marker.read_text())["files"] == seal(dest),
                "Changed evaluation",
            )
        else:
            put(
                marker,
                dict(
                    files=seal(dest),
                    revision=revision(),
                    source=digest(folder / "sealed.json"),
                ),
            )
        print(folder.name, len(games), len(choices), digest(path), flush=True)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    evaluate(p.parse_args().root.resolve())
