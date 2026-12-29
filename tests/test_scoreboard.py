"""One Assist transaction, including standings and the shared worker queue."""

import sqlite3
from contextlib import closing

import pytest
from test_auto_review import solo
from test_review_storage import redeal

import practice_review as review
import review_store
import scoreboard


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(review, "_start", lambda *_: None)
    monkeypatch.setattr(review, "engine_build", lambda: "synthetic")
    return review.HISTORY


def settle(key, board, players=None):
    data = dict(
        solo(),
        game_no=board.game_no,
        dealer=board.dealer,
        players=players or board.players,
        tricks_won=[13, 0, 0, 0],
        auction_log=[{"chosen": "Solo"}],
        decision_log=[{"chosen_card": "H2"}],
    )
    return review.archive_manual(key, review.manual_view(data), board)


def test_one_snapshot_supplies_standings_and_review(store):
    start = scoreboard.load(store)
    assert not store.exists()
    board = settle("one", start)
    assert board == scoreboard.load(store)
    assert (board.game_no, board.dealer) == (2, 1)
    assert board.scores([" Left ", " YOU ", "Right", "New"]) == [-25, 75, -25, 0]
    assert review.status(store) == {"one": "queued"}
    selected = review.selected(store, "one")
    assert selected["game"]["tricks_won"] == [13, 0, 0, 0]
    assert selected["game"]["decision_log"][0]["chosen_card"] == "H2"
    assert selected["game"]["auction_log"][0]["chosen"] == "Solo"
    assert selected["runs"][0]["all_seats"]
    assert store.parent.joinpath("log.json").exists() is False
    renamed = ["left", "you", "New", "Right"]
    board = settle("two", board, renamed)
    assert board.scores(renamed) == [50, 50, -25, -50]
    assert scoreboard.load(store).players == renamed
    with closing(sqlite3.connect(store)) as db:
        assert db.execute(
            "SELECT deal,reset FROM assist_board ORDER BY revision"
        ).fetchall() == [("one", None), ("two", None)]
        assert db.execute("SELECT COUNT(*) FROM deals").fetchone() == (2,)


def test_failed_job_setup_rolls_back_score_and_stale_tabs_cannot_reset(
    store, monkeypatch
):
    start = scoreboard.load(store)
    board = settle("first", start)
    with pytest.raises(ValueError, match="already"):
        settle("first", board)
    with pytest.raises(ValueError, match="another session"):
        settle("stale", start)
    with pytest.raises(ValueError, match="another session"):
        scoreboard.reset(store, start.revision, board.players, 1)

    def fail(*args):
        raise sqlite3.OperationalError("simulated failure")

    monkeypatch.setattr(review_store, "request", fail)
    with pytest.raises(sqlite3.OperationalError):
        settle("second", board)
    assert scoreboard.load(store) == board
    assert list(review.cards(store)) == ["first"]
    assert review.status(store) == {"first": "queued"}


def test_reset_does_not_remove_reviews_or_count_redeals_and_practice(store):
    board = settle("first", scoreboard.load(store))
    names = ["D", "C", "B", "A"]
    board = scoreboard.reset(store, board.revision, names, 3)
    assert board.game_no == 1 and board.dealer == 3 and board.players == names
    assert board.scores(["You"] + names) == [0] * 5
    review.archive_manual("pass", dict(redeal(), source="manual"), board)
    review.enqueue(store, "play", redeal())
    assert scoreboard.load(store) == board
    board = settle("again", board)
    assert board.game_no == 2 and board.dealer == 0
    assert board.scores(names) == [75, -25, -25, -25]
    assert list(review.cards(store)) == ["again", "play", "pass", "first"]


def test_engine_change_keeps_settlement_and_recoverable_request(store, monkeypatch):
    def missing():
        raise RuntimeError("unavailable")

    monkeypatch.setattr(review, "engine_build", missing)
    board = settle("first", scoreboard.load(store))
    assert board.scores(board.players) == [75, -25, -25, -25]
    assert review.status(store) == {"first": "queued"}
    assert review.selected(store, "first")["runs"] == []


def test_upgrade_keeps_earlier_sqlite_deals_out_of_new_standings(store):
    prior = dict(solo(), game_no=99, players=["You", "A", "B", "C"])
    review.save(store, "previous", review.manual_view(prior))
    original = review.selected(store, "previous")
    before = store.read_bytes()
    start = scoreboard.load(store)
    assert store.read_bytes() == before
    assert start.game_no == 1 and start.totals == {}
    board = settle("new", start)
    assert review.selected(store, "new")["game"]["game_no"] == 1
    assert scoreboard.load(store) == board
    assert board.scores(board.players) == [75, -25, -25, -25]
    reset = scoreboard.reset(store, board.revision, board.players, 2)
    assert reset == scoreboard.load(store)
    assert reset.game_no == 1 and reset.totals == {}
    assert review.selected(store, "previous") == original
    assert set(review.cards(store)) == {"previous", "new"}
