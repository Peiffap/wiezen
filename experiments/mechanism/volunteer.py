"""Generate fresh invitations, verify exact replay, then repeat both price and choice."""

import argparse
from pathlib import Path

from experiments.ordered_decisions import decision
from experiments.ordered_measure import blocks, check
from experiments.ordered_study.files import init, lines, position, put, run, stamp
from rl.measurement import digest

SOURCE = "b94b789bd4f1d817d4789f3cf3a6696bc6aee4baf79b8782d902a56bcd4abae0"
SHA = "889fb5088fd8ea199be360d89bc4f951a5d6d5c0dc35ef69bdd7d983d7f0f14b"


def key(domain, i, turn):
    check(0 <= i < 144 and 0 <= turn < 256, "Outside reserved streams")
    return (domain << 48) + i * 256 + turn


# First seed domain and paired (worlds, scale) settings, in launch order.
STUDIES = {
    "depth": (0xDC90, {"four": (4, 2), "sixteen": (16, 2)}),
    "scale": (0xDCA0, {"two": (4, 2), "one": (4, 1)}),
}


def teachers(start=0xDC90):
    return [f"{(start << 48) + i} {key(start + 1, i, 0)} 192 0 256" for i in range(144)]


def panel(rows, requests):
    games, offers = [], []
    source = iter(rows)
    asks = 0
    for i, request in enumerate(requests):
        deal, stream, *_ = request.split()
        prefix = []
        visits = exchanges = 0
        while True:
            row = next(source, "").split()
            check(len(row) >= 3 and int(row[1]) == i, "Missing teacher row")
            if row[0] == "end":
                check(prefix and row[2:] in (["Done"], ["Play"]), "Truncated auction")
                break
            (
                _,
                _,
                turn,
                phase,
                obs,
                actor,
                size,
                rng,
                act,
                cost,
                draws,
                played,
                _,
                menu,
                groups,
            ) = row
            legal = list(map(int, menu.split(",")))
            t = len(prefix)
            exchange = phase == "Exchange"
            check(
                row[0] == "step"
                and phase in ("Auction", "Alone", "Exchange")
                and played == "0"
                and int(turn) == t < 256
                and int(actor) in range(4)
                and int(size) == len(set(legal)) == len(legal) == int(groups)
                and int(act) in legal
                and int(cost) >= 0
                and rng == ("-" if len(legal) == 1 else str(int(stream) + t))
                and int(draws) == (0 if exchange or len(legal) == 1 else 192),
                "Teacher sequence, work or stream mismatch",
            )
            if not prefix:
                check(phase == "Auction", "Missing opener")
                asks += int(act == "53")
            if (
                prefix
                and prefix[0] == 53
                and asks <= 64
                and phase == "Auction"
                and 54 in legal
                and len(legal) > 1
            ):
                offers.append(
                    dict(
                        cluster=i,
                        turn=t,
                        seed=int(deal),
                        prefix=prefix.copy(),
                        phase="bid",
                        observation=obs,
                        actor=int(actor),
                        legal=legal,
                        choice=int(act),
                        draws=int(draws),
                        visits=int(cost),
                    )
                )
            prefix.append(int(act))
            visits += int(cost)
            exchanges += int(exchange)
        games.append(
            dict(
                cluster=i,
                actions=prefix,
                end=row[2],
                visits=visits,
                exchanges=exchanges,
                retained=prefix[0] == 53 and asks <= 64,
            )
        )
    check(next(source, None) is None, "Trailing teacher rows")
    return games, offers


def selection(c, domain):
    s = key(domain, c["cluster"], c["turn"])
    return f"{position(c)} paired 192 {s} {s ^ 0x2FEE8749D38D86B4} 4 2 2 0.05 0.5 A select 4 0 0"


def proxy(c, k, n, scale=2, start=0xDC90, *, kind="actor"):
    i, t = c["cluster"], c["turn"]
    return f"{position(c)} {kind} 1 {key(start + 5 + k, i, t)} {key(start + 8 + k, i, t)} {n} 2 {scale} 0.05 0.5"


def validate(offers, output, parity):
    result = []
    for c, block in zip(offers, blocks(output), strict=True):
        r = decision(c, block, "A", "select", 192)
        if parity:
            check(
                all(r[field] == c[field] for field in ("choice", "draws", "visits")),
                "Teacher parity failed",
            )
        result.append(dict(choice=r["choice"], visits=r["visits"]))
    return result


def launch(probe, root, study):
    from wiezen_core import _wiezen_core as native

    check(digest(probe) == SHA, "Wrong probe")
    init(root, probe, SOURCE, native)

    start, arms = STUDIES[study]

    def pricing(stage, offers, k):
        for n, scale in arms.values():
            label = n if study == "depth" else scale
            stage(
                f"prices-{label}-{k}",
                [proxy(c, k, n, scale, start) for c in offers],
                meter=0,
            )

    collect(root, start, pricing)


def collect(root, start, pricing):
    """Use the same full teacher, exact replay and repeat streams for each panel."""

    def stage(name, commands, kind="bank", meter=None):
        folder = root / name
        folder.mkdir()
        print(stamp(), name, len(commands), flush=True)
        return run(root, folder, kind, commands, meter=meter)

    jobs = teachers(start)
    games, offers = panel(
        stage("auctions", jobs, "teacher").read_text().splitlines(), jobs
    )
    lines(root / "games.jsonl", games)
    lines(root / "offers.jsonl", offers)
    if offers:
        path = stage("parity", [selection(c, start + 1) for c in offers])
        with path.open() as f:
            validate(offers, f, True)
        for k in range(3):
            pricing(stage, offers, k)
            path = stage(f"repeat-{k}", [selection(c, start + 2 + k) for c in offers])
            with path.open() as f:
                validate(offers, f, False)
    put(
        root / "sealed.json",
        {p.name: digest(p) for p in (root / "games.jsonl", root / "offers.jsonl")},
    )
    print(stamp(), "sealed", len(offers), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("probe", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("--study", choices=STUDIES, default="depth")
    args = p.parse_args()
    launch(args.probe.resolve(), args.root.resolve(), args.study)
