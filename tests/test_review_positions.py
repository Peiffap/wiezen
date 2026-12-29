"""One durable bot decision at a time, beside the original review."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_auto_review import exchanged
from test_review_runs import queue as queue
from test_review_storage import redeal

import practice_review as review
import review_store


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
    assert review.history(path)["game"] == (result["game"], result["results"])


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
    assert review.history(path)["game"][0]["others"][2][0]["actual"] == 4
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
    review.request_position(path, "game", 1, 0, bid_seconds=review.OPPONENT_BID_SECONDS)
    review._worker(path)
    assert len(calls) == 3 and calls[-1][2] is not fixed
    snapshot = review.selected(path, "game")
    assert snapshot["positions"][1, 0]["done"] == 2
    row = snapshot["game"]["others"][1][0]
    assert (row["actual"], row["fixed"]["actual"]) == ((5, 23) if fixed else (23, 5))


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
