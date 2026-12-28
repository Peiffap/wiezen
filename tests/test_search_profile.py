import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

import practice_review
import review_store
import strategy
from experiments import search_profile as profile


def test_public_bid_prefix_stops_before_exchange_and_restores_table_seats(monkeypatch):
    row = dict(dealer=2, prefix=[53, 52, 54, 52, 12, 0, 1, 2])
    assert profile.public_bids(row) == [
        (3, "Vraag"),
        (0, "Pass"),
        (1, "Meegaan"),
        (2, "Pass"),
    ]
    assert profile.public_bids(dict(prefix=[])) == []
    assert profile.public_bids({}) is None

    core = SimpleNamespace(SearchProfile=lambda: SimpleNamespace(read=lambda: ([], [])))
    monkeypatch.setattr(strategy, "require_native", lambda: core)
    inputs = dict(
        hand=["DA"],
        turned_card="H6",
        bids=[dict(seat=3, action="Pass")],
        phase="auction",
        base_contract="Troel",
        base_declarer=2,
    )
    turn = practice_review.Turn("Bid 2", "Pass", "", inputs, forced=True, actor=3)
    saved = profile.saved_turn(turn, (1, 1), 1)
    assert saved["declaration"] == ("Troel", 1)
    assert profile.public_bids(saved) == [(2, "Pass")]
    inputs.pop("base_contract")
    inputs.update(trick=[], declaration=("Troela", 1, 3))
    played = profile.saved_turn(turn, (1, 1), 1)
    assert played["declaration"] == ("Troela", 0)
    assert "partner" not in played


def test_profile_uses_card_ids_after_contraction_and_keeps_builds_separate(monkeypatch):
    labels = ["H2", "H4", "CA"]
    stats = [(3, 3, 1, 0.1, 4, 10), (3, 3, 1, 0.1, 0, 0), (3, 3, 2, 0.1, 4, 10)]
    frames = [(9, False, stats)]
    core = SimpleNamespace(
        SearchProfile=lambda: SimpleNamespace(read=lambda: (labels, frames)),
        position_search=lambda *args, **kw: dict(
            choice=25, grouped=1, representatives=[0, 0, 25]
        ),
    )
    monkeypatch.setattr(strategy, "require_native", lambda: core)
    monkeypatch.setattr(profile, "verify", lambda c: None)
    case = dict(
        id=1,
        phase="play",
        scenario="late",
        seed=1,
        prefix=[],
        observation="private",
        legal=[0, 2, 25],
        actor=1,
        contract="Piccolo",
    )
    row = profile.position(case, (60000, 10000), 39)
    assert row["selected"] == "CA"
    first, alias, _ = profile.summarize(row)
    assert alias["alias"] == first["name"] and alias["ev"] == first["ev"]
    assert sum(o["draws"] for o in profile.summarize(row)) == 6
    assert sum(o["ms"] for o in profile.summarize(row)) == 8
    assert "__DATA__" not in profile.render([row])
    for other in (row, dict(row, build="old")):
        with pytest.raises(ValueError, match="Mixed native builds"):
            profile.render([dict(row, build="new"), other])
    stats[1] = stats[0]
    with pytest.raises(ValueError, match="charged"):
        profile.summarize(row)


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


def test_saved_profile_reads_one_game_without_estimates(tmp_path):
    path = tmp_path / "reviews.db"
    assert review_store.game_by_number(path, 1) is None and not path.exists()
    for key, dealer in [("z", 1), ("a", 3), ("b", 2)]:
        review_store.save(path, key, dict(phase="Done", game_no=1, dealer=dealer))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE deals SET game='broken' WHERE id='b'")
        db.execute("UPDATE deals SET results='broken'")
        db.execute("INSERT INTO estimates VALUES ('a',0,0,0,'broken')")
    assert review_store.game_by_number(path, 1)["dealer"] == 1
    assert review_store.game_by_number(path, 2)["dealer"] == 3
    for invalid in (-1, 0, 4):
        assert review_store.game_by_number(path, invalid) is None
