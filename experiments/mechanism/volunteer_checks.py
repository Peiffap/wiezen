"""Reconstruct the frozen panel and every command before scoring, without searches."""

from itertools import groupby

from experiments.ordered_measure import blocks, check, header
from experiments.ordered_study.costs import prices
from experiments.ordered_study.files import read
from rl.measurement import digest

from .asker_checks import price_menu
from .volunteer import SHA, SOURCE, STUDIES, panel, proxy, selection, teachers, validate


def stage(root, info, name, commands, kind="bank", meter=None):
    folder = root / name
    src = folder / (kind + ".in")
    out = folder / (kind + ".out")
    (manifest,) = read(folder / (kind + ".manifest"))
    (done,) = read(folder / (kind + ".done"))
    check(
        manifest["binary"] == info
        and manifest["revision"] == info["harness"]
        and manifest["meter"] == meter
        and manifest["cmd"][1:]
        == ["ordered_" + kind, "--ignored", "--nocapture", "--test-threads=1"]
        and src.read_text().splitlines() == commands
        and digest(src) == manifest["source"]
        and digest(out) == done["output"]
        and done["prices"] == (None if meter is None else digest(folder / "prices")),
        "Changed volunteer stage " + name,
    )
    return out


def priced(c, block, meter, n, *, full=False):
    header(c, block)
    menu = price_menu(c, block[1:])
    visits = 0
    for (a, (ev, p)), r in zip(menu.items(), meter, strict=True):
        check(
            r["call"] == r["proved"] == "0"
            and r["status"] == "actor"
            and r["observed"] == "-"
            and int(r["observer"]) == int(r["actor"]) == c["actor"]
            and int(r["event"]) == c["turn"]
            and int(r["worlds"]) == n
            and int(r["action"]) == a
            and float(r["points"]) == ev
            and float(r["probability"]) == p
            and int(r["visits"]) >= int(r["iv"]) + int(r["av"]) >= 0,
            "Price meter mismatch",
        )
        visits += int(r["visits"])
    result = dict(p=menu[54][1], visits=visits)
    if full:
        result["menu"] = menu
    return result


def sealed_info(root):
    (info,) = read(root / "probe.json")
    check(
        info["sha"] == SHA == digest(root / "probe") and info["revision"] == SOURCE,
        "Wrong probe",
    )
    (sealed,) = read(root / "sealed.json")
    check(
        sealed == {f: digest(root / f) for f in ("games.jsonl", "offers.jsonl")},
        "Unsealed panel",
    )
    return info


def replay(root, study):
    """Verify the seal, teacher choices and all independent response replays."""
    info = sealed_info(root)
    start, arms = STUDIES[study]
    requests = teachers(start)
    games, offers = panel(
        stage(root, info, "auctions", requests, "teacher").read_text().splitlines(),
        requests,
    )
    check(
        games == read(root / "games.jsonl") and offers == read(root / "offers.jsonl"),
        "Panel changed",
    )
    if not offers:
        return info, games, offers

    def selections(name, domain):
        path = stage(root, info, name, [selection(c, domain) for c in offers])
        with path.open() as f:
            return validate(offers, f, name == "parity")

    selections("parity", start + 1)
    for c in offers:
        c.update(actor_repeats=[], **{key: [] for key in arms})
    for k in range(3):
        for c, r in zip(offers, selections(f"repeat-{k}", start + 2 + k), strict=True):
            c["actor_repeats"].append(r)
    return info, games, offers


def load(root, study="depth"):
    info, games, offers = replay(root, study)
    start, arms = STUDIES[study]
    for k in range(3 if offers else 0):
        for key, (n, scale) in arms.items():
            label = n if study == "depth" else scale
            path = stage(
                root,
                info,
                f"prices-{label}-{k}",
                [proxy(c, k, n, scale, start) for c in offers],
                meter=0,
            )
            groups = groupby(prices(path.parent / "prices"), lambda r: int(r["case"]))
            with path.open() as f:
                for i, (c, b, (j, rows)) in enumerate(
                    zip(offers, blocks(f), groups, strict=True)
                ):
                    check(i == j, "Misordered price cases")
                    c[key].append(priced(c, b, rows, n, full=study == "scale"))
    return games, offers
