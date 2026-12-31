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
    assert cards["second"]["total"] == 12 and cards["second"]["all_seats"]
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
    assert cards["second"]["done"] == cards["second"]["total"] == 12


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


def test_large_catalog_before_review_links(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    with review_store.write(path) as db:
        db.executescript("DROP VIEW review_values; DROP TABLE review_links;")
    assert review.cards(path) == {}
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(
            "INSERT INTO deals(id,game) VALUES(?,?)",
            ((str(i), json.dumps(redeal())) for i in range(1025)),
        )
        db.executescript("""
            INSERT INTO review_runs SELECT rowid,id,'{}','personal',1,NULL FROM deals;
            INSERT INTO review_estimates SELECT run,0,0,0,'{}' FROM review_runs;
            INSERT INTO review_estimates SELECT run,0,0,1,'{}' FROM review_runs WHERE run%2;
        """)
    connect = sqlite3.connect

    def limited(*args):
        db = connect(*args)
        db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 16)
        return db

    monkeypatch.setattr(sqlite3, "connect", limited)
    before = path.read_bytes()
    cards = review.cards(path)
    assert [c["done"] for c in cards.values()] == [1, 0] * 512 + [1]
    assert path.read_bytes() == before


def test_response_projection_is_local_to_one_catalog_read(tmp_path, monkeypatch):
    path = tmp_path / "archive.db"

    def store(key, seat, **kwargs):
        game = dict(
            redeal(),
            contract="Vraag",
            side=[seat],
            source="manual",
            turned="HCDS"[seat] + "2",
            trump="HCDS"[seat],
            dealer=seat,
            bids=[
                ((seat + i) % 4, "Vraag" if i == 4 else "Pass", None)
                for i in range(1, 8)
            ],
        )
        review.save(path, key, dict(game, **kwargs))

    store("old", 0)
    store("copy", 0)
    store("rotated", 2)
    store("joined", 0, side=[0, 1])
    store(
        "reopened",
        0,
        side=[0, 1],
        bids=[
            (1, "Pass", None),
            (2, "Pass", None),
            (3, "Pass", None),
            (0, "Vraag", None),
            (1, "Meegaan", None),
            (2, "Pass", None),
            (3, "Pass", None),
        ],
    )
    store("decline", 0, contract="Redeal", side=[], trump=None)
    store("bad", 0, bids=[(0, "Vraag", None), (1, "unknown", None)])
    store("sparse", 1, bids=[])
    store(
        "overcall",
        1,
        contract="Redeal",
        bids=[(1, "Vraag", None), (2, "Miserie", None)],
    )
    calls = []
    project = review._recorded_response

    def count(*args):
        calls.append(args)
        return project(*args)

    monkeypatch.setattr(review, "_recorded_response", count)
    for iteration in (1, 2):
        games = review.cards(path)
        assert {k: g["total"] for k, g in games.items()} == dict(
            old=8,
            copy=8,
            rotated=8,
            joined=7,
            reopened=7,
            decline=8,
            bad=2,
            sparse=0,
            overcall=2,
        )
        assert len(calls) == iteration * 7
    for key in ["reopened", "overcall", "sparse", "joined"]:
        assert review.selected(path, key)["index"].response is None
    for key, seat in [("old", 0), ("rotated", 2), ("decline", 0)]:
        snapshot = review.selected(path, key)
        assert snapshot["index"].response == (seat, 1)
        assert (
            list(review.decisions(snapshot["game"], seat))[-1].inputs["phase"]
            == "ask_alone"
        )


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
