"""Automatic review progress is independent of the selected replay."""

import json
import sqlite3
from contextlib import closing

from test_auto_review import exchanged
from test_review_runs import queue as queue
from test_review_storage import redeal

import practice_review as review
import review_store


def test_card_progress_tracks_requested_scope_and_manual_original(queue, monkeypatch):
    path, _, _ = queue
    view = dict(exchanged(), target=0, players=["You", "A", "B", "C"], game_no=4)
    review.enqueue(path, "first", view)
    review.enqueue(path, "second", dict(view, source="manual"))
    cards = review.cards(path)
    assert list(cards) == ["second", "first"]
    assert cards["first"] == dict(
        date=cards["first"]["date"],
        source="practice",
        players=view["players"],
        scope="all",
        opponents=[],
        session_id=None,
        game_no=4,
        contract="Miserie",
        target=0,
        trump=None,
        score=7,
        fixed_available=True,
        all_seats=False,
        done=0,
        total=3,
        status="running",
    )
    assert cards["second"]["total"] == 11 and cards["second"]["all_seats"]
    assert cards["second"]["status"] == "queued"
    review._worker(path)
    review.request_position(path, "first", 1, 2)
    review.request_review(path, "first", 6, 2)
    review._worker(path)
    with review_store.write(path) as db:
        db.execute("""DELETE FROM review_estimates WHERE run IN (
         SELECT run FROM review_runs WHERE id='first' AND scope='all')
         AND turn=1 AND fixed=1""")
        db.execute(
            "UPDATE review_runs SET completed_utc=NULL,current=(scope='all') WHERE id='first' AND scope!='position'"
        )
        db.execute("UPDATE jobs SET state='error: timeout' WHERE id='first'")

    def forbidden(*args, **kwargs):
        raise AssertionError("card query loaded a replay or used the engine")

    monkeypatch.setattr(review, "decisions", forbidden)
    monkeypatch.setattr(review.strategy, "require_native", forbidden)
    monkeypatch.setattr(review_store, "_read", forbidden)
    original = json.loads

    def compact(data):
        assert "expected_score" not in data and "remaining" not in data
        return original(data)

    monkeypatch.setattr(review_store.json, "loads", compact)
    cards = review.cards(path)
    assert cards["first"]["scope"] == "all" and cards["first"]["done"] == 2
    assert cards["first"]["status"] == "error: timeout"
    assert cards["second"]["done"] == cards["second"]["total"] == 11


def test_personal_progress_excludes_extra_positions(queue):
    path, _, _ = queue
    review.save(path, "first", redeal())
    review.request_review(path, "first", 5, 3)
    review.request_position(path, "first", 1, 0)
    for count, status in enumerate(("running", "done")):
        card = review.cards(path)["first"]
        assert card["status"] == status and card["done"] == count and card["total"] == 1
        review._worker(path)


def test_inline_legacy_sparse_and_forced_without_an_engine(tmp_path):
    path = tmp_path / "old.db"
    assert review.cards(path) == {} and not path.exists()
    view = redeal()
    view["bids"][0] = (0, "Vraag", None)
    view["others"] = {1: [dict(options=[], fixed={})]}
    sparse = dict(
        view, source="manual", remaining=None, contract="Vraag alleen", trump="S"
    )
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE deals(id TEXT PRIMARY KEY, game TEXT, results TEXT)")
        db.executemany(
            "INSERT INTO deals VALUES(?,?,?)",
            [
                ("broken", "{", "[]"),
                (
                    "legacy",
                    json.dumps(view),
                    json.dumps([dict(options=[], fixed={}), dict(forced=True)]),
                ),
                (
                    "manual",
                    json.dumps(dict(view, source="manual")),
                    json.dumps([{}, dict(forced=True, options=None, fixed=None)]),
                ),
                ("sparse", json.dumps(sparse), json.dumps([dict(options=[])])),
            ],
        )
    before = path.read_bytes()
    cards = review.cards(path)
    assert path.read_bytes() == before
    assert list(cards) == ["sparse", "manual", "legacy"]
    assert [(c["done"], c["total"]) for c in cards.values()] == [(1, 2), (2, 5), (1, 2)]
    assert cards["sparse"]["target"] == 5 and cards["sparse"]["trump"] == "S"
    assert not cards["sparse"]["fixed_available"] and not cards["sparse"]["all_seats"]
    assert cards["legacy"]["players"] == [] and cards["legacy"]["game_no"] is None
    with review_store.write(path) as db:
        db.executemany(
            "INSERT INTO estimates VALUES ('legacy',0,1,?, '{}')", [(0,), (1,)]
        )
    assert review.cards(path)["legacy"]["done"] == 2


def test_bot_names_and_malformed_neighbors(queue):
    path, _, _ = queue
    picks = [("A", 200, 100), ("B", 250, 120), ("C", 300, 140)]
    review.save(path, "ok", redeal(), picks)
    review.save(path, "bids", dict(redeal(), bids=[[1, "Pass"]]))
    review.save(path, "plays", dict(redeal(), records=["bogus"]))
    review.save(path, "invalid", dict(redeal(), bids={"oops": 0}))
    cards = review.cards(path)
    assert list(cards) == ["ok"]
    assert cards["ok"]["players"] == ["You", "A", "B", "C"]


def test_goals_use_compact_side_only_when_missing_and_never_rewrite_history(
    tmp_path, monkeypatch
):
    path = tmp_path / "archive.db"
    for key, side in (("alone", [0]), ("joined", [0, 1]), ("again", [1, 0])):
        review.save(path, key, dict(redeal(), contract="Vraag", side=side))
    review.save(path, "zero", dict(redeal(), contract="Miserie", target=0))
    review.save(path, "recorded", dict(redeal(), contract="Abondance", target=11))
    before = path.read_bytes()
    lookups = []
    goal = review.rules.table_goal

    def observe(game):
        lookups.append(game["contract"])
        return goal(game)

    monkeypatch.setattr(review.rules, "table_goal", observe)
    cards = review.cards(path)
    assert lookups == ["Vraag", "Vraag"]
    assert {k: c["target"] for k, c in cards.items()} == dict(
        alone=5, joined=8, again=8, zero=0, recorded=11
    )
    assert all("side" not in c and "partner" not in c for c in cards.values())
    monkeypatch.setattr(review.strategy, "_rust_core", None)
    offline = review.cards(path)
    assert offline["alone"]["target"] is offline["joined"]["target"] is None
    assert offline["zero"]["target"] == 0 and offline["recorded"]["target"] == 11
    assert path.read_bytes() == before
