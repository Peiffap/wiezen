"""Incremental checkpoints and selective reads against temporary archives."""

import json
import sqlite3
from contextlib import closing

import pytest
from streamlit.testing.v1 import AppTest

import practice_coach as coach
import practice_review as review
import rules


def redeal():
    hands = {p: [s + r for r in rules.RANKS] for p, s in enumerate(rules.SUITS)}
    return dict(
        phase="Done",
        hand=hands[0],
        remaining=hands,
        dealer=3,
        turned="S2",
        contract="Redeal",
        declaration=None,
        scores=[0] * 4,
        records=[],
        bids=[(p, "Pass", None) for p in range(4)],
        exchange=None,
        refused=[],
    )


def estimate(turn):
    return {"seat": turn.actor, "fixed_deal": "fixed_hands" in turn.inputs}


def test_each_checkpoint_is_an_immutable_row_not_a_snapshot_rewrite(
    tmp_path, monkeypatch
):
    path = tmp_path / "reviews.db"
    review.save(path, "one", dict(redeal(), source="manual"))
    monkeypatch.setattr(review, "review", estimate)
    with closing(sqlite3.connect(path)) as db:
        snapshot = db.execute("SELECT game, results FROM deals").fetchone()
        review.review_deal(path, "one")
        checkpoints = db.execute(
            "SELECT seat, turn, fixed FROM estimates ORDER BY seat, fixed"
        ).fetchall()
        assert checkpoints == [(p, 0, f) for p in range(4) for f in (0, 1)]
        assert db.execute("SELECT game, results FROM deals").fetchone() == snapshot
    snapshot = review.selected(path, "one")
    game, human = snapshot["game"], snapshot["results"]
    assert coach.replay(game, human)["complete"]
    for seat, rows in {0: human, **game["others"]}.items():
        assert rows == [
            {
                "seat": seat,
                "fixed_deal": False,
                "fixed": {"seat": seat, "fixed_deal": True},
            }
        ]
    monkeypatch.setattr(
        review, "review", lambda _: pytest.fail("Recomputed an existing estimate")
    )
    review.review_deal(path, "one")


def test_resume_adds_only_missing_estimates_to_an_old_database(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    saved = redeal()
    saved["date"] = "2026-03-16T10:00:00"
    saved["others"] = {1: [{"old": 1, "fixed": {"old": 2}}]}
    legacy = (json.dumps(saved), '[{"old":0}]')
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE deals(id TEXT PRIMARY KEY, game TEXT, results TEXT)")
        db.execute("INSERT INTO deals VALUES ('game',?,?)", legacy)
    card = review.cards(path)["game"]
    assert (card["date"], card["source"], card["contract"], card["score"]) == (
        saved["date"],
        "practice",
        "Redeal",
        0,
    )
    assert review.selected(path, "game")["results"] == [{"old": 0}]
    monkeypatch.setattr(review, "review", estimate)
    review.review_deal(path, "game")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT game,results FROM deals").fetchone() == legacy
        assert db.execute("SELECT count(*) FROM estimates").fetchone() == (1,)
    snapshot = review.selected(path, "game")
    game, human = snapshot["game"], snapshot["results"]
    assert human == [{"old": 0, "fixed": {"seat": 0, "fixed_deal": True}}]
    assert game["others"][1] == [{"old": 1, "fixed": {"old": 2}}]
    assert coach.replay(game, human)["complete"]


def test_late_writer_cannot_replace_a_checkpoint(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    game = redeal()
    game.pop("remaining")
    review.save(path, "one", game)

    def finish_late(turn):
        monkeypatch.setattr(review, "review", estimate)
        review.review_deal(path, "one")
        return {"stale": True}

    monkeypatch.setattr(review, "review", finish_late)
    review.review_deal(path, "one")
    assert review.selected(path, "one")["results"] == [{"seat": 0, "fixed_deal": False}]


def test_selector_skips_unneeded_estimates(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review, "review", estimate)
    for key in ["older", "newer"]:
        review.save(path, key, dict(redeal(), source="manual"))
        review.review_deal(path, key)
    # A broken opponent checkpoint elsewhere must not affect the selected
    # deal or the selector labels.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE estimates SET result='bad JSON' WHERE id='older' AND seat=2")
    assert list(review.cards(path)) == ["newer", "older"]
    assert review.selected(path, "newer")["game"]["others"][2][0]["seat"] == 2


def test_deal_selector_never_requests_full_history(tmp_path, monkeypatch, archive):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review, "HISTORY", path)
    for key in ["first", "second"]:
        review.save(path, key, redeal())
    calls = []
    load = review.selected

    def track(db, key, run=None):
        calls.append(key)
        return load(db, key, run)

    monkeypatch.setattr(review, "selected", track)
    app = AppTest.from_string(
        "import practice_coach\npractice_coach.render()",
        default_timeout=20,
    )
    app.run()
    assert not app.exception and calls == []
    archive(app, "first")
    assert not app.exception and calls == ["first"]


def test_missing_deal_read_never_creates_archive(tmp_path):
    path = tmp_path / "absent.db"
    with pytest.raises(KeyError):
        review.selected(path, "missing")
    assert not path.exists()


def test_inline_progress_and_forced_placeholders_survive_loading(tmp_path):
    path = tmp_path / "legacy.db"
    game = redeal()
    game.update(
        contract="Solo",
        side=[0],
        trump=None,
        hand=[],
        remaining=None,
        bids=[(0, "Solo", None), *game["bids"][1:]],
        records=[
            (p, suit + rank)
            for rank in rules.RANKS
            for p, suit in enumerate(rules.SUITS)
        ],
        scores=[75, -25, -25, -25],
    )
    inline = [dict(flag=False, options=[1], fixed={"best": "Pass"}) for _ in range(13)]
    inline.append(dict(forced=True))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE deals(id TEXT PRIMARY KEY, game TEXT, results TEXT)")
        db.execute(
            "INSERT INTO deals VALUES ('game',?,?)",
            (json.dumps(game), json.dumps(inline)),
        )
    snapshot = review.selected(path, "game")
    saved, rows = snapshot["game"], snapshot["results"]
    assert rows == inline
    assert rows[-1] == dict(forced=True)
    assert [(i, f) for i, f, _ in review._updates(saved, 0, rows)] == [
        (13, False),
        (13, True),
    ]
    rows[-1].update(options=None, fixed=None)
    assert not list(review._updates(saved, 0, rows))
    assert review.selected(path, "game")["results"] == inline


def test_completed_replay_reconstructs_each_seat_once(tmp_path, monkeypatch, archive):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review, "HISTORY", path)
    monkeypatch.setattr(review, "review", estimate)
    review.save(path, "done", redeal())
    review.review_deal(path, "done")
    decisions = review.decisions
    seats = []

    def track(game, seat=0):
        # Rotated seats also delegate to seat zero on their private view.
        if "source" in game:
            seats.append(seat)
        return decisions(game, seat)

    monkeypatch.setattr(review, "decisions", track)
    app = AppTest.from_string(
        "import practice_coach\npractice_coach.render()", default_timeout=20
    ).run()
    assert not app.exception
    archive(app, "done")
    assert seats == [0, 1, 2, 3]
    assert not any(
        b.label in ("Analyze this deal", "Resume review") for b in app.button
    )
