"""Saved review selection and recalculation use the same snapshot in both modes."""

import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import game_history
import game_review
import practice_coach
import practice_review as review
import review_store
import rules

APP = Path(__file__).resolve().parents[1] / "app.py"


def manual():
    return dict(
        review_key="old",
        game_no=1,
        players=["You", "B", "C", "D"],
        dealer=3,
        turned_card="S2",
        hand=rules.HEARTS,
        contract="Miserie",
        declarer=0,
        trump=None,
        bids=[dict(seat=i, action="Pass" if i else "Miserie") for i in range(4)],
        played_records=[[i, s + "2"] for i, s in enumerate("HCDS")],
        tricks_won=[1, 0, 0, 0],
        score_changes=[-21, 7, 7, 7],
        posthoc_analysis=[
            dict(
                trick_number=1,
                chosen_card="H2",
                recommendations=[dict(card="H2", expected_score=77)],
            )
        ],
        review_settings=dict(completed_utc="earlier", bid_seconds=12, move_seconds=5),
    )


def action(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


@pytest.mark.parametrize("source", ["manual", "practice"])
def test_select_resume_and_publish_personal_review(monkeypatch, source):
    record = manual()
    if source == "manual":
        game_history.save_history(
            [], [record, game_history.scoreboard_start(record["players"], 2)]
        )
    game = dict(review.manual_view(record), source=source)
    downloads, views, calls = [], [], []
    fail = False

    def evaluate(turn, seed, seconds):
        if fail and turn.card:
            raise RuntimeError("test failure")
        calls.append(seconds)
        field = "card" if turn.card else "action"
        return [{field: turn.chosen, "expected_score": seconds, "samples": 12}]

    def finish():
        with review_store.write(review.HISTORY) as db:
            review._claim(db, "old", os.getpid())
        review._worker(review.HISTORY)

    monkeypatch.setattr(review, "_evaluate", evaluate)
    monkeypatch.setattr(game_review, "downloads", lambda *a, **kw: downloads.append(kw))
    monkeypatch.setattr(practice_coach, "viewer", lambda data, key: views.append(data))
    review.enqueue(review.HISTORY, "old", game)
    finish()
    first = review.selected(review.HISTORY, "old")["selected"]
    second = review.request_review(review.HISTORY, "old", 10, 30)
    finish()
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    action(app, "Save players and continue")
    app.text_input(key="draft_hand").input("H3 H5 D10")
    app.selectbox(key="draft_dealer").select(1)
    app.segmented_control[0].select("Review").run()
    assert not app.exception
    assert (
        app.selectbox(key="saved_review_old").value == second
        and downloads[-1]["run"]["run"] == second
    )
    if source == "manual":
        assert any("77.00" in row.value for row in app.markdown)
    app.selectbox(key="saved_review_old").select(first).run()
    assert downloads[-1]["run"] is None
    app.selectbox(key="saved_review_old").select(second).run()
    action(app, "Show saved review")
    assert app.selectbox(key="saved_review_old").value == first and calls == [
        60,
        30,
        10,
        30,
    ]
    app.slider(key="review_bid_seconds").set_value(29).run()
    action(app, "Start personal review")
    assert not any(b.label == "Start personal review" for b in app.button)
    assert any("0 of 2" in c.value for c in app.caption)
    assert downloads[-1]["run"] is None
    fail = True
    finish()
    app.run()
    assert any("test failure" in w.value for w in app.warning)
    assert downloads[-1]["run"] is None
    action(app, "Resume review")
    assert any("1 of 2" in c.value for c in app.caption)
    app.segmented_control[0].select("Assist").run()
    assert app.text_input(key="draft_hand").value == "H3 H5 D10"
    assert app.selectbox(key="draft_dealer").value == 1
    assert app.session_state["game_no"] == 1 and app.session_state["scores"] == [0] * 4
    fail = False
    finish()
    app.segmented_control[0].select("Review").run()
    assert not app.exception
    selected = review.selected(review.HISTORY, "old")
    assert len(selected["runs"]) == 3
    assert app.selectbox(key="saved_review_old").value == selected["selected"]
    assert downloads[-1]["raw"] == selected["raw"]
    assert views[-1]["events"][0]["analysis"]["actual"] == 29
    assert len({(v["key"], v["revision"]) for v in views}) == 1
    assert calls == [60, 30, 10, 30, 29, 30]
    if source == "manual":
        assert (
            game_history.load_history()[0]["review_settings"]
            == record["review_settings"]
        )
