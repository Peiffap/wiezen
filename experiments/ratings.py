"""Four-clock paired ratings and forecast summaries from native match logs."""

import csv
import json
import math
import random
from collections import Counter, defaultdict
from statistics import fmean

from experiments.position_report import action_name
from rl.measurement import valid_scores
from rl.rotations import rotations


def elo(totals):
    """Bradley–Terry fit to all six pairwise comparisons per independent board.

    Each pair has one extra draw for finite estimates even in a sweep.
    The mean rating is fixed to 1500. Batch fitting avoids ordering effects.
    """
    games = len(totals) + 1
    observed = [
        1.5
        + sum(
            (x[i] > x[j]) + 0.5 * (x[i] == x[j])
            for x in totals
            for j in range(4)
            if j != i
        )
        for i in range(4)
    ]
    rating = [0.0] * 4
    for _ in range(500):
        predicted = [
            sum(1 / (1 + math.exp(rating[j] - rating[i])) for j in range(4) if j != i)
            for i in range(4)
        ]
        residual = [observed[i] / games - predicted[i] for i in range(4)]
        if max(map(abs, residual)) < 1e-9:
            break
        rating = [a + b for a, b in zip(rating, residual, strict=True)]
    return [1500 + r * 400 / math.log(10) for r in rating]


def interval(values, samples=4000):
    """Percentile interval resampling whole paired boards, never single tricks."""
    rng = random.Random(20261227)
    means = sorted(fmean(rng.choices(values, k=len(values))) for _ in range(samples))
    return fmean(values), means[int(samples * 0.025)], means[int(samples * 0.975)]


def points_interval(values):
    mean, low, high = interval(values)
    bounds = f"{low:+.2f}, {high:+.2f}" if low != high else "unavailable"
    return f"{mean:+.2f} [{bounds}]"


def summarize(path):
    """Check all four seats per board before publishing ratings."""
    with path.open() as stream:
        meta = json.loads(next(stream))
        games = sorted(map(json.loads, stream), key=lambda g: g["game"])
    if meta["schema_version"] != 8 or len(games) != 4 * meta["boards"]:
        raise ValueError("Expected a complete native four-clock log")
    boards = []
    steps = []
    metrics = defaultdict(list)
    bids = defaultdict(Counter)
    changes = defaultdict(Counter)
    for i in range(meta["boards"]):
        totals = [0] * 4
        seen = defaultdict(dict)
        for j, seats in enumerate(rotations(i)):
            index = i * 4 + j
            g = games[index]
            if (
                g["game"] != index + 1
                or g["seed"] != meta["seed"] + i
                or g["agent_by_seat"] != [seats.index(s) for s in range(4)]
                or not valid_scores(g["contract"], g["scores"])
            ):
                raise ValueError(f"Invalid rotation or settlement at game {index + 1}")
            for agent, seat in enumerate(seats):
                totals[agent] += g["scores"][seat]
            prefix = []
            n = 0
            counts = [0] * 4
            for seat, action, legal, micros, visits, ev, phase, positive in g["trace"]:
                agent = g["agent_by_seat"][seat]
                result = g["scores"][seat]
                counts[seat] += visits
                name = action_name(action, phase.title())
                trick = n // 4 + 1 if phase == "play" else ""
                steps.append(
                    [
                        index + 1,
                        g["seed"],
                        seat,
                        agent + 1,
                        phase,
                        trick,
                        name,
                        legal,
                        micros,
                        visits,
                        ev,
                        positive,
                        result,
                    ]
                )
                if legal > 1 and phase != "exchange":
                    group = "Play" if phase == "play" else "Bid"
                    metrics[agent, group].append((visits, micros, ev, positive, result))
                    seen[group, tuple(prefix)][agent] = action
                    if group == "Bid":
                        bids[agent][name] += 1
                prefix.append(action)
                n += phase == "play"
            if (
                counts != g["visits"]
                or n % 4
                or (g["contract"] == "Redeal" and (n or any(g["scores"])))
            ):
                raise ValueError(f"Inconsistent trace at game {index + 1}")
        for (group, _), choices in seen.items():
            for a, x in choices.items():
                for b, y in choices.items():
                    if b > a:
                        changes[a, b, group][x != y] += 1
        boards.append(totals)
    with path.with_suffix(".steps.csv").open("x", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(
            "game seed seat player phase trick action legal micros visits EV p_gain points".split()
        )
        writer.writerows(steps)
    lines = [
        "# Four clocks · Rust full rollouts",
        "",
        f"{len(boards)} boards · {len(games)} games. One redeal counts as a zero. Ratings are relative to this field only. Intervals resample whole boards. Small runs are diagnostic.",
        "",
        " | ".join(
            f"{k} × {v}" for k, v in Counter(g["contract"] for g in games).most_common()
        ),
        "",
    ]
    for agent, ((card, bid), rating) in enumerate(
        zip(meta["clocks"], elo(boards), strict=True)
    ):
        pts = points_interval([row[agent] / 4 for row in boards])
        lines.extend(
            [
                f"## P{agent + 1} · {card} ms/card · {bid} ms/bid",
                "",
                f"Points per game {pts} · relative Elo {rating:.0f}",
                "",
                "Phase | Choices | Visits | Visits/s | EV | Points | P(gain) | Gained",
                "---|---:|---:|---:|---:|---:|---:|---:",
            ]
        )
        for group in ("Bid", "Play"):
            if rows := metrics[agent, group]:
                visits, micros, ev, win, points = zip(*rows, strict=True)
                rate = sum(visits) * 1e6 / max(sum(micros), 1)
                lines.append(
                    f"{group} | {len(rows)} | {sum(visits):,} | {rate:,.0f} | {fmean(ev):+.2f} | {fmean(points):+.2f} | {fmean(win):.1%} | {fmean(x > 0 for x in points):.1%}"
                )
        lines.extend(
            ["", " · ".join(f"{k} × {v}" for k, v in bids[agent].most_common()), ""]
        )
    lines.extend(
        [
            "Forecasts count each searched decision, so one payout can appear multiple times. Only board totals determine ratings.",
            "",
            "## Different actions on identical histories",
            "",
        ]
    )
    for (a, b, group), values in sorted(changes.items()):
        lines.append(
            f"- P{a + 1} vs P{b + 1} · {group} · {values[True]}/{values.total()}"
        )
    lines.extend(
        [
            "",
            "## Points per game, paired by board",
            "",
            "Exploratory 95% intervals across six comparisons. A constant sample has no interval.",
            "",
        ]
    )
    for a in range(4):
        for b in range(a):
            gaps = [(row[a] - row[b]) / 4 for row in boards]
            lines.append(f"- P{a + 1} minus P{b + 1} · {points_interval(gaps)}")
    with path.with_suffix(".report.md").open("x") as out:
        print("\n".join(lines), file=out)
