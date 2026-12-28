"""Measure seat-and-trick reply streams on fixed ordinary Rust A searches."""

from collections import defaultdict
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

from experiments import allocation_audit
from experiments.rust_probe import collect, estimate

REVISION = "0164d88245c5ca235daaa67e0286eb723e581f0196db98d465d3669eb202304a"


def instrument(src):
    allocation_audit.instrument(src)
    with (src / "table/positions/allocation.rs").open("a") as out:
        out.write(Path(__file__).with_name("seat_probe.rs").read_text())
    for name, before, after in [
        (
            "auction",
            "let play_seed = streams.random();",
            "let play_seed = streams.random(); audit::sweep(play_seed,true);",
        ),
        (
            "decision",
            "let mut rows = Vec::with_capacity(candidates.len());",
            "audit::sweep(stream,false); let mut rows = Vec::with_capacity(candidates.len());",
        ),
        (
            "search",
            "let mut stream = StdRng::seed_from_u64(rng.random());",
            "let mut stream = StdRng::seed_from_u64(audit::reply_seed(rng,pos.left,pos.next,pos.legal(*hand).len()>1));",
        ),
        (
            "search",
            "&mut StdRng::seed_from_u64(rng.random()),",
            "&mut StdRng::seed_from_u64(audit::exchange_seed(rng.random())),",
        ),
        (
            "table/baseline",
            "let points = best.stats.mean();",
            "audit::prices(results.iter().filter_map(|r|r.initial.map(|x|(game::bid_id(r.bid),x)))); let points = best.stats.mean();",
        ),
        (
            "table/baseline",
            'let best = rows.first().ok_or("missing card")?;',
            'audit::prices(rows.iter().map(|r|(r.card.index() as usize,r.points))); let best = rows.first().ok_or("missing card")?;',
        ),
    ]:
        path = src / f"{name}.rs"
        code = path.read_text()
        if code.count(before) != 1:
            raise ValueError(f"Unexpected {name} at {before}")
        path.write_text(
            code.replace(before, after.replace("audit::", "crate::table::allocation::"))
        )


class Trial(NamedTuple):
    action: int
    visits: int
    private: int
    full: int
    matches: int
    repeats: int
    exchanges: int
    margin: float
    first: float
    second: float


def parse(output, counts=(32, 48)):
    games = defaultdict(dict)
    for line in output.splitlines():
        if "seatrow " not in line:
            continue
        phase, n, seed, kind, i, mode, *row = line.split("seatrow ")[1].split()
        g = games[phase, int(n), int(seed), kind]
        key = int(mode), int(i)
        if key in g:
            raise ValueError("Duplicate search")
        g[key] = Trial(*map(int, row[:7]), *map(float, row[7:]))
    expected = {
        (phase, n)
        for phase, count in zip(("bid", "play"), counts, strict=True)
        for n in range(count)
    }
    if (
        {(k[0], k[1]) for k in games} != expected
        or len({k[2] for k in games}) != len(games)
        or len(games) != len(expected)
    ):
        raise ValueError("Missing or repeated position")
    for g in games.values():
        if (
            set(g) != {(0, 0), (0, 1), (1, 0), (1, 1)}
            or len({t.full for t in g.values()}) != 1
        ):
            raise ValueError("Incomplete paired search")
        reviews = {}
        for (mode, _), t in g.items():
            if mode and t.matches != t.repeats:
                raise ValueError("Misaligned private replies")
            if reviews.setdefault(t.action, (t.first, t.second)) != (t.first, t.second):
                raise ValueError("Inconsistent review points")
    return games


def metrics(a, b):
    # With two independent search streams, half the squared difference
    # estimates variance of the fixed review pair's estimated point gap.
    return (
        int(a.action != b.action),
        abs(a.margin - b.margin),
        (a.margin - b.margin) ** 2 / 2,
        (a.first + b.first) / 2,
        (a.second + b.second) / 2,
        (a.first + b.first + a.second + b.second) / 4,
    )


def report(games):
    print(len(games), "deals. Seat minus order")
    for mode in (0, 1):
        rows = [t for g in games.values() for (m, _), t in g.items() if m == mode]
        print(
            ("Order", "Seat")[mode],
            "matched",
            sum(t.matches for t in rows),
            "of",
            sum(t.repeats for t in rows),
            "exchanges",
            sum(t.exchanges for t in rows),
        )
        print(
            "Mean visits, private draws, root evaluations",
            fmean(t.visits for t in rows),
            fmean(t.private for t in rows),
            fmean(t.full for t in rows),
        )
    print(
        "Changed choices",
        sum(g[0, i].action != g[1, i].action for g in games.values() for i in (0, 1)),
        "of",
        2 * len(games),
    )
    tables = [
        list(zip(*(metrics(g[m, 0], g[m, 1]) for g in games.values()))) for m in (0, 1)
    ]
    for name, x, y in zip(
        (
            "disagreement",
            "absolute margin change",
            "margin variance",
            "review 1",
            "review 2",
            "points",
        ),
        *tables,
        strict=True,
    ):
        diffs = [b - a for a, b in zip(x, y)]
        idx = max(range(len(diffs)), key=lambda i: abs(diffs[i]))
        print(
            name,
            round(fmean(x), 4),
            round(fmean(y), 4),
            estimate(diffs),
            "omit",
            list(games)[idx],
            round(diffs[idx], 4),
            estimate(diffs[:idx] + diffs[idx + 1 :]),
        )


def main():
    games = collect(
        __doc__, REVISION, "allocation", "seat_streams", instrument, parse, "seatrow"
    )
    for phase in ("bid", "play"):
        print(phase)
        report({k: g for k, g in games.items() if k[0] == phase})


if __name__ == "__main__":
    main()
