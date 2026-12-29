"""Only arithmetic fixtures. No deals, calls or measurement."""

import math

import pytest

from experiments.duplicate_precision import pilot, screen


def costs(scale):
    # Large schedule effects must not enter the within-order variance.
    return {
        b: (20 * (b % 6) + scale * (b // 6), 20 * (b % 6) + 3 * (b // 6), 0.5, 1)
        for b in range(24)
    }


def test_perfect_correlation_is_insufficient():
    tie = pilot(costs(2), hours=100)
    assert tie["high_variance"] == 15
    assert tie["difference_variance"] == pytest.approx(15 / 9)
    assert tie["ratio"] == pytest.approx(1)
    assert tie["half_widths"]["paired"] == pytest.approx(1.96 * math.sqrt(0.15))
    assert not tie["paired_passes"]
    assert all(r["correlation"] == pytest.approx(1) for r in tie["orders"])
    assert not pilot(costs(1), hours=100)["paired_passes"]
    better = pilot(costs(3), hours=100)
    assert better["paired_passes"]
    assert better["leave_one_out"] == [0.75] * 24


def test_all_ties_and_one_informative_board():
    rows = dict.fromkeys(range(24), (0, 0, 1, 2))
    empty = pilot(rows, hours=10)
    assert not empty["paired_passes"]
    assert empty["ratio"] is empty["half_widths"]["direct"] is None
    assert empty["orders"][0]["correlation"] is None
    rows[0] = (-2, -2, 1, 2)
    result = pilot(rows, hours=10)
    assert result["ratio"] < 1 and not result["paired_passes"]
    assert result["leave_one_out"][0] is None
    assert result["orders"][0]["decisive_low"] == 1


@pytest.mark.parametrize("bad", [0, -1, math.inf, math.nan])
def test_bad_hours(bad):
    with pytest.raises(ValueError):
        pilot(costs(2) | {0: (1, 2, bad, 1)}, hours=10)


def test_wrong_schedules_subsets_and_missing_gaps():
    with pytest.raises(ValueError):
        pilot({b or 25: row for b, row in costs(3).items()}, hours=10)
    low = dict.fromkeys(range(1008), 0)
    high = dict.fromkeys(range(252), 0)
    with pytest.raises(ValueError):
        screen(low, high, paired=range(1, 253), seed=1)
    with pytest.raises(ValueError):
        screen(low, high, paired=[*high, 0], seed=1)
    with pytest.raises(ValueError):
        screen(low, high | {0: math.nan}, paired=high, seed=1)
    high[253] = high.pop(0)
    with pytest.raises(ValueError):
        screen(low, high, paired=high, seed=1)


def test_joint_bootstrap_and_different_subset_mean():
    # The first quarter within each order is observed at both levels.
    # H-L cancels the paired L contribution exactly after weighting.
    low = {b: 4 * ((b // 6) % 2) if b < 252 else -1 for b in range(1008)}
    high = {b: low[b] * 0.75 for b in range(252)}
    result = screen(low, high, paired=high, seed=2)
    assert result["low"]["mean"] == pytest.approx(-0.25)
    assert result["low"]["ties"] == 126
    assert result["low"]["severe"] == 756
    assert result["low"]["mean_severe"] == -1
    assert result["direct_high"]["mean"] == pytest.approx(1.5)
    assert result["direct_high"]["severe"] == 0
    assert result["correction"]["mean"] == pytest.approx(-0.5)
    for name in ("low", "correction", "direct_high"):
        row = result[name]
        assert row["interval"][0] < row["mean"] < row["interval"][1]
    adjusted = result["adjusted_high"]
    assert adjusted["mean"] == pytest.approx(-0.75)
    assert adjusted["leave_one_out"] == pytest.approx([-0.75, -0.75])
    assert adjusted["interval"] is None


def test_seed_required_and_complete_ties_are_uninformative():
    low = dict.fromkeys(range(1008), 0)
    high = dict.fromkeys(range(252), 0)
    with pytest.raises(ValueError):
        screen(low, high, paired=high, seed=None)
    summary = screen(low, high, paired=high, seed=3)
    assert summary["adjusted_high"]["interval"] is None
    assert summary["low"]["ties"] == 1008
    assert summary["direct_high"]["ties"] == 252
