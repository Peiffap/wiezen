"""Fixed-cost auction evidence pilot. No truth, scoring or decision queries."""

from collections import Counter

from experiments.ordered_measure import check

from . import panel

BASE = 0xDD40
HANDS = 16
SEATS = (5, 6, 4, 7)
STAGES = ("later", "alone", "first", "void")
LIMIT = 4_000_000_000
N = 128
MASK = (1 << 64) - 1
GOLDEN = 0x9E3779B97F4A7C15
EVENT = 0xC65348EF01259B71
ALIAS = 0x72616E6B706C6179


def key(word, i):
    check(0 <= word < 16 and 0 <= i < 1 << 48, "Pilot stream overflow")
    return ((BASE + word) << 48) + i


def designs():
    for i in range(HANDS):
        token = f"{key(0, i)}@{SEATS[i % 4]}@{key(1, i)}"
        bid, play = key(2, i * 256), key(3, i * 256)
        for name, (n, policy) in panel.GENERATORS.items():
            yield dict(
                cluster=i,
                world=0,
                token=token,
                generator=name,
                bid=bid,
                play=play,
                text=f"{token} {bid} {n} 4 {policy} 12 256 {play}",
            )


def trajectories(text):
    games, views = panel.parse(text, list(designs()))
    coverage = {}
    steps_by_game = {}
    for g in games:
        pos = g["cluster"] % 4
        check(
            g["dealer"] in range(4)
            and g["observer"] == (g["dealer"] + pos + 1) % 4
            and g["steps"][0]["actor"] == (g["dealer"] + 1) % 4,
            "Observer or opening position mismatch",
        )
        steps = g["steps"]
        steps_by_game[g["cluster"], g["generator"]] = steps
        check(
            all(
                s["visits"] == 0
                for s in steps
                if len(s["legal"]) == 1
                or (g["generator"] == "public" and s["phase"] in ("bid", "alone"))
            ),
            "Charged skipped teacher",
        )
        r = coverage.setdefault(
            f"{g['generator']}-{pos + 1}", Counter({k: 0 for k in (*STAGES, "overlap")})
        )
        r.update(g["stages"])
        r.update(
            assigned=1,
            redeals=int(g["contract"] == "Redeal"),
            exchanges=sum(x["phase"] == "exchange" for x in steps),
            forced=sum(x["groups"] == 1 for x in steps),
            visits=g["visits"],
            draws=sum(s["draws"] for s in steps),
        )
    check(
        len(games) == 3 * HANDS
        and len(coverage) == 12
        and all(r["assigned"] == HANDS // 4 for r in coverage.values())
        and len({slot(c) for c in views}) == len(views),
        "Duplicate observation or missing game",
    )
    for c in views:
        if c["stages"] == ["first", "void"]:
            coverage[f"{c['generator']}-{c['cluster'] % 4 + 1}"]["overlap"] += 1
        preceding = steps_by_game[c["cluster"], c["generator"]][: c["turn"]]
        auction = [s for s in preceding if s["phase"] in ("bid", "alone")]
        c["events"] = [(s["actor"], s["choice"]) for s in auction]
        c["menus"] = [s["legal"] for s in auction]
    return games, views, coverage


def slot(c):
    # If the first voluntary play already follows a void, bill one bank pair.
    return (
        3 * c["cluster"] + list(panel.GENERATORS).index(c["generator"])
    ) * 4 + STAGES.index(c["stages"][0])


def repetitions(i):
    # Three extra pricing seeds on bank zero for every fourth hand in seat.
    return range(5 if i // 4 % 4 == 0 else 2)


def seeds(index, rep):
    return key(4 + int(rep == 1), index), key(6 + rep, index)


def event_key(price, j):
    return price ^ EVENT ^ (j * GOLDEN & MASK)


def requests(views, rep):
    for c in views:
        if rep in repetitions(c["cluster"]):
            bank, price = seeds(slot(c), rep)
            for power in ("0.5", "1"):
                yield f"{panel.position(c)} outer {N} {bank} {price} 4 2 2 0.05 {power}"


def reservation():
    """Enumerate each deliberate pairing only once, including skipped slots."""
    for i in range(HANDS):
        yield key(0, i)
        yield key(1, i)
        for j in range(256):
            yield key(2, 256 * i + j)
        for j in range(53):
            seed = key(3, 256 * i + j)
            yield seed
            if j < 52:
                yield seed ^ ALIAS
        for index in range(12 * i, 12 * (i + 1)):
            for rep in repetitions(i):
                bank, price = seeds(index, rep)
                if rep < 2:
                    for j in range(N):
                        yield (bank + j * GOLDEN) & MASK
                # Proposal zero already includes the input price seed.
                for j in range(N):
                    seed = price ^ (j * GOLDEN & MASK)
                    yield seed
                    yield seed ^ 0x3F122B82
                for j in range(256):
                    yield event_key(price, j)
