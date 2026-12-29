"""One explicit bot request, without disturbing the live table or personal review."""

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

import game_review
import practice_review as review
import rules

APP = Path(__file__).resolve().parents[1] / "app.py"


def game():
    return dict(
        phase="Done",
        hand=[],
        dealer=3,
        turned="S2",
        declaration=None,
        contract="Solo",
        side=[0],
        trump=None,
        scores=[75, -25, -25, -25],
        exchange=None,
        refused=[],
        bids=[(p, "Pass" if p else "Solo", None) for p in range(4)],
        records=[(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)],
    )


def replay(app):
    assert not app.exception and not app.error
    return next(
        json.loads(e.proto.json)
        for e in app.get("bidi_component")
        if e.proto.component_name == "wiezen_review"
    )


def test_request_uses_seat_turn_and_clocks_and_rejects_stale_clicks(
    component_click, monkeypatch, archive
):
    review.save(review.HISTORY, "deal", game())
    calls = []

    def request(*args, **kwargs):
        calls.append((args, kwargs))
        if len(calls) == 1:
            raise ValueError("Busy")

    monkeypatch.setattr(review, "request_position", request)
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "deal")

    def click(token, index):
        component_click(
            app, "wiezen_review", "position", dict(token=token, index=index)
        )

    initial = replay(app)
    assert initial["events"][1]["position"]["seconds"] == 30
    assert initial["events"][9]["position"]["seconds"] == 10
    app.slider(key="review_bid_seconds").set_value(7).run()
    app.slider(key="review_play_seconds").set_value(2).run()
    click(initial["token"], 9)
    token = replay(app)["token"]
    for index in (-1, 56, True, "1"):
        click(token, index)
    assert not calls
    click(token, 9)
    assert "Busy" in app.error[0].value
    click(token, 9)
    assert len(calls) == 1
    click(replay(app)["token"], 9)
    assert (
        calls
        == [
            (
                (review.HISTORY, "deal", 1, 2),
                dict(bid_seconds=7, move_seconds=2, model="rust_a"),
            )
        ]
        * 2
    )
    old = replay(app)["token"]
    app.segmented_control[0].select("Play").run()
    assert not app.exception and "practice_match" not in app.session_state
    app.segmented_control[0].select("Review").run()
    click(old, 1)
    assert len(calls) == 2


def test_sparse_bot_estimates_in_replay_and_download(
    monkeypatch, component_click, archive
):
    review.save(review.HISTORY, "deal", game())
    calls = []
    monkeypatch.setattr(review, "request_position", lambda *a, **kw: calls.append(a))
    selected = review.selected
    state = "running"

    def snapshot(*a):
        result = selected(*a)
        result["game"]["others"] = {1: [{}, {}, dict(actual=8, fixed=dict(actual=-7))]}
        result["positions"] = {
            (1, 1): dict(state=state, done=1, total=2, bid_seconds=6, move_seconds=3)
        }
        return result

    monkeypatch.setattr(review, "selected", snapshot)
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "deal")

    def ticking():
        return any(
            e.proto.component_name == "wiezen_review_tick"
            for e in app.get("bidi_component")
        )

    data = replay(app)
    assert ticking()
    for i in (5,):
        assert not data["events"][i]["position"]["requestable"]
        component_click(
            app, "wiezen_review", "position", dict(token=data["token"], index=i)
        )
    assert not calls
    assert data["events"][5]["position"]["seconds"] == 3
    # Earlier estimates stay visible but have no matching saved settings.
    assert data["events"][9]["position"]["requestable"]
    assert data["events"][9]["analysis"]["actual"] == 8
    assert data["events"][9]["fixed"]["actual"] == -7
    report = game_review.automatic_report(data["events"])
    assert "+8.00" in report and "-7.00" in report and "Trick 1" not in report
    assert "individual requests" in report
    state = "error: failed"
    app.run()
    assert not ticking()
    position = replay(app)["events"][5]["position"]
    assert position["requestable"] and position["error"] == "failed"
    assert not calls


def test_deeper_uses_the_displayed_view_and_ignores_equivalent_cards():
    from practice_coach import _deeper

    options = [
        dict(representative=12),
        dict(representative=12, paired=True, contender=True),
    ]
    event = dict(
        seat=1,
        turn=4,
        analysis=dict(seconds=10, options=options, verdict="equivalent"),
        fixed=dict(seconds=10, verdict="unresolved"),
    )
    snapshot = dict(provenance={(1, 4, i): dict(model="rust_a") for i in (0, 1)})
    assert list(_deeper(event, snapshot)) == ["fixed"]
    options.append(dict(representative=1, paired=True, contender=True))
    assert _deeper(event, snapshot)["analysis"]["seconds"] == 20
    event["analysis"].update(seconds=20, options=[], verdict="changed")
    assert _deeper(event, snapshot)["analysis"]["seconds"] == 40
    event["forced"] = True
    assert not _deeper(event, snapshot)
