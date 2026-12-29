"""Matched auction evidence assessment. No truth, scoring or decision queries."""

from collections import Counter
from typing import NamedTuple

from experiments.ordered_measure import check

from . import panel


class Design(NamedTuple):
    base: int
    hands: int
    redraws: int


PILOT = Design(0xDD40, 16, 1)
STUDY = Design(0xDD50, 96, 2)
BASE, HANDS, REDRAWS = STUDY
SEATS = (5, 6, 4, 7)
STAGES = ("later", "alone", "first", "void")
LIMIT = 36_000_000_000
N = 128
MASK = (1 << 64) - 1
GOLDEN = 0x9E3779B97F4A7C15
EVENT = 0xC65348EF01259B71
ALIAS = 0x72616E6B706C6179


def key(word, i, base=BASE):
    check(0 <= word < 16 and 0 <= i < 1 << 48, "Study stream overflow")
    return ((base + word) << 48) + i


def designs(plan=STUDY):
    for frame in range(plan.hands * plan.redraws):
        i, world = divmod(frame, plan.redraws)
        token = f"{key(0, i, plan.base)}@{SEATS[i % 4]}@{key(1, frame, plan.base)}"
        bid, play = key(2, 256 * frame, plan.base), key(3, 256 * frame, plan.base)
        for name, (n, policy) in panel.GENERATORS.items():
            yield dict(
                cluster=i,
                world=world,
                token=token,
                generator=name,
                bid=bid,
                play=play,
                text=f"{token} {bid} {n} 4 {policy} 12 256 {play}",
            )


def check_frames(games):
    """Rust Fixture::start checks hand equality before returning any step."""
    states = {}
    for g in games:
        # A frame is one observer and one hidden redraw. In that frame every
        # shared prefix has the same acting player, observation and menu.
        prefix = ()
        for step in g["steps"]:
            # Before play/exchange an observer at the same prefix also has
            # exactly the same private information across hidden redraws.
            own = step["actor"] == g["observer"] and step["phase"] in ("bid", "alone")
            index = (g["cluster"], g["world"], prefix)
            facts = tuple(
                step[k]
                for k in (
                    "actor",
                    "phase",
                    "observation",
                    "legal",
                    "groups",
                    "voids",
                    "contract",
                    "played",
                )
            )
            check(states.setdefault(index, facts) == facts, "Changed shared prefix")
            if own:
                shared = (g["cluster"], None, prefix)
                check(
                    states.setdefault(shared, facts) == facts,
                    "Changed observer at shared prefix",
                )
            prefix += (step["choice"],)


def support(games):
    """Counts of hands qualifying on zero, one or both redraws, including intersections."""
    eligible = {
        (g["cluster"], g["world"], g["generator"]): set(g["stages"]) for g in games
    }
    groups = {name: (name,) for name in panel.GENERATORS}
    groups["common"] = tuple(panel.GENERATORS)
    strata = {}
    for group, names in groups.items():
        for pos in range(4):
            rows = {s: [0] * (REDRAWS + 1) for s in STAGES}
            for i in range(pos, HANDS, 4):
                counts = Counter()
                for w in range(REDRAWS):
                    counts.update(set.intersection(*(eligible[i, w, n] for n in names)))
                for s in STAGES:
                    rows[s][counts[s]] += 1
            strata[f"{group}-{pos + 1}"] = rows
    return strata


def trajectories(text):
    games, views = panel.parse(text, list(designs()))
    check_frames(games)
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
        steps_by_game[g["cluster"], g["world"], g["generator"]] = steps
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
        len(games) == 3 * HANDS * REDRAWS
        and len(coverage) == 12
        and all(r["assigned"] == HANDS * REDRAWS // 4 for r in coverage.values())
        and len({slot(c) for c in views}) == len(views),
        "Duplicate observation or missing game",
    )
    for c in views:
        if c["stages"] == ["first", "void"]:
            coverage[f"{c['generator']}-{c['cluster'] % 4 + 1}"]["overlap"] += 1
        preceding = steps_by_game[c["cluster"], c["world"], c["generator"]][: c["turn"]]
        auction = [s for s in preceding if s["phase"] in ("bid", "alone")]
        c["events"] = [(s["actor"], s["choice"]) for s in auction]
        c["menus"] = [s["legal"] for s in auction]
    return games, views, dict(trajectories=coverage, hands=support(games))


def slot(c):
    # If the first voluntary play already follows a void, bill one bank pair.
    return (
        3 * (c["cluster"] * REDRAWS + c["world"])
        + list(panel.GENERATORS).index(c["generator"])
    ) * 4 + STAGES.index(c["stages"][0])


def repetitions(i):
    # Three extra pricing seeds on bank zero for every fourth hand in seat.
    return range(5 if i // 4 % 4 == 0 else 2)


def seeds(index, rep, base=BASE):
    return key(4 + int(rep == 1), index, base), key(6 + rep, index, base)


def event_key(price, j):
    return price ^ EVENT ^ (j * GOLDEN & MASK)


def requests(views, rep):
    for c in views:
        if rep in repetitions(c["cluster"]):
            bank, price = seeds(slot(c), rep)
            for power in ("0.5", "1"):
                yield f"{panel.position(c)} outer {N} {bank} {price} 4 2 2 0.05 {power}"


def reservation(plan=STUDY):
    """Enumerate each deliberate pairing only once, including skipped slots."""
    for i in range(plan.hands * plan.redraws):
        hand, world = divmod(i, plan.redraws)
        if world == 0:
            yield key(0, hand, plan.base)
        yield key(1, i, plan.base)
        for j in range(256):
            yield key(2, 256 * i + j, plan.base)
        for j in range(53):
            seed = key(3, 256 * i + j, plan.base)
            yield seed
            if j < 52:
                yield seed ^ ALIAS
        for index in range(12 * i, 12 * (i + 1)):
            for rep in repetitions(hand):
                bank, price = seeds(index, rep, plan.base)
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
