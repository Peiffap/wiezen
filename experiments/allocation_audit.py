"""Measure choice instability under repeated deals and repeated private replies."""

from collections import Counter, defaultdict
from itertools import product
from statistics import fmean
from typing import NamedTuple

from experiments.rust_probe import collect, estimate

REVISION = "598286824f64aee69e3bac1de8e368af94b50805d727b573f9362f19afb332b0"


def instrument(src):
    """Select private work and change the continuation stream after bid pricing."""
    for name, before, after in [
        (
            "budget",
            "clock.remaining = Some(self.fixed);",
            "clock.remaining = Some(self.fixed); clock.effort = crate::table::allocation::EFFORT.get();",
        ),
        (
            "auction",
            "let mut streams = StdRng::seed_from_u64(sweep_seed);",
            """crate::table::allocation::record(deal, weight);
           let mut streams = StdRng::seed_from_u64(sweep_seed ^ crate::table::allocation::SALT.get());""",
        ),
        (
            "decision",
            "let mut rows = Vec::with_capacity(candidates.len());",
            """crate::table::allocation::record(deal, 1.);
           let stream = stream ^ crate::table::allocation::SALT.get();
           let mut rows = Vec::with_capacity(candidates.len());""",
        ),
        (
            "sampling",
            "let known = (0..4)",
            """crate::table::allocation::PRIVATE.set(crate::table::allocation::PRIVATE.get()+1);
           let known = (0..4)""",
        ),
        (
            "table/baseline",
            'let best = results.first().ok_or("missing bid")?;',
            """let best = results.first().ok_or("missing bid")?;
           let kept = results.iter().filter(|r| r.finalist == Some(true));
           crate::table::allocation::FINALISTS.set(kept.fold(0u128, |mask,r| mask | (1u128<<game::bid_id(r.bid))));""",
        ),
    ]:
        path = src / f"{name}.rs"
        code = path.read_text()
        if code.count(before) != 1:
            raise ValueError(f"Unexpected {name} kernel at {before}")
        path.write_text(code.replace(before, after))


class Trial(NamedTuple):
    action: int
    visits: int
    private: int
    full: int
    distinct: int
    screen: float
    final: float
    keep: float
    first: float
    second: float


class Case(NamedTuple):
    phase: str
    index: int
    seed: int
    label: str
    width: int
    best1: int
    best2: int


STREAMS = tuple(product(range(2), repeat=2))


def parse(output, counts=(32, 48)):
    """Keep the repeated continuations, search schedules and reviewers together."""
    games = defaultdict(dict)
    for line in output.splitlines():
        if "allocation " not in line:
            continue
        fields = line.split("allocation ")[1].split()
        phase, index, seed, label, width = fields[:5]
        outer, inner, draws, action, visits, private, full, distinct = map(
            int, fields[5:13]
        )
        screen, final = map(float, fields[13:15])
        b1, b2, keep1, keep2 = map(int, fields[15:19])
        x, y = map(float, fields[19:])
        case = Case(phase, int(index), int(seed), label, int(width), b1, b2)
        key = (draws, outer, inner)
        if key in games[case]:
            raise ValueError("Duplicate search")
        games[case][key] = Trial(
            action,
            visits,
            private,
            full,
            distinct,
            screen,
            final,
            (keep1 + keep2) / 2,
            x,
            y,
        )
    expected = {
        (phase, n)
        for phase, count in zip(("bid", "play"), counts, strict=True)
        for n in range(count)
    }
    if (
        {(k.phase, k.index) for k in games} != expected
        or len({k.seed for k in games}) != len(games)
        or len(games) != len(expected)
    ):
        raise ValueError("Missing or repeated deal, observation or review")
    for game in games.values():
        if set(game) != set(product((32, 16), range(2), range(2))):
            raise ValueError("Incomplete paired streams")
        values = {}
        for t in game.values():
            if values.setdefault(t.action, (t.first, t.second)) != (t.first, t.second):
                raise ValueError("Inconsistent action values")
    return games


def disagreement(game, draws):
    """Same outer worlds with new continuations, then independent outer sets."""
    a, b, c, d = (game[draws, o, i].action for o, i in STREAMS)
    fixed = ((a != b) + (c != d)) / 2
    fresh = fmean(x != y for x, y in product((a, b), (c, d)))
    return fixed, fresh


def gap(game, field, streams=STREAMS):
    """Positive favours more outer deals. Use common streams and action prices."""
    return fmean(
        getattr(game[32, o, i], field) - getattr(game[16, o, i], field)
        for o, i in streams
    )


def preferences(game):
    """Compare only changed actions, with both reviewers pricing each pair."""
    for o, i in STREAMS:
        wide, deep = game[32, o, i], game[16, o, i]
        if wide.action == deep.action:
            continue
        x, y = wide.first - deep.first, wide.second - deep.second
        if x == 0 or y == 0:
            yield "tie on at least one review"
        elif x * y < 0:
            yield "opposite"
        else:
            yield "wide" if x > 0 else "deep"


def report(games):
    print(
        "Deals",
        len(games),
        "reviewers disagree",
        sum(k.best1 != k.best2 for k in games),
    )
    rates = {}
    for draws in (32, 16):
        rows = [g[draws, o, i] for g in games.values() for o, i in STREAMS]
        print(draws, "draws per decision, mean coverage and work")
        for field in (
            "distinct",
            "screen",
            "final",
            "keep",
            "full",
            "visits",
            "private",
        ):
            print(field, round(fmean(getattr(r, field) for r in rows), 4))
        fixed, fresh = zip(*(disagreement(g, draws) for g in games.values()))
        rates[draws] = fresh
        print("Fixed deals", estimate(fixed), "fresh deals", estimate(fresh))
        print("Outer component", estimate([b - a for a, b in zip(fixed, fresh)]))
        print(
            "Reply minus outer component",
            estimate([2 * a - b for a, b in zip(fixed, fresh)]),
        )
    print(
        "Wide minus deep disagreement",
        estimate([x - y for x, y in zip(rates[32], rates[16])]),
    )
    close = []
    values = {}
    for k, g in games.items():
        wide, deep = (sum(g[n, o, i].visits for o, i in STREAMS) for n in (32, 16))
        v = (gap(g, "first") + gap(g, "second")) / 2
        values[k] = v
        if 0.8 * wide <= deep <= 1.2 * wide:
            close.append(v)
    changes = Counter(p for g in games.values() for p in preferences(g))
    print("Changed choices", changes.total(), "of", 4 * len(games), dict(changes))
    print("Wide minus deep points", estimate(list(values.values())))
    for reviewer in ("first", "second"):
        print(reviewer, estimate([gap(g, reviewer) for g in games.values()]))
    for stream in STREAMS:
        print(
            "Stream",
            stream,
            fmean(
                gap(g, r, [stream]) for g in games.values() for r in ("first", "second")
            ),
        )
    if close:
        print("Visits within 20%", len(close), estimate(close))
    if any(k.phase == "play" for k in games):
        for label in sorted({k.label for k in games}):
            part = [v for k, v in values.items() if k.label == label]
            print(label, len(part), "total", sum(part))
        unique = [
            k
            for k, g in games.items()
            if all(g[32, o, 0].distinct == 32 for o in (0, 1))
        ]
        if unique:
            print(
                "All draws distinct", len(unique), estimate([values[k] for k in unique])
            )
            for draws in (32, 16):
                fixed, fresh = zip(*(disagreement(games[k], draws) for k in unique))
                print(draws, "fixed", fmean(fixed), "fresh", fmean(fresh))
    top = sorted(values.items(), key=lambda p: -abs(p[1]))
    print("Without largest absolute effect", estimate([v for _, v in top[1:]]))
    for case, v in top[:3]:
        g = games[case]
        print(case, v, [(g[32, o, i].action, g[16, o, i].action) for o, i in STREAMS])


def main():
    games = collect(
        __doc__,
        REVISION,
        "allocation",
        "allocation_screen",
        instrument,
        parse,
        "allocation",
    )
    for phase in ("bid", "play"):
        print(phase)
        report({k: g for k, g in games.items() if k.phase == phase})


if __name__ == "__main__":
    main()
