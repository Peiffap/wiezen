"""Paired board arithmetic shared by offline audits and live match drivers."""

import math
import random
from statistics import fmean

if __package__:
    from .measurement import valid_scores
    from .player_names import LABELS
    from .rotations import rotations
else:  # standalone scripts under rl/
    from measurement import valid_scores
    from player_names import LABELS
    from rotations import rotations


def elo_delta(points):
    """Score each board once. One additional draw keeps short sweeps finite."""
    wins = sum(d > 0 for d in points)
    half_draws = (points.count(0) + 1) / 2
    losses = sum(d < 0 for d in points)
    return 400 * math.log10((wins + half_draws) / (losses + half_draws))


def interval(values, statistic, samples=2000):
    """Resample complete paired boards. Flag a degenerate interval explicitly."""
    if len(set(values)) < 2:
        return None
    rng = random.Random(20261228)
    estimates = sorted(
        statistic(rng.choices(values, k=len(values))) for _ in range(samples)
    )
    low, high = estimates[int(samples * 0.025)], estimates[int(samples * 0.975)]
    return (low, high) if low != high else None


def estimate(values, statistic):
    bounds = interval(values, statistic)
    limits = f"{bounds[0]:+.2f}, {bounds[1]:+.2f}" if bounds else "unavailable"
    return f"{statistic(values):+.2f} [{limits}]"


def nomination(gaps, target, card_ms, bid_ms, reference_clock, reference_mode):
    """The reopening league uses two endpoints, separate from neural screening."""
    decisive = sum(x != 0 for x in gaps)
    if (
        reference_mode != "rust_a"
        or card_ms < 1000
        or bid_ms < 15000
        or (reference_clock and reference_clock != (card_ms, bid_ms))
    ):
        return f"Diagnostic comparison only. Nomination requires equal league clocks against {LABELS['rust_a']}."
    if len(gaps) != target or target < 100 or target % 6 or decisive < 30:
        return f"No nomination · {len(gaps)}/{target} boards · {decisive} decisive. Require a complete balanced block and ≥30 decisive boards."
    bounds = [interval(gaps, stat) for stat in (fmean, elo_delta)]
    if all(b and b[0] > 0 for b in bounds):
        return f"Eligible for independent confirmation on fresh boards. Retain {LABELS['rust_a']} pending confirmation."
    return f"Keep {LABELS['rust_a']}. Both lower bounds must be positive."


# The dashboard must still accept complete logs from retired engines.
RATED_MODES = LABELS.keys() - {"policy_only"}


def completed(games, target):
    """Validate all four rotations before assigning any points to a board."""
    if target < 1:
        raise ValueError("Expected a positive board count")
    if not games:
        return []
    first = games[0]
    if first.get("planned_boards", target) != target:
        raise ValueError("Board target differs from the planned match length")
    fields = (
        "auction_rules",
        "build",
        "workers",
        "planned_boards",
        "first_seed",
        "started",
        "trace_version",
        "bid_simulations",
        "candidate",
        "reference",
        "candidate_mode",
        "reference_mode",
        "candidate_hash",
        "reference_hash",
        "reference_card_ms",
        "reference_bid_ms",
        "simulations",
        "card_ms",
        "bid_ms",
    )
    boards = []
    for i, g in enumerate(games):
        b, r = divmod(i, 4)
        seats = list(rotations(b))[r]
        version = g.get("trace_version", 1 if "trace" in g else 0)
        if (
            version not in (0, 1, 2)
            or bool(version) != ("trace" in g)
            or any(len(row) != (8 if version == 2 else 6) for row in g.get("trace", []))
        ):
            raise ValueError(f"Inconsistent trace version at game {i + 1}")
        if (
            b >= target
            or (g["board"], g["rotation"], g["seed"]) != (b, r, first["seed"] + b)
            or g["mask"] != sum(1 << seat for seat in seats[:2])
            or not valid_scores(g["contract"], g["scores"])
            or g.get("first_seed", first["seed"]) != first["seed"]
            or g.get("bid_simulations", 0) != 0
            or any(g.get(k) != first.get(k) for k in fields)
            or g["reference_mode"] not in RATED_MODES
            or g["candidate_mode"] not in RATED_MODES
            or g.get("simulations", 0) != 0
            or min(
                g["card_ms"], g["bid_ms"], g["reference_card_ms"], g["reference_bid_ms"]
            )
            <= 0
        ):
            raise ValueError(f"Inconsistent paired match at game {i + 1}")
        if r == 3:
            boards.append(games[i - 3 : i + 1])
    return boards


def candidate_scores(g):
    return [s for p, s in enumerate(g["scores"]) if g["mask"] & (1 << p)]


def net(g):
    return sum(candidate_scores(g))
