"""Incremental checkpoints and selective reads against temporary archives."""

import json
import sqlite3
from contextlib import closing

import pytest
from streamlit.testing.v1 import AppTest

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
    review.save(path, "one", redeal())
    monkeypatch.setattr(review, "review", estimate)
    with closing(sqlite3.connect(path)) as db:
        snapshot = db.execute("SELECT game, results FROM deals").fetchone()
        review.review_deal(path, "one")
        checkpoints = db.execute(
            "SELECT seat, turn, fixed FROM estimates ORDER BY seat, fixed"
        ).fetchall()
        assert checkpoints == [(p, 0, f) for p in range(4) for f in (0, 1)]
        assert db.execute("SELECT game, results FROM deals").fetchone() == snapshot
    game, human = review.load_deal(path, "one")
    assert review.all_complete(game, human)
    assert (game, human) == review.history(path)["one"]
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
    assert review.summaries(path) == {"game": (saved["date"], "practice", "Redeal", 0)}
    assert review.load_deal(path, "game")[1] == [{"old": 0}]
    monkeypatch.setattr(review, "review", estimate)
    review.review_deal(path, "game")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT game,results FROM deals").fetchone() == legacy
        assert db.execute("SELECT count(*) FROM estimates").fetchone() == (5,)
    game, human = review.history(path)["game"]
    assert human == [{"old": 0, "fixed": {"seat": 0, "fixed_deal": True}}]
    assert game["others"][1] == [{"old": 1, "fixed": {"old": 2}}]
    assert review.all_complete(game, human)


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
    assert review.load_deal(path, "one")[1] == [{"seat": 0, "fixed_deal": False}]


def test_selector_and_patterns_skip_unneeded_estimates(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review, "review", estimate)
    for key in ["older", "newer"]:
        review.save(path, key, redeal())
        review.review_deal(path, key)
    # A broken opponent checkpoint elsewhere must not affect the selected
    # deal, its labels or the human-only data used to derive patterns.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE estimates SET result='bad JSON' WHERE id='older' AND seat=2")
    assert list(review.summaries(path)) == ["newer", "older"]
    assert review.load_deal(path, "newer")[0]["others"][2][0]["seat"] == 2
    games = review.history(path, human_only=True)
    assert all("others" not in g and review.complete(g, r) for g, r in games.values())


def test_deal_selector_never_requests_full_history(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(review, "HISTORY", path)
    for key in ["first", "second"]:
        review.save(path, key, redeal())
    calls = []
    load = review.load_deal

    def track(db, key):
        calls.append(key)
        return load(db, key)

    monkeypatch.setattr(review, "load_deal", track)
    monkeypatch.setattr(
        review, "history", lambda *_args, **_kw: pytest.fail("Read the entire archive")
    )
    app = AppTest.from_string(
        'import practice_coach\npractice_coach.render("Deal review")',
        default_timeout=20,
    )
    app.run()
    assert not app.exception and calls == ["second"]
    app.selectbox(key="review_key").select("first").run()
    assert not app.exception and calls == ["second", "first"]


def test_pattern_projection_preserves_progress_and_ignores_hindsight(
    tmp_path, monkeypatch
):
    path = tmp_path / "reviews.db"

    def result(turn):
        return dict(options=[dict(name="Vraag")], best="Vraag", gap=1.5, flag=True)

    monkeypatch.setattr(review, "review", result)
    for key in ("first", "second", "third"):
        review.save(path, key, redeal())
        review.review_deal(path, key)
    full = review.history(path)
    compact = review.pattern_history(path)
    assert review.patterns(compact) == review.patterns(full)
    assert review.patterns(compact)[0]["count"] == 3
    assert review.pattern_history(path, "first") == {"first": compact["first"]}
    assert "others" not in compact["first"][0]
    assert full["first"][1][0]["options"] and full["first"][1][0]["fixed"]
    assert compact["first"][1][0]["options"] is None
    assert compact["first"][1][0]["fixed"] is None
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE estimates SET result='bad JSON' WHERE fixed=1")
        db.execute("DELETE FROM estimates WHERE id='third' AND fixed=1")
    latest = review.pattern_history(path)
    assert review.patterns(latest) == review.patterns(full)
    assert review.complete(*latest["first"])
    assert not review.complete(*latest["third"])


def test_missing_deal_read_never_creates_archive(tmp_path):
    path = tmp_path / "absent.db"
    with pytest.raises(KeyError):
        review.load_deal(path, "missing")
    assert not path.exists()


def test_inline_progress_and_forced_placeholders_survive_projection(tmp_path):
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
    saved, rows = review.pattern_history(path)["game"]
    assert rows[:-1] == [dict(flag=False, options=None, fixed=None)] * 13
    assert rows[-1] == dict(forced=True)
    assert not review.complete(saved, rows)
    rows[-1].update(options=None, fixed=None)
    assert review.complete(saved, rows)
    assert review.load_deal(path, "game")[1] == inline
