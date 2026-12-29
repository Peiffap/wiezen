"""One real SQLite queue, synthetic analyses and no background process."""

import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from test_review_storage import redeal

import practice_review as review
import strategy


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
    assert len(calls) == 2 and all(call[0] == 0 for call in calls)
    assert first["selected"] == original == review.matching_run(first, 60, 30)
    assert first["runs"][0]["done"] == first["runs"][0]["total"] == 2
    assert first["raw"][0]["rows"][0]["effective_samples"] == 7.5
    assert first["results"][0]["options"][0]["effective_samples"] == 7.5
    assert first["runs"][0]["policy"] == review.POLICY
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
    assert "others" not in selected["game"] and "others" not in first["game"]
    assert selected["results"][0]["fixed"]["actual"] == 4
    assert review.selected(path, "deal", 0)["results"] == first["results"]
    assert review.request_review(path, "deal", 60, 30) == original
    assert review.request_review(path, "deal", 4, 2) == again
    assert len(launches) == 2 and len(calls) == 4
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT COUNT(*) FROM review_estimates").fetchone() == (4,)
        assert not db.execute(
            "SELECT 1 FROM review_estimates WHERE json_type(result,'$.options') IS NOT NULL"
        ).fetchone()


def test_policy_change_never_reuses_or_finishes_a_previous_run(queue, monkeypatch):
    path, _, calls = queue
    view = redeal()
    review.save(path, "deal", view)
    old = review.request_review(path, "deal", 7, 3)
    monkeypatch.setattr(review, "POLICY", "changed-confirmation")
    review._worker(path)
    snapshot = review.selected(path, "deal")
    assert snapshot["status"].startswith("paused:") and not calls
    assert review.matching_run(snapshot, 7, 3) is None
    assert review.request_review(path, "deal", 7, 3) != old


def test_retry_stale_engine_and_atomic_personal_publication(queue, monkeypatch):
    path, launches, calls = queue
    view = dict(redeal(), source="manual")
    review.save(path, "deal", view)
    first = review.request_review(path, "deal", 3, 2)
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
    review.save(path, "one", view)
    run = review.request_review(path, "one", 3, 2)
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
        review.request_review(path, "bad", bid, card)
    assert not path.exists()


def test_interrupted_automatic_opponents_resume_after_personal_publication(
    queue, monkeypatch
):
    path, _, calls = queue
    review.enqueue(path, "deal", dict(redeal(), source="manual"))
    evaluate = review._evaluate

    def interrupt(turn, *args):
        if turn.actor == 1:
            raise RuntimeError("opponents interrupted")
        return evaluate(turn, *args)

    monkeypatch.setattr(review, "_evaluate", interrupt)
    review._worker(path)
    original = review.selected(path, "deal")
    assert original["status"].startswith("error:")
    assert len(calls) == 2
    monkeypatch.setattr(review, "_evaluate", evaluate)
    personal = review.request_review(path, "deal", 17, 6)
    review._worker(path)
    paused = review.selected(path, "deal")
    assert paused["active"] == original["selected"]
    assert paused["status"].startswith("paused:")
    assert paused["selected"] == personal
    review.resume(path, ["deal"])
    review._worker(path)
    done = review.selected(path, "deal")
    assert done["selected"] == personal and done["status"] == "done"
    assert done["results"][0]["seconds"] == 17
    assert len(calls) == 10
    assert set(done["game"]["others"]) == {1, 2, 3}
    assert review.selected(path, "deal", 0)["results"] == original["results"]


def test_opening_saved_flags_never_calls_the_grader(queue, monkeypatch):
    path, _, _ = queue
    review.save(path, "old", redeal())
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""UPDATE deals SET results='[{"flag":true,"gap":0.1}]'""")
    review.request_review(path, "old", 4, 2)
    review._worker(path)
    monkeypatch.setattr(
        strategy.require_native(),
        "grade_review",
        lambda *_a, **_kw: pytest.fail("Regraded stored rows"),
    )
    before = path.read_bytes()
    assert review.selected(path, "old", 0)["results"] == [{"flag": True, "gap": 0.1}]
    row = review.selected(path, "old")["results"][0]
    assert row["verdict"] == "top" and not row["flag"]
    assert before == path.read_bytes()


def test_legacy_fixed_placeholder_survives_personal_replacement(queue):
    path, _, _ = queue
    review.save(path, "legacy", redeal())
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            """UPDATE deals SET results='[{"forced":true,"options":null,"fixed":null}]'"""
        )
    before = review.selected(path, "legacy")
    assert before["raw"] == [] and before["results"][0]["fixed"] is None
    review.request_review(path, "legacy", 15, 3)
    review._worker(path)
    latest = review.selected(path, "legacy")
    assert latest["results"][0]["fixed"]["actual"] == 15
    assert review.selected(path, "legacy", 0)["results"] == before["results"]


@pytest.mark.parametrize("sparse", [False, True])
def test_manual_play_preserves_only_recorded_bids(queue, monkeypatch, sparse):
    from test_game_review import game

    path, _, _ = queue
    record = game()
    if sparse:
        record["bids"] = [dict(seat=0, action="Solo", trump=None)]
    else:
        del record["bids"], record["turned_card"]
    view = review.manual_view(record)
    calls = []

    def evaluate(turn, seed, seconds):
        calls.append(
            (turn.card, seconds, len(turn.inputs["bids"]), "fixed_hands" in turn.inputs)
        )
        return (
            [dict(card=turn.chosen, expected_score=4, samples=1)]
            if turn.card
            else [dict(action="Solo", trump=None, expected_score=0, samples=1)]
        )

    monkeypatch.setattr(review, "_evaluate", evaluate)
    review.save(path, "log", view)
    review.request_review(path, "log", 8, 3)
    review._worker(path)
    snapshot = review.selected(path, "log")
    assert snapshot["status"] == "done"
    assert calls == ([(False, 8, 0, False), (False, 8, 0, True)] if sparse else []) + [
        (True, 3, int(sparse), fixed) for _ in range(13) for fixed in (False, True)
    ]
    assert snapshot["runs"][0]["total"] == len(calls)
    assert len(snapshot["raw"]) == 13 + int(sparse)


def test_live_and_saved_choices_use_the_reference_policy(monkeypatch):
    from test_auto_review import solo

    calls = []

    def bid(**kw):
        assert not kw.get("exhaust_candidates")
        calls.append((kw["focus"], "fixed_hands" in kw))
        return [dict(action="Pass", expected_score=0, samples=3)]

    monkeypatch.setattr(strategy, "auction_tree_advice", bid)
    view = redeal()
    (turn,) = review.decisions(view)
    review.review(turn)
    review.review(review._fixed_turn(view, turn))
    live = review.live_turn(dict(view, phase="Auction", actor=0, bids=[]))
    review.search(live)
    assert calls == [("Pass", False), ("Pass", True), (None, False)]

    def card(**kw):
        assert not kw.get("exhaust_candidates")
        calls.append((kw["focus"], "fixed_hands" in kw))
        return [dict(card="H2", expected_score=0, samples=3)]

    monkeypatch.setattr(strategy, "recommend", card)

    game = review.manual_view(solo())
    bid_turn, lead, *_ = review.decisions(game)
    review.search(bid_turn)
    review.review(lead)
    review.review(review._fixed_turn(game, lead))
    assert calls[3:] == [("Solo NT", False), ("H2", False), ("H2", True)]


@pytest.mark.skipif(strategy._rust_core is None, reason="Native paired review")
def test_native_focus_keeps_played_bid_and_unjoined_choice_in_both_views():
    game = redeal()
    game["bids"][0] = (0, "Vraag", "S")
    opening, alone = review.decisions(game)
    for turn in (opening, alone):
        for view in (turn, review._fixed_turn(game, turn)):
            options = review._options(review._evaluate(view, 51, 0.1))
            played = next(o for o in options if o["name"] == turn.chosen)
            assert played["paired"] and played["paired_samples"] > 0
            assert played["paired_stage"] in ("screen", "confirm")
            assert played["confirmation_samples"] is not None
            if turn is alone:
                assert {o["name"] for o in options} == {"Redeal", "Vraag alleen"}


def test_rotated_bot_declining_with_all_trumps_never_requests_confirmation():
    # The dealer owns every club. Compare the recorded Redeal against playing
    # alone without giving the player-view search the other three hands.
    passes = [(p, "Pass", None) for p in (2, 3, 0)]
    game = dict(
        redeal(), dealer=1, turned="C2", bids=[*passes, (1, "Vraag", "C"), *passes]
    )
    _, alone = review.decisions(game, 1)
    assert alone.actor == 1 and alone.chosen == "Redeal"
    for view in (alone, review._fixed_turn(game, alone)):
        rows = review._evaluate(view, 51, 0.1)
        play, decline = rows
        assert play["action"] == "Vraag alleen" and decline["action"] == "Redeal"
        result, verdict = review._grade(view, rows)
        assert result["gap"] == pytest.approx(60)
        assert result["paired"] and result["paired_samples"] == play["samples"] > 0
        assert verdict in ("alternative", "unresolved")


def test_saved_progress_counts_each_completed_perspective(queue, monkeypatch):
    from test_auto_review import solo

    path, _, _ = queue
    record = solo()
    del record["bids"]
    review.save(path, "solo", review.manual_view(record))
    review.request_review(path, "solo", 3, 1)
    done = []

    def evaluate(turn, seed, seconds):
        snapshot = review.selected(path, "solo")
        (run,) = snapshot["runs"]
        done.append(run["done"])
        assert run["total"] == 26 and not snapshot["results"]
        return [dict(card=turn.chosen, expected_score=75, samples=1)]

    monkeypatch.setattr(review, "_evaluate", evaluate)
    review._worker(path)
    assert done == list(range(26))
    result = review.selected(path, "solo")
    assert result["runs"][0]["done"] == 26
    assert len(result["raw"]) == 13


def test_dead_old_worker_leaves_partial_bot_untouched_and_finishes_human_scope(
    queue, monkeypatch
):
    path, launches, calls = queue
    review.enqueue(path, "old", redeal())
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE jobs SET pid=91234")
        db.executemany(
            "INSERT INTO review_estimates VALUES(1,?,0,?,?)",
            [(0, 0, '{"saved":1}'), (0, 1, '{"saved":2}'), (1, 0, '{"saved":3}')],
        )

    def dead(pid, signal):
        assert pid == 91234 and signal == 0
        raise ProcessLookupError

    monkeypatch.setattr(review.os, "kill", dead)
    monkeypatch.setattr(review, "engine_build", lambda: "new")
    review.resume(path, [])
    review._worker(path)
    snap = review.selected(path, "old")
    assert len(launches) == 2 and not calls
    assert snap["status"] == "done"
    (run,) = snap["runs"]
    assert run["build"] == "engine-A" and not run["all_seats"]
    assert run["done"] == run["total"] == 2
    assert snap["results"] == [dict(saved=1, fixed=dict(saved=2))]
    assert snap["game"]["others"] == {1: [dict(saved=3)]}
    assert review.cards(path)["old"]["total"] == 1
    assert review.matching_run(snap, 60, 30) is None


def test_legacy_play_jobs_pause_before_work_and_resume_only_on_request(queue):
    path, _, calls = queue
    for key in ("empty", "partial"):
        review.save(path, key, redeal())
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO jobs(id,state) SELECT id,'queued' FROM deals")
        db.execute("""UPDATE deals SET results='[{"saved":1}]' WHERE id='partial'""")
    review.resume(path, [])
    review._worker(path)
    assert not calls and not review.pending(path)
    assert all(state.startswith("paused:") for state in review.status(path).values())
    assert review.selected(path, "partial")["results"] == [{"saved": 1}]
    review.resume(path, ["empty", "partial"])
    review._worker(path)
    (run,) = review.selected(path, "empty")["runs"]
    assert run["scope"] == "all" and run["build"] == "engine-A" and run["done"] == 2
    old = review.selected(path, "partial")
    assert old["runs"] == [] and old["results"][0]["saved"] == 1
    assert len(calls) == 3 and all(seat == 0 for seat, *_ in calls)
