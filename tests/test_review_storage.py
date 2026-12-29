"""Incremental checkpoints and selective reads against temporary archives."""

import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest
from test_position_ui import replay

import game_review
import practice_coach as coach
import practice_review as review
import review_store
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


def test_catalog_selection_reuses_only_the_validated_number(archive, component_click):
    path = review.HISTORY
    review.save(path, "first", redeal())
    with review_store.write(path) as db:
        review_store.insert(db, "invalid", "{")
    review.save(path, "bad-seat", dict(redeal(), bids=[[9, "Pass", None]]))
    review.enqueue(path, "second", dict(redeal(), source="manual", game_no=1))
    app = AppTest.from_string(
        "import practice_coach\npractice_coach.render()",
        default_timeout=20,
    )
    with (
        patch.object(review_store, "card_data", wraps=review_store.card_data) as cards,
        patch.object(review_store, "selected", wraps=review_store.selected) as selected,
        patch.object(
            game_review, "downloads", wraps=game_review.downloads
        ) as downloads,
    ):
        app.run()
        catalog = archive(app)
        assert [(g["key"], g["number"]) for g in catalog["games"]] == [
            ("second", 2),
            ("first", 1),
        ]
        assert cards.call_count == 1 and not selected.called
        component_click(
            app,
            "wiezen_archive",
            "select",
            dict(key="second", token=catalog["token"], number=999),
        )
        # The selection fragment validates the key. Its full rerun reads only the deal.
        assert cards.call_count == 2 and selected.call_count == 1
        first = replay(app)
        assert first["pending"]
        review.save(path, "third", redeal())
        app.run()
        assert replay(app)["revision"] == first["revision"]
        tick = next(
            m.delta.fragment_id
            for m in app._last_run_msgs
            if m.delta.new_element.bidi_component.id.endswith("review_poll")
        )
        with review_store.write(path) as db:
            db.execute("UPDATE jobs SET state='error: interrupted' WHERE id='second'")
        app._run(fragment_id=tick)
        assert not replay(app)["pending"]
        assert any("interrupted" in c.proto.body for c in app.get("html"))
        assert cards.call_count == 2
        assert [c.args[1] for c in selected.call_args_list] == ["second"] * 3
        assert [c.args[0] for c in downloads.call_args_list] == ["wiezen-deal-2"] * 3

        with review_store.write(path) as db:
            db.execute("DELETE FROM deals WHERE id='second'")
        app.run()
        assert not app.exception and not app.get("download_button")
        assert [g["key"] for g in archive(app)["games"]] == ["third", "first"]
        assert cards.call_count == 3
        archive(app, "first")
        assert downloads.call_args.args[0] == "wiezen-deal-1"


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

    def track(game, seat=0, *, display_only=False):
        # Rotated seats also delegate to seat zero on their private view.
        assert display_only
        if "source" in game:
            seats.append(seat)
        return decisions(game, seat, display_only=display_only)

    monkeypatch.setattr(review, "decisions", track)
    app = AppTest.from_string(
        "import practice_coach\npractice_coach.render()", default_timeout=20
    ).run()
    assert not app.exception
    missing = review.missing_estimates
    with patch.object(review, "missing_estimates", wraps=missing) as check:
        archive(app, "done")
    assert check.call_count == 4
    assert seats == [0, 1, 2, 3]
    assert not any(
        b.label in ("Analyze this deal", "Resume review") for b in app.button
    )
