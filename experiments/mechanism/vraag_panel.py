"""Public teacher prefixes and provisional streams for the Vraag assessment."""

from collections import Counter
from typing import NamedTuple

from experiments.ordered_measure import check

from . import panel

LIMIT = 36_000_000_000
REDRAWS, REPEATS, PROPOSALS = 2, 4, 128
POSITIONS = (5, 6, 4, 7)
MASK = (1 << 64) - 1
GOLDEN = 0x9E3779B97F4A7C15
ALIAS = 0x72616E6B706C6179


class Design(NamedTuple):
    base: int
    hands: int

    def key(self, word, offset):
        check(0 <= word <= 10 and 0 <= offset < 1 << 48, "Vraag stream overflow")
        return ((self.base + word) << 48) + offset

    def seeds(self, v, r):
        check(
            0 <= v < 3 * self.hands * REDRAWS and 0 <= r < REPEATS, "Invalid bank index"
        )
        first = 8 * (REPEATS * v + r)
        return (
            self.key(4, v),
            self.key(5 + r, v),
            self.key(9, first),
            self.key(10, first),
        )

    def reservation(self):
        """Include every skipped slot. The zero offsets already contain the roots."""
        for frame in range(self.hands * REDRAWS):
            i, redraw = divmod(frame, REDRAWS)
            if redraw == 0:
                yield self.key(0, i)
            yield self.key(1, frame)
            for j in range(256):
                yield self.key(2, 256 * frame + j)
            for j in range(53):
                card = self.key(3, 256 * frame + j)
                yield card
                if j < 52:
                    yield card ^ ALIAS
            for v in range(3 * frame, 3 * frame + 3):
                for r in range(REPEATS):
                    bank, price, perm, iid = self.seeds(v, r)
                    for q in range(PROPOSALS):
                        if r == 0:
                            yield (bank + q * GOLDEN) & MASK
                        root = price ^ (q * GOLDEN & MASK)
                        yield root
                        yield root ^ 0x3F122B82
                    for j in range(256):
                        yield event_key(price, j)
                    for b in range(8):
                        yield perm + b
                        yield iid + b


PILOT = Design(0xDD60, 16)
STUDY = Design(0xDD70, 96)


def designs():
    key = STUDY.key
    for frame in range(STUDY.hands * REDRAWS):
        i, redraw = divmod(frame, REDRAWS)
        token = f"{key(0, i)}@{POSITIONS[i % 4]}@{key(1, frame)}"
        bid, play = key(2, 256 * frame), key(3, 256 * frame)
        for name, (n, policy) in panel.GENERATORS.items():
            yield dict(
                cluster=i,
                world=redraw,
                token=token,
                generator=name,
                bid=bid,
                play=play,
                text=f"{token} {bid} {n} 4 {policy} 12 256 {play}",
            )


def slot(view):
    frame = REDRAWS * view["cluster"] + view["world"]
    return 3 * frame + list(panel.GENERATORS).index(view["generator"])


def event_key(price, j):
    return price ^ 0xC65348EF01259B71 ^ (j * GOLDEN & MASK)


def requests(views):
    for c in views:
        for r in range(REPEATS):
            yield f"{panel.position(c)} {PROPOSALS} " + " ".join(
                map(str, STUDY.seeds(slot(c), r))
            )


def trajectories(text):
    games, selected = panel.parse(text, list(designs()))
    frames = {}
    support = Counter()
    for g in games:
        i = g["cluster"]
        check(
            g["declaration"] in ("-", "Troel", "Troela")
            and g["dealer"] in range(4)
            and g["observer"] == (g["dealer"] + 1 + i % 4) % 4
            and g["steps"][0]["actor"] == (g["dealer"] + 1) % 4,
            "Changed observer assignment",
        )
        support[g["generator"], i % 4] += 1
        prefix = ()
        for step in g["steps"]:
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
            idx = (i, g["world"], prefix)
            check(frames.setdefault(idx, facts) == facts, "Changed shared frame")
            if step["actor"] == g["observer"] and step["phase"] in ("bid", "alone"):
                check(
                    frames.setdefault((i, None, prefix), facts) == facts,
                    "Changed observer on redraw",
                )
            if len(step["legal"]) == 1 or (
                g["generator"] == "public" and step["phase"] in ("bid", "alone")
            ):
                check(step["visits"] == 0, "Charged skipped teacher")
            prefix += (step["choice"],)
    check(
        len(games) == STUDY.hands * REDRAWS * 3
        and len(support) == 12
        and set(support.values()) == {STUDY.hands * REDRAWS // 4},
        "Missing teacher",
    )
    views = [v for v in selected if "later" in v["stages"]]
    check(
        [slot(v) for v in views] == sorted(set(map(slot, views))),
        "Duplicate or reordered later bid",
    )
    for v in views:
        v["declared"] = games[slot(v)]["declaration"] != "-"
        before = games[slot(v)]["steps"][: v["turn"]]
        check(
            all(s["phase"] == "bid" for s in before) and 0 < len(before) < 256,
            "Invalid later bid history",
        )
        v["events"] = [(s["actor"], s["choice"], s["legal"]) for s in before]
    return (
        games,
        views,
        dict(
            steps=sum(len(g["steps"]) for g in games),
            redeals=sum(g["contract"] == "Redeal" for g in games),
            exchanges=sum(s["phase"] == "exchange" for g in games for s in g["steps"]),
            later=len(views),
        ),
    )
