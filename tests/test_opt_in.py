"""One library of decisions, with only explicit Play work."""

import os

import pytest
from test_review_runs import queue as queue
from test_review_storage import redeal

import practice_review as review
import review_store
import scoreboard


def test_play_save_and_navigation_never_analyze(queue, monkeypatch):
    path, launches, calls = queue
    monkeypatch.setattr(review, "HISTORY", path)
    board = scoreboard.load(path, "practice")
    for key in ["a", "b"]:
        board = review.archive_play(key, redeal(), board, [])
        review.resume(path, [])
        card = review.cards(path)[key]
        assert card["scope"] is None and card["status"] == ""
        assert card["done"] == card["total"] == 0 and "bids" not in card
        assert review.selected(path, key)["runs"] == []
    assert not calls and not launches and not review.pending(path)
    review.archive_manual(
        "manual", dict(redeal(), source="manual"), scoreboard.load(path)
    )
    review._worker(path)
    assert len(launches) == 1 and len(calls) == 8
    assert review.status(path) == {"manual": "done"}


def test_position_personal_everyone_and_back_share_exact_estimates(queue):
    path, launches, calls = queue
    review.save(path, "game", redeal())
    one = review.request_position(path, "game", 0, 0, bid_seconds=5)
    review._worker(path)
    assert len(calls) == 2
    assert review.cards(path)["game"]["scope"] == "position"
    mine = review.request_review(path, "game", 5, 2)
    review._worker(path)
    assert len(calls) == 2
    review.request_position(path, "game", 2, 0, bid_seconds=5)
    review._worker(path)
    assert len(calls) == 4
    everyone = review.request_review(path, "game", 5, 2, scope="everyone")
    assert mine != everyone
    review._worker(path)
    assert [c[0] for c in calls] == [0, 0, 2, 2, 1, 1, 3, 3]
    assert all(c[-1] == 5 for c in calls)
    full = review.selected(path, "game", include_positions=False)
    assert full["selected"] == everyone
    assert review.matching_run(full, 5, 2, scope="everyone") == everyone
    assert full["runs"][0]["done"] == full["runs"][0]["total"] == 8
    assert set(full["game"]["others"]) == {1, 2, 3}
    assert (
        review.selected(path, "game", mine, include_positions=False)["results"]
        == full["results"]
    )
    assert full["positions"][0, 0]["published"] is None
    assert full["positions"][0, 0]["saved"][0]["run"] == one
    assert review.matching_positions(full, 5, 3) == {(p, 0) for p in range(4)}
    assert not review.matching_positions(full, 6, 2)
    card = review.cards(path)["game"]
    assert card["scope"] == "everyone" and card["done"] == card["total"] == 4
    count = len(launches)
    review.request_position(path, "game", 3, 0, bid_seconds=5)
    assert not review.pending(path) and len(launches) == count
    assert review.selected(path, "game")["positions"][3, 0]["state"] == "done"
    with review_store.write(path) as db:
        assert db.execute("SELECT COUNT(*) FROM review_estimates").fetchone() == (8,)


def test_model_and_build_coverage_never_mix(queue, monkeypatch):
    path, _, calls = queue
    review.save(path, "game", redeal())
    flags = []
    evaluate = review._evaluate

    def observe(turn, *args):
        flags.append(turn.inputs.get("ordered_auction", False))
        return evaluate(turn, *args)

    monkeypatch.setattr(review, "_evaluate", observe)
    a = review.request_review(path, "game", 5, 2)
    review._worker(path)
    ordered = "ordered_outer_v2"
    b = review.request_review(path, "game", 5, 2, model=ordered)
    review._worker(path)
    assert flags == [False, False, True, True] and a != b
    assert review.selected(path, "game", a)["selected"] == a
    review.request_position(path, "game", 0, 0, bid_seconds=5, model=ordered)
    assert not review.pending(path)
    monkeypatch.setattr(review, "engine_build", lambda: "new")
    assert not review.matching_positions(
        review.selected(path, "game"), 5, 2, model=ordered
    )
    review.request_position(path, "game", 0, 0, bid_seconds=5, model=ordered)
    review._worker(path)
    assert len(calls) == 6
    with pytest.raises(ValueError):
        review.request_review(path, "game", 5, 2, model="unavailable")


def test_old_practice_queue_pauses_but_explicit_requests_resume(queue, monkeypatch):
    path, launches, calls = queue
    for key in ("auto", "explicit", "manual"):
        review.save(
            path,
            key,
            dict(redeal(), source="manual" if key == "manual" else "practice"),
        )
    with review_store.write(path) as db:
        old = review._settings(5, 2)
        old.pop("model")
        for key in ("auto", "manual", "explicit"):
            review_store.request(
                db, key, old, "personal" if key == "explicit" else "all"
            )
        db.execute("INSERT INTO review_estimates VALUES(1,0,0,0,'{\"saved\":1}')")
        db.execute("UPDATE jobs SET requested=0")
        review._claim(db, "auto", 9876)

    def dead(pid, sig):
        if pid != os.getpid():
            raise ProcessLookupError()

    monkeypatch.setattr(review.os, "kill", dead)
    review.resume(path, [])
    review._worker(path)
    assert len(launches) == 1 and len(calls) == 10
    assert [c[0] for c in calls] == [0, 0, 1, 1, 2, 2, 3, 3, 0, 0]
    assert review.status(path)["auto"].startswith("paused:")
    assert review.selected(path, "auto")["results"] == [{"saved": 1}]
    assert not review.pending(path)
