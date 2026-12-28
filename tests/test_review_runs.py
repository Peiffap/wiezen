"""One real SQLite queue, synthetic analyses and no background process."""

import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from test_review_storage import redeal

import practice_review as review


@pytest.fixture
def queue(tmp_path, monkeypatch):
    launches, calls = [], []

    def spawn(*args, **kwargs):
        launches.append(args)
        return SimpleNamespace(pid=os.getpid(), wait=lambda: None)

    def evaluate(turn, seed, seconds):
        calls.append((turn.actor, turn.label, "fixed_hands" in turn.inputs, seconds))
        return [
            dict(
                action=turn.chosen,
                expected_score=seconds,
                samples=8,
                positive_probability=0.25,
                effective_samples=7.5,
            )
        ]

    monkeypatch.setattr(review.subprocess, "Popen", spawn)
    monkeypatch.setattr(review, "_evaluate", evaluate)
    monkeypatch.setattr(review, "engine_build", lambda: "engine-A")
    return tmp_path / "synthetic.db", launches, calls


def test_identical_settings_share_automatic_and_personal_results(queue):
    path, launches, calls = queue
    view = redeal()
    review.enqueue(path, "deal", view)
    original = review.request_review(path, "deal", 60, 30)
    assert review.request_review(path, "deal", 60, 30) == original
    with pytest.raises(ValueError, match="already active"):
        review.request_review(path, "deal", 4, 2)
    assert len(launches) == 1
    review._worker(path)
    first = review.selected(path, "deal")
    assert len(calls) == 8
    assert first["selected"] == original == review.matching_run(first, 60, 30)
    assert first["runs"][0]["done"] == first["runs"][0]["total"] == 8
    assert first["raw"][0]["rows"][0]["effective_samples"] == 7.5
    assert first["raw"][0]["fixed"][0]["expected_score"] == 60
    assert first["results"][0]["options"][0]["ev"] == 60
    assert "rows" not in first["results"][0]
    again = review.request_review(path, "deal", 4, 2)
    assert again != original
    assert review.selected(path, "deal")["selected"] == original
    review._worker(path)
    selected = review.selected(path, "deal")
    assert selected["active"] is None
    assert selected["selected"] == again
    assert selected["game"]["others"] == first["game"]["others"]
    assert selected["results"][0]["fixed"]["actual"] == 4
    assert review.selected(path, "deal", 0)["results"] == first["results"]
    assert review.request_review(path, "deal", 60, 30) == original
    assert review.request_review(path, "deal", 4, 2) == again
    assert len(launches) == 2 and len(calls) == 10
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM review_estimates").fetchone() == (10,)
        assert not db.execute(
            "SELECT 1 FROM review_estimates WHERE json_type(result,'$.options') IS NOT NULL"
        ).fetchone()


def test_retry_stale_engine_and_atomic_personal_publication(queue, monkeypatch):
    path, launches, calls = queue
    view = dict(redeal(), source="manual")
    first = review.request_review(path, "deal", 3, 2, view=view)
    review._worker(path)
    assert review.selected(path, "deal", 0)["results"] == []
    pending = review.request_review(path, "deal", 7, 2)
    original = review._evaluate

    def fail_fixed(turn, seed, seconds):
        if "fixed_hands" in turn.inputs:
            raise RuntimeError("interruption")
        return original(turn, seed, seconds)

    monkeypatch.setattr(review, "_evaluate", fail_fixed)
    review._worker(path)
    snapshot = review.selected(path, "deal")
    assert snapshot["selected"] == first and snapshot["active"] == pending
    assert snapshot["status"].startswith("error:")
    assert snapshot["runs"][-1]["done"] == 1
    assert snapshot["results"][0]["actual"] == 3
    with pytest.raises(ValueError, match="completed review"):
        review.selected(path, "deal", pending)
    monkeypatch.setattr(review, "_evaluate", original)
    monkeypatch.setattr(review, "engine_build", lambda: "engine-B")
    assert review.matching_run(snapshot, 7, 2) is None
    review.resume(path, ["deal"])
    review._worker(path)
    assert review.selected(path, "deal")["status"].startswith("paused:")
    assert len(calls) == 3
    other = review.request_review(path, "deal", 7, 2)
    assert other != pending
    review._worker(path)
    monkeypatch.setattr(review, "engine_build", lambda: "engine-A")
    assert review.request_review(path, "deal", 7, 2) == pending
    review._worker(path)
    assert len(calls) == 6 and calls[-1] == (0, "Bid 1", True, 7)
    assert review.selected(path, "deal")["selected"] == pending
    assert len(launches) == 5


def test_personal_early_finish_and_live_clock_separation(queue, monkeypatch):
    path, _, calls = queue
    view = dict(redeal(), source="manual")
    del view["remaining"]
    run = review.request_review(path, "one", 3, 2, view=view)
    review._worker(path)
    snapshot = review.selected(path, "one")
    assert calls == [(0, "Bid 1", False, 3)]
    assert snapshot["selected"] == run
    assert "fixed" not in snapshot["raw"][0]
    assert not snapshot["runs"][0]["fixed_deal"]
    assert snapshot["runs"][0]["total"] == 1
    monkeypatch.setattr(
        review, "engine_build", lambda: pytest.fail("Archive needs no native build")
    )
    assert review.selected(path, "one") == snapshot


@pytest.mark.parametrize(
    "bid,card", [(0, 1), (121, 30), (1, 0), (120, 31), (True, 1), (5, 0.5)]
)
def test_bad_request_never_creates_archive(queue, bid, card):
    path, _, _ = queue
    with pytest.raises(ValueError):
        review.request_review(path, "bad", bid, card, view=redeal())
    assert not path.exists()
