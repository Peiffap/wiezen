"""Render audited synthetic decisions without exposing any hidden holdings."""

import json
from pathlib import Path

from experiments.ordered_measure import bids, check
from experiments.position_report import action_name

from .panel import designs


def check_exposure(games):
    """Match the entire ordinary sample before aggregating any effects."""
    expected = list(designs(256, 16, 8))
    check(
        len(games) == len(expected)
        and all(
            all(g[k] == v for k, v in request.items())
            for g, request in zip(games, expected, strict=True)
        ),
        "Expected all four ordinary assessment batches in order",
    )


def compact(row):
    """Include public histories and continuation prices, omitting raw truth and RNGs."""
    phase = row["phase"]
    scores = row["scores"]
    return dict(
        id=row["id"],
        generator=row["generator"],
        seat=row["actor"] + 1,
        stages=row["stages"],
        contract=row["contract"],
        role=scores.get("observer"),
        played=row["played"],
        groups=row["groups"],
        prefix=row["prefix"],
        history=[action_name(a, "bid") for a in bids(row)],
        alternatives=[
            dict(
                id=a,
                name=action_name(a, phase),
                reviews=[r[str(a)] for r in row["values"]],
            )
            for a in row["legal"]
        ],
        choices=[
            dict(**c, name=action_name(c["choice"], phase)) for c in row["choices"]
        ],
        scores={arm: scores[arm] for arm in "ABU"},
        outcome=row["outcome"],
        sensitivity=row["sensitivity"],
    )


def render(summary, rows):
    content = dict(summary=summary, rows=[compact(r) for r in rows])
    safe = json.dumps(content, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    return (
        Path(__file__).with_name("dashboard.html").read_text().replace("__DATA__", safe)
    )
