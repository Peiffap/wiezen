"""Explicit Play requests, saved versions and compatible position reuse."""

import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest
from test_app import APP, click
from test_position_ui import replay
from test_review_storage import redeal

import game_review
import practice
import practice_review as review
import review_store


def finished_play():
    table = SimpleNamespace(
        view=lambda: dict(
            redeal(),
            version=4,
            actor=None,
            won=[0] * 4,
            menu=[],
        ),
        completed_hands=lambda: redeal()["remaining"],
    )
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "practice"
    app.session_state["practice_match"] = dict(
        table=table,
        number=1,
        key="test",
        totals=[0] * 4,
        picks=[(practice.RUST_PLAYER, 250, 2000)] * 3,
    )
    return app


def test_play_library_and_assist_link_resolve_saved_numbers(archive):
    review.save(review.HISTORY, "assist", dict(redeal(), source="manual"))
    with review_store.write(review.HISTORY) as db:
        review_store.insert(db, "invalid", "{")
    app = finished_play().run()
    assert not any(b.label == "Review this deal" for b in app.button)
    app.segmented_control[0].select("Review").run()
    with (
        patch.object(review_store, "card_data", wraps=review_store.card_data) as cards,
        patch.object(
            game_review, "downloads", wraps=game_review.downloads
        ) as downloads,
    ):
        archive(app, "test-4")
        play = replay(app)
        assert play["source"] == "practice"
        app.run()
        assert replay(app)["revision"] == play["revision"]
        assert cards.call_count == 1
        app.session_state["latest_manual"] = "assist"
        app.segmented_control[0].select("Assist").run()
        click(app, "Review last deal")
        manual = replay(app)
        assert manual["source"] == "manual" and manual["revision"] > play["revision"]
        app.run()
        assert replay(app)["revision"] == manual["revision"]
        assert cards.call_count == 2
        assert [c.args[0] for c in downloads.call_args_list] == [
            "wiezen-deal-2",
            "wiezen-deal-2",
            "wiezen-deal-1",
            "wiezen-deal-1",
        ]


@pytest.mark.parametrize("scope", [None, "personal", "everyone"])
def test_finish_play_requests_only_the_chosen_scope(scope, archive):
    app = finished_play()
    app.run().run()
    assert not app.exception and not review.pending(review.HISTORY)
    if scope:
        click(app, "Review my moves" if scope == "personal" else "Review all moves")
        assert not app.error
        assert any(
            'data-review-state="requested">Review requested' in c.proto.body
            for c in app.get("html")
        )
    assert not any(b.label == "Review this deal" for b in app.button)
    app.segmented_control[0].select("Review").run()
    archive(app, "test-4")
    assert not app.error
    if scope:
        assert any(
            'data-review-state="queued">Queued' in c.proto.body for c in app.get("html")
        )
    else:
        assert any("No review requested" in c.proto.body for c in app.get("html"))
    app.segmented_control[0].select("Play").run()
    app.segmented_control[0].select("Review").run()
    snapshot = review.selected(review.HISTORY, "test-4")
    assert [r["scope"] for r in snapshot["runs"]] == ([scope] if scope else [])
    assert bool(review.pending(review.HISTORY)) == bool(scope)


def test_expand_and_switch_model_without_duplicate_work(
    monkeypatch, component_click, archive
):
    calls = []

    def evaluate(turn, seed, seconds):
        calls.append((turn.actor, seconds, turn.inputs.get("ordered_auction", False)))
        return [dict(action=turn.chosen, expected_score=seconds, samples=8)]

    monkeypatch.setattr(review, "_evaluate", evaluate)
    path = review.HISTORY
    review.save(path, "game", redeal())
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "game")

    def finish():
        with review_store.write(path) as db:
            review._claim(db, review._next(db), os.getpid())
        review._worker(path)
        app.run()
        assert not app.error and not app.exception

    def position(index):
        data = replay(app)
        assert data["events"][index]["position"]["requestable"]
        component_click(
            app, "wiezen_review", "position", dict(index=index, token=data["token"])
        )
        assert not app.error

    app.slider(key="review_bid_seconds").set_value(5).run()
    assert not calls and not review.pending(path)
    position(0)
    finish()
    assert calls == [(0, 5, False)] * 2
    assert not replay(app)["events"][0]["position"]["requestable"]
    click(app, "Review my moves")
    if review.pending(path):
        finish()
    assert len(calls) == 2
    mine = review.selected(path, "game")["selected"]
    position(1)
    finish()
    assert len(calls) == 4
    click(app, "Review all moves")
    finish()
    assert [c[0] for c in calls] == [0, 0, 1, 1, 2, 2, 3, 3]
    everyone = review.selected(path, "game")["selected"]
    assert everyone != mine
    assert all(not e["position"]["requestable"] for e in replay(app)["events"][:-1])
    app.selectbox(key="review_model").select("ordered_outer_v2").run()
    assert not review.pending(path)
    position(2)
    finish()
    assert calls[-2:] == [(2, 5, True)] * 2
    assert (
        "Auction-weighted rollouts"
        in replay(app)["events"][2]["position"]["saved_model"]
    )
    app.selectbox(key="position_history_game").select(0).run()
    assert replay(app)["events"][2]["position"]["saved_model"] == "Private rollouts"
    app.selectbox(key="saved_review_game").select(mine).run()
    assert replay(app)["events"][1]["position"]["reuse"]
    assert not review.pending(path)
    assert len(calls) == 10


def test_skipped_automatic_play_is_quiet_but_real_errors_still_warn(archive):
    path = review.HISTORY
    review.save(path, "old", redeal())
    with review_store.write(path) as db:
        db.execute(
            "INSERT INTO jobs(id,state) VALUES('old','paused: Previous automatic Play review')"
        )
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    assert not app.exception and not app.warning
    assert archive(app)["games"][0]["status"] == ""
    archive(app, "old")
    assert any("optional" in c.proto.body for c in app.get("html"))
    assert not review.pending(path)
    with review_store.write(path) as db:
        db.execute("UPDATE jobs SET state='error: Disk full'")
    app.run()
    assert any(
        'data-review-state="error"' in c.proto.body and "Disk full" in c.proto.body
        for c in app.get("html")
    )


@pytest.mark.parametrize("source", ["practice", "manual"])
def test_deeper_targets_displayed_estimate_and_keeps_history(
    archive, component_click, monkeypatch, source
):
    """Client-supplied clocks and stale clicks must never buy a larger job."""
    import strategy

    path = review.HISTORY
    monkeypatch.setattr(
        strategy.require_native(), "EXTENDED_REVIEW", True, raising=False
    )
    calls = []

    def evaluate(turn, seed, seconds):
        calls.append((turn.actor, seconds, "fixed_hands" in turn.inputs))
        if seconds > 30:
            job = review.selected(path, "game")["positions"][0, 0]
            assert job["stage"] == ("Actual deal" if calls[-1][-1] else "Player view")
            assert 0 <= job["elapsed"] < seconds
        return [dict(action=turn.chosen, expected_score=1, samples=8)]

    def grade(turn, rows):
        verdict = "unresolved" if turn.seconds < 240 else "top"
        return dict(best=turn.chosen, actual=1), verdict

    def finish():
        with review_store.write(path) as db:
            review._claim(db, review._next(db), os.getpid())
        review._worker(path)
        assert not review.pending(path)

    monkeypatch.setattr(review, "_evaluate", evaluate)
    monkeypatch.setattr(review, "_grade", grade)
    review.save(path, "game", dict(redeal(), source=source))
    original = review.request_review(path, "game", 30, 10)
    finish()
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "game")
    app.slider(key="review_bid_seconds").set_value(7).run()

    def deepen(token, field="analysis"):
        component_click(
            app,
            "wiezen_review",
            "position",
            dict(index=0, token=token, deeper=field, seconds=9999),
        )

    first = replay(app)["token"]
    for seconds in (60, 120, 240):
        data = replay(app)
        offer = data["events"][0]["position"]["deeper"]["analysis"]
        assert offer["seconds"] == seconds and offer["model"] == "rust_a"
        deepen(data["token"])
        job = replay(app)["events"][0]["position"]
        assert (job["state"], job["target"], job["total"]) == ("queued", "analysis", 1)
        assert replay(app)["events"][0]["analysis"]["seconds"] == seconds // 2
        finish()
        app.run()
        assert replay(app)["events"][0]["analysis"]["seconds"] == seconds
        deepen(first)
        assert not review.pending(path)
    event = replay(app)["events"][0]
    assert set(event["position"]["deeper"]) == {"fixed"}
    assert event["fixed"]["seconds"] == 30
    snapshot = review.selected(path, "game")
    assert snapshot["selected"] == original
    assert [r["bid_seconds"] for r in snapshot["positions"][0, 0]["saved"]] == [
        240,
        120,
        60,
    ]
    assert calls == [(0, 30, False), (0, 30, True)] + [
        (0, s, False) for s in (60, 120, 240)
    ]
    for seconds in (60, 120):
        deepen(replay(app)["token"], "fixed")
        assert replay(app)["events"][0]["position"]["target"] == "fixed"
        finish()
        app.run()
        event = replay(app)["events"][0]
        assert event["analysis"]["seconds"] == 240
        assert event["fixed"]["seconds"] == seconds
    assert calls[5:] == [(0, 60, True), (0, 120, True)]
    # Select the original 30s version and recover its 60s successor without work.
    app.selectbox(key="position_history_game").select(0).run()
    deepen(replay(app)["token"])
    assert not review.pending(path)
    assert replay(app)["events"][0]["analysis"]["seconds"] == 60
    assert len(calls) == 7
