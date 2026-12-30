"""Reopen saved game and move estimates without scheduling analysis."""

import os

from streamlit.testing.v1 import AppTest
from test_app import APP
from test_position_ui import replay
from test_review_runs import queue as queue
from test_review_storage import redeal

import practice_review as review
import review_store
import strategy


def test_reopen_position_on_saved_version_without_recalculation(
    queue, monkeypatch, archive
):
    path, launches, calls = queue
    monkeypatch.setattr(review, "HISTORY", path)
    review.save(
        path,
        "one",
        dict(
            redeal(),
            bot_decisions=[
                dict(
                    seat=1,
                    phase="auction",
                    index=1,
                    engine="rust_a",
                    policy="paired_screen_v2",
                    chosen="Pass",
                    bid_ms=1000,
                    card_ms=250,
                    generated_ms=1000,
                    rows=[dict(action="Pass", expected_score=1.5, samples=6)],
                ),
            ],
            at_play=[
                dict(
                    actor=0,
                    phase="auction",
                    index=0,
                    model="rust_a",
                    settings=dict(seconds=6),
                    generated_utc="2026-03-01T10:00:00+00:00",
                    options=[dict(name="Pass", ev=1)],
                ),
            ],
        ),
    )

    def finish():
        with review_store.write(path) as db:
            review._claim(db, review._next(db), os.getpid())
        review._worker(path)

    old = review.request_position(path, "one", 1, 0, bid_seconds=5)
    finish()
    base = review.request_review(path, "one", 5, 2, scope="everyone")
    finish()
    new = review.request_position(
        path, "one", 1, 0, bid_seconds=7, model="ordered_outer_v2"
    )
    finish()
    before = path.read_bytes(), len(launches), len(calls)
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "one")
    first = replay(app)
    assert first["events"][0]["live"]["origin"]["clock"] == "6s"
    assert first["events"][1]["analysis_origin"]["run"] == new
    assert "Auction-weighted rollouts" in first["events"][1]["analysis_origin"]["model"]
    for version, expected in ((old, old), (new, new), (0, old), (-1, new)):
        app.selectbox(key="position_history_one").select(version).run()
        payload = replay(app)
        assert payload["revision"] == first["revision"]
        turn = payload["events"][1]
        assert turn["analysis_origin"]["run"] == turn["fixed_origin"]["run"] == expected
        assert turn["analysis_origin"]["clock"] == ("7s" if expected == new else "5s")
        assert "unavailable" not in turn["analysis_origin"]["time"]
        assert payload["events"][2]["analysis_origin"]["run"] == base
        assert turn["live"]["origin"]["model"] == "Private rollouts"
        assert turn["live"]["origin"]["policy"] == "paired_screen_v2"
        assert "live" not in payload["events"][2]
    monkeypatch.setattr(strategy, "_rust_core", None)
    app.run()
    app.selectbox(key="position_history_one").select(old).run()
    assert replay(app)["events"][1]["analysis_origin"]["run"] == old
    assert before == (path.read_bytes(), len(launches), len(calls))


def test_mixed_automatic_clocks_and_missing_legacy_time(queue, monkeypatch, archive):
    path, launches, calls = queue
    monkeypatch.setattr(review, "HISTORY", path)
    review.enqueue(
        path,
        "manual",
        dict(
            redeal(),
            source="manual",
            auction_log=[
                dict(
                    phase="auction",
                    bid_index=0,
                    advice=[dict(action="Pass", expected_score=1, samples=8)],
                )
            ],
        ),
    )
    with review_store.write(path) as db:
        review._claim(db, review._next(db), os.getpid())
    review._worker(path)
    before = path.read_bytes(), len(launches), len(calls)
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "manual")
    turns = replay(app)["events"]
    assert turns[0]["analysis_origin"]["clock"] == f"{review.BID_SECONDS}s"
    assert turns[1]["analysis_origin"]["clock"] == f"{review.OPPONENT_BID_SECONDS}s"
    assert turns[1]["fixed_origin"]["clock"] == f"{review.OPPONENT_BID_SECONDS}s"
    assert turns[0]["live"]["origin"]["model"] == "Model unavailable"
    assert turns[0]["live"]["origin"]["time"] == "Time unavailable"
    assert "live" not in turns[1]
    assert before == (path.read_bytes(), len(launches), len(calls))
