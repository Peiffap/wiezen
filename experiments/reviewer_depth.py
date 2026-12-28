"""Reprice fixed allocation choices under matched all-action reviews."""

from collections import Counter
from itertools import combinations, product
from statistics import fmean
from typing import NamedTuple

from experiments.allocation_audit import REVISION, STREAMS, instrument, parse
from experiments.rust_probe import collect, estimate

DEPTHS = (4, 12, 20)


class Review(NamedTuple):
    visits: int
    private: int
    best: int
    points: dict[int, float]


def read(output, counts=(32, 48)):
    games = parse(output, counts)
    reviews, ranks = {}, {}
    for line in output.splitlines():
        _, _, row = line.rpartition("depth ")
        if row.startswith("review "):
            seed, j, depth, visits, private, best, *prices = row.split()[1:]
            key = int(seed), int(j), int(depth)
            if key in reviews:
                raise ValueError("Duplicate review")
            points = dict(
                zip(map(int, prices[::2]), map(float, prices[1::2]), strict=True)
            )
            reviews[key] = Review(int(visits), int(private), int(best), points)
        elif row.startswith("ranks "):
            seed, mask = map(int, row.split()[1:])
            if seed in ranks:
                raise ValueError("Duplicate rank mask")
            ranks[seed] = mask
    expected = set(product((k.seed for k in games), (3, 4), DEPTHS))
    cards = {k.seed for k in games if k.phase == "play"}
    if set(reviews) != expected or set(ranks) != cards:
        raise ValueError("Incomplete review block")
    for k, g in games.items():
        menu = reviews[k.seed, 3, 12].points.keys()
        for j, depth in product((3, 4), DEPTHS):
            r = reviews[k.seed, j, depth]
            if (
                len(r.points) != k.width
                or r.points.keys() != menu
                or r.points.get(r.best) != max(r.points.values())
            ):
                raise ValueError("Inconsistent review actions")
        for j, best, field in [(3, k.best1, "first"), (4, k.best2, "second")]:
            r = reviews[k.seed, j, 12]
            if best != r.best or any(
                r.points[t.action] != getattr(t, field) for t in g.values()
            ):
                raise ValueError("Mismatched reference review")
    return games, reviews, ranks


def group(mask, action):
    """Count representatives through this card. Mask −1 keeps every bid distinct."""
    return (mask & ((2 << action) - 1)).bit_count()


def disagreement(a, b, mask):
    """Distinguish raw favorites, overlapping best sets and equivalent ranks."""
    if a.best == b.best:
        return "same"
    x, y = ({i for i, v in r.points.items() if v == r.points[r.best]} for r in (a, b))
    if x & y:
        return "tied"

    if {group(mask, i) for i in x} & {group(mask, i) for i in y}:
        return "equivalent"
    return "different"


def work(rows):
    visits = round(fmean(t.visits for t in rows))
    private = round(fmean(t.private for t in rows))
    return f"mean visits {visits} private draws {private}"


def report(games, reviews, ranks):
    def effect(label, values):
        k = max(values, key=lambda k: abs(values[k]))
        print(
            label,
            estimate(list(values.values())),
            "omit",
            k.index,
            k.label,
            round(values[k], 4),
            estimate([v for key, v in values.items() if key != k]),
        )

    print(len(games), "deals. Wide minus Deep points")
    for n in (32, 16):
        searches = [g[n, o, i] for g in games.values() for o, i in STREAMS]
        print(n, "sweeps,", work(searches))
    pairs = {
        k: [(g[32, o, i].action, g[16, o, i].action) for o, i in STREAMS]
        for k, g in games.items()
    }
    changed = [
        (ranks.get(k.seed, -1), w, d)
        for k, actions in pairs.items()
        for w, d in actions
        if w != d
    ]
    print(
        "Candidate changes",
        len(changed),
        "equivalent",
        sum(group(m, w) == group(m, d) for m, w, d in changed),
    )
    gaps = {}
    for depth in DEPTHS:
        reviewers = []
        by_stream = []
        decisions = Counter()
        for k, actions in pairs.items():
            pair = [reviews[k.seed, j, depth] for j in (3, 4)]
            reviewers.extend(pair)
            decisions[disagreement(*pair, ranks.get(k.seed, -1))] += 1
            by_stream.append(
                [fmean(r.points[w] - r.points[d] for w, d in actions) for r in pair]
            )
        gaps[depth] = dict(zip(games, map(fmean, by_stream), strict=True))
        print(depth, "draws,", work(reviewers), dict(decisions))
        effect("Combined", gaps[depth])
        print("Reviewer streams", *(estimate(row) for row in zip(*by_stream)))
    for lo, hi in combinations(DEPTHS, 2):
        effect(
            f"Change from {lo} to {hi}", {k: gaps[hi][k] - gaps[lo][k] for k in games}
        )
    print(
        "Favorites from 4 to 20",
        dict(
            Counter(
                disagreement(
                    reviews[k.seed, j, 4], reviews[k.seed, j, 20], ranks.get(k.seed, -1)
                )
                for k in games
                for j in (3, 4)
            )
        ),
    )


def main():
    games, reviews, ranks = collect(
        __doc__, REVISION, "allocation", "review_depth", instrument, read, "depth"
    )
    for phase in ("bid", "play"):
        print(phase)
        report({k: g for k, g in games.items() if k.phase == phase}, reviews, ranks)


if __name__ == "__main__":
    main()
