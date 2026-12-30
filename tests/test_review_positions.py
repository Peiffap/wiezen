"""One durable bot decision at a time, beside the original review."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_auto_review import exchanged
from test_review_runs import queue as queue
from test_review_storage import redeal

import practice_review as review
import review_store
import strategy


def test_sparse_concurrent_requests_leave_original_and_personal_jobs_alone(queue):
    path, launches, calls = queue
    review.enqueue(path, "game", exchanged())

    def request(_):
        return review.request_position(
            path, "game", 1, 2, bid_seconds=6, move_seconds=2
        )

    with ThreadPoolExecutor(4) as pool:
        ids = list(pool.map(request, range(4)))
    assert len(set(ids)) == len(launches) == 1
    pending = review.selected(path, "game")
    assert pending["active"] == pending["selected"] != ids[0]
    assert pending["positions"][1, 2]["state"] == "queued"
    assert len(pending["runs"]) == 1
    review._worker(path)
    assert [c[0] for c in calls] == [1, 1] + [0] * 6
    assert [c[2:] for c in calls[:2]] == [(False, 2), (True, 2)]
    assert request(0) == ids[0] and len(launches) == 1
    personal = review.request_review(path, "game", 5, 1)
    review.request_position(path, "game", 1, 0, bid_seconds=5)
    review._worker(path)
    result = review.selected(path, "game")
    assert result["selected"] == personal
    assert result["results"][0]["actual"] == 5
    assert result["status"] == "done" and result["active"] is None
    assert len(result["runs"]) == 2
    assert result["positions"][1, 2]["done"] == 2
    bots = result["game"]["others"]
    assert bots[1][0]["actual"] == 5 and bots[1][1] == {}
    assert bots[1][2]["fixed"]["actual"] == 2
    assert bots == review.selected(path, "game", 0)["game"]["others"]


def test_interrupted_pair_resumes_only_missing_view_without_mixing_builds(
    queue, monkeypatch
):
    path, _, calls = queue
    review.save(path, "game", redeal())

    def request(seconds):
        return review.request_position(path, "game", 2, 0, bid_seconds=seconds)

    old = request(4)
    review._worker(path)

    def position():
        return review.selected(path, "game")["positions"][2, 0]

    original = review._evaluate

    def interrupt(turn, *args):
        if "fixed_hands" in turn.inputs:
            raise KeyboardInterrupt
        return original(turn, *args)

    monkeypatch.setattr(review, "_evaluate", interrupt)
    new = request(7)
    with pytest.raises(KeyboardInterrupt):
        review._worker(path)
    assert position()["published"]["run"] == old
    assert position()["done"] == 1 and review.pending(path)
    assert review.status(path) == {}
    with review_store.write(path) as db:
        db.execute("UPDATE position_jobs SET pid=998877 WHERE state='running'")

    def dead(pid, signal):
        assert pid == 998877
        raise ProcessLookupError

    with monkeypatch.context() as patch:
        patch.setattr(review.os, "kill", dead)
        patch.setattr(review, "engine_build", lambda: "engine-B")
        review.resume(path, [])
        review._worker(path)
    assert position()["state"].startswith("paused:")
    assert review.selected(path, "game")["game"]["others"][2][0]["actual"] == 4
    monkeypatch.setattr(review, "_evaluate", original)
    assert request(7) == new
    review._worker(path)
    assert [c[2:] for c in calls] == [(False, 4), (True, 4), (False, 7), (True, 7)]
    assert position()["published"]["run"] == new and not review.pending(path)
    assert request(4) == old and position()["published"]["run"] == old


def test_manual_preempts_a_position_before_automatic_work(queue, monkeypatch):
    path, launches, calls = queue
    review.save(path, "game", redeal())
    review.request_position(path, "game", 2, 0, bid_seconds=7)
    review.enqueue(path, "auto", redeal())
    original = review._evaluate

    def arrival(turn, *args):
        if not calls:
            review.enqueue(path, "manual", dict(redeal(), source="manual"))
        return original(turn, *args)

    monkeypatch.setattr(review, "_evaluate", arrival)
    review._worker(path)
    assert len(launches) == 1
    assert [c[0] for c in calls] == [2, 0, 0, 1, 1, 2, 2, 3, 3, 2, 0, 0]
    assert calls[9][2:] == (True, 7)


@pytest.mark.parametrize("fixed", [False, True])
def test_compatible_existing_bot_view_is_reused(queue, fixed):
    path, _, calls = queue
    review.enqueue(path, "game", redeal())
    review._worker(path)
    with review_store.write(path) as db:
        db.execute(
            "INSERT INTO review_estimates VALUES(1,1,0,?,?)",
            (fixed, json.dumps(dict(actual=23, options=[]))),
        )
    review.request_position(path, "game", 1, 0, bid_seconds=review.BID_SECONDS)
    review._worker(path)
    assert len(calls) == 3 and calls[-1][2] is not fixed
    snapshot = review.selected(path, "game")
    assert snapshot["positions"][1, 0]["done"] == 2
    row = snapshot["game"]["others"][1][0]
    assert (row["actual"], row["fixed"]["actual"]) == ((30, 23) if fixed else (23, 30))


def test_invalid_or_manual_positions_never_queue(queue):
    path, launches, _ = queue
    review.save(path, "game", redeal())
    review.save(path, "manual", dict(redeal(), source="manual"))
    review.save(path, "sparse", dict(redeal(), remaining=None))
    for seat, turn in [(-1, 0), (True, 0), (4, 0), (1, False), (1, -1), (1, 1)]:
        with pytest.raises(ValueError):
            review.request_position(path, "game", seat, turn)
    for key in ["manual", "sparse"]:
        with pytest.raises(ValueError):
            review.request_position(path, key, 1, 0)
    with pytest.raises(KeyError):
        review.request_position(path, "unknown", 1, 0)
    assert not launches and not review.pending(path)


@pytest.mark.parametrize("turn,other", [(0, "move_seconds"), (2, "bid_seconds")])
def test_position_identity_uses_only_the_effective_clock(queue, turn, other):
    path, launches, calls = queue
    review.save(path, "game", exchanged())

    def request(seconds):
        clocks = dict(bid_seconds=10, move_seconds=10)
        clocks[other] = seconds
        return review.request_position(path, "game", 1, turn, **clocks)

    first = request(3)
    assert request(10) == first
    review._worker(path)
    assert request(3) == request(9) == first
    assert len(launches) == 1 and [c[-1] for c in calls] == [10, 10]
    assert review.selected(path, "game")["positions"][1, turn]["published"][other] == 3


def test_review_reads_skip_unrelated_estimates(tmp_path, monkeypatch):
    """Use instruction counts so the check works across different host loads."""
    path = tmp_path / "reviews.db"
    monkeypatch.setattr(strategy, "_rust_core", None)
    game = dict(
        phase="Done",
        contract="Redeal",
        bids=[(p, "Pass", None) for p in range(4)],
        records=[],
        remaining={},
    )
    review.save(path, "game", game)
    with review_store.write(path) as db:
        # An older position used the public estimate from a previous run.
        # A newer one links directly to the checkpoint that priced its fixed view.
        db.executescript("""
            INSERT INTO review_runs VALUES
                (1,'game','{}','everyone',0,NULL),
                (2,'game','{"seat":1,"turn":0}','position',0,'saved'),
                (3,'game','{"seat":2,"turn":0}','position',0,'saved');
            INSERT INTO position_jobs(run,state,requested,prior) VALUES
                (2,'done','saved',1),(3,'done','saved',NULL);
            INSERT INTO review_estimates VALUES
                (1,1,0,0,'{"actual":10}'),(2,1,0,1,'{"actual":11}'),
                (3,2,0,0,'{"actual":20}'),(1,2,0,1,'{"actual":21}');
            INSERT INTO review_links VALUES(3,2,0,1,1);
        """)

    connect = sqlite3.connect

    def measure(fetch):
        ticks = 0

        def tick():
            nonlocal ticks
            ticks += 1

        def counted(*args, **kwargs):
            db = connect(*args, **kwargs)
            db.set_progress_handler(tick, 1)
            return db

        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", counted)
            return fetch(path), ticks

    def read():
        saved, ticks = measure(lambda path: review.selected(path, "game"))
        assert saved["game"]["others"] == {
            1: [{"actual": 10, "fixed": {"actual": 11}}],
            2: [{"actual": 20, "fixed": {"actual": 21}}],
        }
        assert {k: v["run"] for k, v in saved["provenance"].items()} == {
            (1, 0, False): 1,
            (1, 0, True): 2,
            (2, 0, False): 3,
            (2, 0, True): 1,
        }
        return ticks

    before = read()
    review.save(path, "other", game)
    with review_store.write(path) as db:
        for run in range(4, 36, 2):
            db.executemany(
                "INSERT INTO review_runs VALUES(?,'other',?,'everyone',0,'saved')",
                [(n, json.dumps({"bid_seconds": n})) for n in (run, run + 1)],
            )
        # Only the current version contributes to the catalog. Its fixed view
        # comes from a superseded run, whose other turns must stay hidden.
        db.executescript("""
            INSERT INTO review_runs VALUES (36,'other','{}','everyone',1,NULL);
            INSERT INTO review_estimates VALUES (36,0,0,0,'{}'),(4,0,0,1,'{}');
            INSERT INTO review_links VALUES (36,0,0,1,4);
        """)
    cards, baseline = measure(review.cards)
    assert cards["other"]["done"] == 1
    with review_store.write(path) as db:
        for run in range(4, 36, 2):
            db.executemany(
                "INSERT INTO review_estimates VALUES(?,?,?,?,'{}')",
                ((run, s, t, f) for s in range(4) for t in range(1, 9) for f in (0, 1)),
            )
            db.execute(
                "INSERT INTO review_links SELECT ?,seat,turn,fixed,run FROM review_estimates WHERE run=? AND turn>0",
                (run + 1, run),
            )
    after = read()
    print(
        f"SQLite instructions on selected read with 0 and 2,048 unrelated checkpoints: {before}, {after}"
    )
    assert 0 < after <= 2 * before
    updated, cost = measure(review.cards)
    print(
        f"SQLite instructions on catalog with 0 and 2,048 extra checkpoints: {baseline}, {cost}"
    )
    assert updated == cards
    assert 0 < cost <= 2 * baseline


def test_deeper_card_reuses_each_view_independently(queue):
    path, _, calls = queue
    review.save(path, "game", exchanged())

    def request(seconds, view=None):
        return review.request_position(
            path, "game", 1, 2, move_seconds=seconds, view=view
        )

    pair = request(10)
    review._worker(path)
    fixed = request(20, "fixed")
    review._worker(path)
    saved = review.selected(path, "game")
    assert saved["provenance"][1, 2, 0]["run"] == pair
    assert saved["provenance"][1, 2, 1]["run"] == fixed
    assert saved["positions"][1, 2]["done"] == saved["positions"][1, 2]["total"] == 1
    player = request(20, "analysis")
    review._worker(path)
    assert player != fixed
    assert request(20, "fixed") == fixed
    combined = request(20)
    assert combined not in (player, fixed)
    assert not review.pending(path)
    assert [c[2:] for c in calls] == [(False, 10), (True, 10), (True, 20), (False, 20)]
    saved = review.selected(path, "game")
    assert (
        saved["provenance"][1, 2, 0]["run"] == player
        and saved["provenance"][1, 2, 1]["run"] == fixed
    )
    assert saved["positions"][1, 2]["done"] == 2
