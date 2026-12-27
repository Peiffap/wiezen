"""Balanced seating, reporting and paired ratings without a timed run."""

import itertools
import json

import pytest

import rules
from experiments import duplicate, ratings
from experiments.tournament_four_player import _metrics


def test_all_rotations_play_identical_hands_and_opponents_balance(monkeypatch):
    def play(index, seed, configs, native, *, single_deal):
        assert single_deal
        return dict(
            agent_by_seat=[(p - index) % 4 for p in range(4)],
            card_time=[duplicate.CONFIGS.index(c) for c in configs],
        )

    monkeypatch.setattr(duplicate, "play_game", play)
    monkeypatch.setattr(duplicate.strategy, "require_native", lambda: None)
    games = [duplicate.rotation((i, 7)) for i in range(24)]
    assert {tuple(g["agent_by_seat"]) for g in games} == set(
        itertools.permutations(range(4))
    )
    for offset in range(0, 24, 4):
        for seat in range(4):
            assert {
                g["agent_by_seat"][seat] for g in games[offset : offset + 4]
            } == set(range(4))
    assert all(g["card_time"] == list(range(4)) for g in games)


def test_metrics_distinguish_deals_from_evaluations():
    data = _metrics(
        [dict(attempts=220, samples=220), dict(attempts=220, samples=120)], 0.1
    )
    assert data["draws"] == 220
    assert data["evaluations"] == 340


def test_ratings_tie_order_and_shuffle_resampling():
    assert ratings.elo([[0] * 4] * 8) == [1500] * 4
    boards = [[9, 1, 1, -11], [4, 2, 2, -8], [0, 0, 0, 0]]
    result = ratings.elo(boards)
    assert result[0] > result[1] == result[2] > result[3]
    assert sum(result) == pytest.approx(6000)
    assert ratings.elo(boards[::-1]) == result
    assert ratings.interval([1] * 4, 100) == (1, 1, 1)


def test_duplicate_report_checks_complete_rotation_and_scores(tmp_path):
    games = [
        dict(
            shuffle_block=0,
            original_hands=[[s + r for r in rules.RANKS] for s in "HCDS"],
            dealer=3,
            turned_card="S2",
            agent_by_seat=[(p - i) % 4 for p in range(4)],
            contract="Solo",
            trump=None,
            partner=None,
            declarer=0,
            target=13,
            exchange=None,
            miserie_players=None,
            played_records=[
                [p, s + r] for r in rules.RANKS for p, s in enumerate("HCDS")
            ],
            card_searches=[dict(draws=125, evaluations=245, seconds=0.1, options=2)]
            * 52,
            score_changes=[75, -25, -25, -25],
            tricks=[13, 0, 0, 0],
            bids=[
                dict(
                    seat=p,
                    action="Pass" if p else "Solo",
                    analysis=dict(
                        draws=25,
                        options=2,
                        evaluations=50,
                        seconds=0.1,
                        expected_score=0,
                        positive_probability=0.5,
                    ),
                )
                for p in range(4)
            ],
        )
        for i in range(4)
    ]
    path = tmp_path / "tournament.jsonl"
    meta = dict(
        boards=1, players=duplicate.CONFIGS, seed=10, workers=1, rayon_threads=1
    )

    def read():
        path.write_text("\n".join(map(json.dumps, [meta, *games])))
        return ratings.load_boards(path)

    report = ratings.report(*read())
    assert "Trick 13 | 125.0 | 125.0" in report
    assert "Trick 1 | 245.0 | 245.0" in report
    assert "25.0% | 1500.0" in report
    csv_path = tmp_path / "steps.csv"
    ratings.export_steps(csv_path, *read())
    assert "Card,52,13,4,python_100ms,1,100.0,125.0,245.0,2.0" in csv_path.read_text()
    games[0]["score_changes"] = [0] * 4
    with pytest.raises(ValueError, match="Incorrect result"):
        read()
    games[0]["agent_by_seat"] = games[1]["agent_by_seat"]
    with pytest.raises(ValueError, match="missed a hand"):
        read()
    games.pop()
    with pytest.raises(ValueError, match="Incomplete tournament"):
        read()


def test_conditional_forecasts_use_each_declarers_own_goal():
    game = dict(
        contract="Piccolo",
        target=1,
        miserie_players=[0, 2],
        bids=[
            dict(seat=s, action="Piccolo", analysis=dict(contract_probability=prob))
            for s, prob in [(0, 0.7), (2, 0.9)]
        ],
        tricks=[1, 5, 0, 7],
        score_changes=[20, 0, -20, 0],
    )
    assert (
        ratings.contract_forecasts([[game]])[-1]
        == "| Piccolo | 2 | 80.0% | 1 | 50.0% | +0.00 |"
    )


def test_replay_tracks_each_declarer_on_recorded_hands(monkeypatch):
    # Every seat plays one suit. Seat zero wins every trick during play.
    records = [[p, suit + r] for r in rules.RANKS for p, suit in enumerate("HCDS")]
    game = dict(
        contract="Miserie",
        declarer=0,
        miserie_players=[0, 1],
        target=0,
        dealer=3,
        tricks=[13, 0, 0, 0],
        played_records=records,
    )
    if ratings.strategy._rust_core is None:
        pytest.skip("Needs Rust for replay")
    monkeypatch.setattr(
        ratings.strategy,
        "_simulate_candidate_to_end",
        lambda *a: pytest.fail("Python simulation"),
    )
    count, start, finish, changes = ratings.replay_changes(game)
    assert (count, start, finish) == (2, 1, 1)
    assert sum(changes.values()) == finish - start
