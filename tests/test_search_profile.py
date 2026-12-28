from types import SimpleNamespace

import pytest

import practice_review
import strategy
from experiments import search_profile as profile


def test_after_flag_only_charges_future_time_and_keeps_recoveries():
    def stats(n, ev, cost):
        return [n, n, ev, 0.1, cost, 100]

    row = dict(
        labels=["Vraag", "Pass"],
        phase="bid",
        frames=[
            [10, False, [stats(5, 1, 6), stats(5, -9, 4)]],
            [60, False, [stats(30, 1, 35), stats(30, -3, 25)]],
            [100, True, [stats(15, 1, 55), stats(15, 2, 45)]],
        ],
    )
    best, other = profile.summarize(row)
    assert best["flag_ms"] is None and best["later_ms"] == 0
    assert other["flag_ms"] == 60 and other["later_ms"] == 20
    assert other["draws"] == 45 and other["visits"] == 100
    assert other["ev"] == 2 and other["initial"] == -3
    assert other["recheck"] and other["first_ms"] == 25
    assert profile.summarize(dict(labels=[])) == []


def test_archived_turn_does_not_run_postgame_policy(monkeypatch):
    core = SimpleNamespace(
        SearchProfile=lambda: SimpleNamespace(read=lambda: ([], [])),
        last_tree_visits=lambda: 7,
    )
    monkeypatch.setattr(strategy, "require_native", lambda: core)
    turn = practice_review.Turn(
        "Trick 1",
        "HA",
        "Lead",
        dict(hand=["HA", "H3"], turned_card="C2", trick=[], exhaust_candidates=True),
    )

    def recommend(**kw):
        assert not kw["exhaust_candidates"] and "fixed_hands" not in kw
        assert kw["time_budget_seconds"] == 10 and kw["seed"] == 39
        return [dict(card="H3")]

    monkeypatch.setattr(strategy, "recommend", recommend)
    row = profile.saved_turn(turn, (60000, 10000), 39)
    assert (
        row["selected"] == "H3" and row["played_action"] == "HA" and row["visits"] == 7
    )
    turn.forced = True
    assert profile.saved_turn(turn, (60000, 10000), 40)["visits"] == 0


@pytest.mark.skipif(strategy._rust_core is None, reason="Native profiler")
def test_real_archive_profile_uses_seat_points_and_complete_sweeps():
    game = dict(
        hand=strategy.DECK[1:13],
        dealer=3,
        turned="S2",
        contract="Vraag alleen",
        side=[0],
        declaration=None,
        exchange=None,
        refused=[],
        trump="S",
        bids=[(p, "Pass" if p else "Vraag", None) for p in range(4)],
        records=[(p, s + "2") for p, s in enumerate("HCDS")],
    )
    # Only use the pre-auction turn and the first lead.
    bid, alone, lead, *_ = practice_review.decisions(game)
    for i, turn in enumerate([bid, alone, lead]):
        row = profile.saved_turn(turn, (1400, 600), 204 + i)
        assert row["frames"] and row["visits"] > 0
        assert row["selected"] in [*row["labels"], "Redeal"]
        assert sum(o["ms"] for o in profile.summarize(row)) <= row["elapsed_ms"]
        assert "__DATA__" not in profile.render([row])
