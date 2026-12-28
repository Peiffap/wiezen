"""The scheduler owns seat assignments. Rust owns every in-game action."""

import json
from types import SimpleNamespace

import pytest

import strategy
from experiments import duplicate, ratings
from rl.rotations import rotations


def test_four_clock_rotation_balances_all_hands_and_neighbours():
    for agent in range(4):
        neighbours = []
        for board in range(6):
            seats = list(rotations(board))
            assert sorted(s[agent] for s in seats) == list(range(4))
            neighbours.append(seats[0].index((seats[0][agent] + 1) % 4))
        assert all(neighbours.count(j) == 2 for j in range(4) if j != agent)


@pytest.mark.parametrize(
    "cards,mult",
    [
        ([1, 1, 2, 3], 100),
        ([100, 200, 300, 400], float("nan")),
        ([10, 100, 200, 300], 1),
        ([500, 1000, 2000, 9000], 15),
    ],
)
def test_bad_clocks(cards, mult):
    with pytest.raises(ValueError):
        duplicate.clocks_for(cards, mult)


def test_native_clock_dispatch_live_totals_and_analysis(tmp_path, monkeypatch):
    path = tmp_path / "run.jsonl"
    seen = []

    def match(seed, clocks):
        seen.append((seed, clocks))
        work = [dict(bid_visits=30, play_visits=0, bids=1, plays=0)] * 4
        trace = [(p, 52, 5, 50, 30, 0.2, "auction", 0.4) for p in range(4)]
        return ("Redeal", [0] * 4, [30] * 4, [0.1] * 4), work, trace

    monkeypatch.setattr(
        strategy,
        "require_native",
        lambda: SimpleNamespace(four_clock_match=match, AUCTION_RULES="test"),
    )
    duplicate.run(
        [
            "--boards",
            "6",
            "--clocks-ms",
            "100",
            "200",
            "300",
            "400",
            "--output",
            str(path),
        ]
    )
    assert len(seen) == 24
    for i in range(6):
        games = [clocks for seed, clocks in seen if seed == 20261227 + i]
        for seat in range(4):
            assert sorted(c[seat] for c in games) == [
                (x, 15 * x) for x in [100, 200, 300, 400]
            ]
    assert "24 of 24 games" in path.with_suffix(".live.html").read_text()
    assert "Redeal × 24" in path.with_suffix(".report.md").read_text()
    assert "P1 vs P2 · Bid · 0/24" in path.with_suffix(".report.md").read_text()
    assert len(path.with_suffix(".steps.csv").read_text().splitlines()) == 97
    lines = path.read_text().splitlines()
    for field, value in (
        ("seed", 0),
        ("scores", [1] * 4),
        ("agent_by_seat", [0] * 4),
        ("visits", [0] * 4),
    ):
        lines[1] = json.dumps({**json.loads(lines[1]), field: value})
        corrupt = tmp_path / field
        corrupt.write_text("\n".join(lines))
        with pytest.raises(ValueError):
            ratings.summarize(corrupt)
        lines = path.read_text().splitlines()


def test_rating_accounts_for_ties():
    assert ratings.elo([[0] * 4] * 8) == [1500] * 4
    boards = [[3, 1, -1, -3], [3, 0, 0, -3]]
    scores = ratings.elo(boards)
    assert scores[0] > scores[1] > scores[2] > scores[3]
    assert sum(scores) == pytest.approx(6000)
    assert ratings.elo(boards[::-1]) == scores


@pytest.mark.skipif(strategy._rust_core is None, reason="Native extension required")
def test_only_current_native_entry_points_are_published():
    n = strategy.require_native()
    assert callable(n.four_clock_match)
    for symbol in (
        "auction_tree_advice_fast",
        "rollout_fast",
        "rollouts_batch_fast",
        "rollouts_for_deal_fast",
        "sample_deals_fast",
        "exchange_request_fast",
        "legal_cards_fast",
        "trick_winner_fast",
        "rl_match",
        "rl_training_batch",
    ):
        assert not hasattr(n, symbol)


@pytest.mark.skipif(strategy._rust_core is None, reason="Native extension required")
def test_saved_open_hand_feature_ids_are_stable():
    n = strategy.require_native()
    prefix = [52, 52, 52, 73, 52, 52, 52, 1, 3, 5, 0, 14, 21, 13]
    assert n.position_view(8955001, prefix)[-1] == "ba189d613ad272c5"


def test_live_scores_exclude_incomplete_out_of_order_boards():
    from experiments.live import render

    meta = dict(boards=2, seed=3, clocks=[(100, 1500)] * 4)
    rows = [
        (i, "Solo", [75, -25, -25, -25], 0, 0, [(0, 0, 0, 0)] * 4)
        for i in [3, 5, 1, 8, 2, 4]
    ]
    html = render(meta, rows)
    assert "1 complete boards" in html and "+300 pts" in html and "+450 pts" not in html
    assert "unavailable" in ratings.points_interval([0])
