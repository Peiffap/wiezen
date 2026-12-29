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
    assert settle("one", start) == board
    assert (board.game_no, board.dealer) == (2, 1)
    assert board.scores([" Left ", " YOU ", "Right", "New"]) == [-25, 75, -25, 0]
    assert review.status(store) == {"one": "queued"}
    selected = review.selected(store, "one")
    assert selected["game"]["tricks_won"] == [13, 0, 0, 0]
    assert selected["game"]["decision_log"][0]["chosen_card"] == "H2"
    assert selected["game"]["auction_log"][0]["chosen"] == "Solo"
    assert selected["runs"][0]["all_seats"]
    renamed = ["left", "you", "New", "Right"]
    board = settle("two", board, renamed)
    assert board.scores(renamed) == [50, 50, -25, -50]
    assert scoreboard.load(store).players == renamed
    with closing(sqlite3.connect(store)) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone() == (1,)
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
        scoreboard.start(store, start, {})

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
    board = scoreboard.start(store, board, dict(players=names, dealer=3))
    assert board.game_no == 1 and board.dealer == 3 and board.players == names
    assert board.scores(["You"] + names) == [0] * 5
    before = board
    board = review.archive_manual("pass", dict(redeal(), source="manual"), board)
    assert board.game_no == 1 and board.dealer == 0 and board.games == 1
    with pytest.raises(ValueError, match="another session"):
        review.archive_manual("stale", dict(redeal(), source="manual"), before)
    review.enqueue(store, "play", redeal())
    assert scoreboard.load(store) == board
    board = settle("again", board)
    assert board.game_no == 2 and board.dealer == 1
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
    review.save(store, "previous play", redeal())
    assert all(c["session_id"] is None for c in review.cards(store).values())
    assert scoreboard.sessions(store) == []
    assert scoreboard.load(store, "practice").game_no == 1
    before = store.read_bytes()
    start = scoreboard.load(store)
    assert store.read_bytes() == before
    assert start.game_no == 1 and start.totals == {}
    board = settle("new", start)
    assert review.selected(store, "new")["game"]["game_no"] == 1
    assert scoreboard.load(store) == board
    assert board.scores(board.players) == [75, -25, -25, -25]
    reset = scoreboard.start(store, board, {})
    assert reset == scoreboard.load(store)
    assert reset.game_no == 1 and reset.totals == {}
    assert review.selected(store, "previous") == original
    assert set(review.cards(store)) == {"previous", "previous play", "new"}


def test_modes_resume_independently_and_retain_settings_on_each_deal(store):
    picks = [("Same", 250, 2000)] * 3
    setup = dict(
        players=["Left", "Left", "Across", "Right"],
        dealer=3,
        practice_help=True,
        play_seconds=4,
        bid_seconds=6,
        picks=picks,
        checkpoints=["frozen"] * 3,
    )
    play = scoreboard.configure(store, scoreboard.load(store, "practice"), setup)
    manual = scoreboard.configure(
        store, scoreboard.load(store), dict(play_seconds=7, auto_bids=True)
    )
    assert manual.session_id != play.session_id
    manual = settle("m", manual)
    view = dict(
        review.manual_view(solo()), source="practice", players=play.players, game_no=1
    )
    play = review.archive_play("p", view, play, picks)
    assert play.game_no == 2 and play.dealer == 0
    assert play.scores(play.players) == [75, -25, -25, -25]
    assert play == review.archive_play("p", view, play, picks)
    assert review.status(store) == {"m": "queued"}
    assert scoreboard.load(store, "practice") == play
    assert scoreboard.load(store) == manual
    assert play.setup["checkpoints"] == ["frozen"] * 3
    assert review.cards(store)["p"]["session_id"] == play.session_id
    assert review.cards(store)["p"]["opponents"] == [list(p) for p in picks]
    saved = review.selected(store, "p")["game"]
    assert saved["setup"]["dealer"] == 3 and saved["setup"]["bid_seconds"] == 6
    assert saved["session_id"] == play.session_id
    updated = scoreboard.configure(store, play, dict(play.setup, bid_seconds=12))
    assert updated.session_id == play.session_id
    assert updated.games == 1 and updated.totals == play.totals
    assert review.selected(store, "p")["game"] == saved
    fresh = scoreboard.start(store, updated, {})
    assert fresh.game_no == 1 and fresh.dealer == 3 and fresh.setup == {}
    assert fresh.scores(fresh.players) == [0] * 4
    assert scoreboard.load(store) == manual
    assert scoreboard.sessions(store) == [fresh, manual, updated]
    with pytest.raises(ValueError, match="another session"):
        review.archive_play("late", view, updated, picks)
    with pytest.raises(ValueError, match="already"):
        review.archive_play("p", view, fresh, picks)
    assert scoreboard.sessions(store) == [fresh, manual, updated]
    assert list(review.cards(store)) == ["p", "m"]
    assert review.selected(store, "m")["game"]["setup"]["auto_bids"]


def test_play_starts_on_first_save_and_manual_redeal_after_reset_is_stale(store):
    initial = scoreboard.load(store, "practice")
    assert not store.exists()
    picks = [("Rust", 500, 3000)] * 3
    play = review.archive_play("play", redeal(), initial, picks)
    assert play.setup["picks"] == [list(p) for p in picks]
    assert play.game_no == 2
    old = scoreboard.load(store)
    current = scoreboard.start(store, old, {})
    with pytest.raises(ValueError, match="another session"):
        review.archive_manual("late", dict(redeal(), source="manual"), old)
    assert scoreboard.load(store) == current
    assert scoreboard.load(store, "practice") == play
    assert review.status(store) == {}


def test_stale_game_and_malformed_earlier_deal_cannot_corrupt_a_session(store):
    with review_store.write(store) as db:
        db.execute("INSERT INTO deals(id,game) VALUES('broken','{')")
    start = scoreboard.load(store)
    with pytest.raises(ValueError, match="game number"):
        review.archive_manual("wrong", review.manual_view(solo()), start)
    assert scoreboard.sessions(store) == []
    board = settle("one", start)
    assert scoreboard.load(store) == board
    assert list(review.cards(store)) == ["one"]
    assert scoreboard.start(store, board, {}).game_no == 1
    with pytest.raises(ValueError, match="already"):
        settle("one", start)


def test_saved_seat_changes_survive_reload_without_engine(store, monkeypatch):
    import strategy

    board = scoreboard.load(store)
    for i, (contract, changes) in enumerate(
        [("Vraag + meegaan", [4, 4, -4, -4]), ("Vraag alleen", [-2, -2, 6, -2])]
    ):
        view = dict(
            phase="Done",
            source="manual",
            dealer=board.dealer,
            contract=contract,
            scores=changes,
            players=board.players,
            game_no=board.game_no,
        )
        with review_store.write(store) as db:
            scoreboard.record(db, str(i), view, board, None)
        board = scoreboard.load(store)
    monkeypatch.setattr(strategy, "_rust_core", None)
    assert scoreboard.load(store).scores(board.players) == [2, 2, 2, -6]
