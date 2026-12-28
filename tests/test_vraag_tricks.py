"""Synthetic traces only. A human rule of thumb plays no part in scoring."""

import pytest

from experiments.vraag_tricks import bid_forecast, compare_forecasts, joined, summarize


def test_private_ask_pools_all_possible_volunteers_by_standing_mass():
    rows = [
        "joined 53 0 2 2 0 1 1 1 1 4 2 6 1",
        "joined 53 0 2 2 3 1 2 3 5 0 3 12 24",
        "joined 53 1 2 2 3 1 1 1 1 1 0 7 5",
        "joined 52 0 2 3 0 0 1 1 1 2 2 2 7",
    ]
    assert bid_forecast(rows, 2, 53) == dict(
        n=3, weight=4, ess=16 / 6, asker=4.5, volunteer=7
    )
    assert bid_forecast(rows, 2, 53, stage=1)["asker"] == 7
    assert bid_forecast(rows[3:], 2, 53) is None
    assert bid_forecast(["joined 54 0 0 2 0 1 1 1 1 3 3 2 5"], 0, 54)["volunteer"] == 3
    for bad in (
        [*rows, rows[0]],
        [rows[0][:-1] + "0"],
        [rows[0].replace("2 2 0", "1 2 0")],
    ):
        with pytest.raises(ValueError):
            bid_forecast(bad, 2, 53)


def test_archive_keeps_losses_and_requires_a_complete_settlement():
    # Dealer 3 has all spades. Each other seat holds a different suit.
    trace = [[p, bid, 2, 0, 0, None] for p, bid in enumerate([53, 54, 52, 52])]
    for i in range(13):
        for p in [3, 0, 1, 2] if i else [0, 1, 2, 3]:
            trace.append([p, 13 * p + i, 13 - i, 0, 0, None])
    game = dict(
        seed=3,
        rotation=1,
        contract="Vraag + meegaan",
        trace=trace,
        scores=[-20, -20, 20, 20],
        visits=[0] * 4,
    )
    assert joined([game]) == {(3, 1): (0, 0)}
    assert not joined(
        [dict(game, contract=k) for k in ("Vraag alleen", "Redeal", "Piccolo")]
    )
    for change in (dict(trace=trace[:-4]), dict(scores=[2, 2, -2, -2])):
        with pytest.raises(ValueError):
            joined([game | change])


def test_pair_views_per_deal_and_check_forecast_coverage():
    pairs = {(10, 0): (2, 4), (10, 1): (4, 2), (11, 3): (6, 5)}
    row = summarize(pairs)
    assert (row["deals"], row["games"], row["losses"]) == (2, 3, 2)
    assert row["asker_volunteer_made"][0][0] == 4.5
    lines = [
        f"{seed} {rot} {role} {256 * (a + role)} {256 * j} {256 * int(a + j >= 8)}"
        for (seed, rot), (a, j) in pairs.items()
        for role in (0, 1)
    ]
    checked = compare_forecasts(pairs, lines, {(10, 0): 0})
    assert checked["asker"]["first_turn"][2][0] == 0
    assert checked["volunteer"]["first_turn"][2][0] == 1
    assert checked["asker"]["before_lead"][0] == [2, None, None]
    assert checked["volunteer"]["before_lead"] is None
    for invalid in (lines[1:], lines + [lines[0]]):
        with pytest.raises(ValueError):
            compare_forecasts(pairs, invalid, {})
