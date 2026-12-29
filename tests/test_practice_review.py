"""Private turn replay, independent checks, local history and practice navigation."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import practice_review as review
import strategy
from wiezen_core import _wiezen_core

APP = Path(__file__).resolve().parents[1] / "app.py"


def deal(**updates):
    return dict(
        dict(
            phase="Done",
            hand=strategy.DECK[:13],
            dealer=3,
            turned="C8",
            contract="Redeal",
            declaration=None,
            scores=[0] * 4,
            records=[],
            bids=[(p, "Pass", None) for p in range(4)],
            exchange=None,
            refused=[],
        ),
        **updates,
    )


def estimates(best="Vraag", gap=2):
    return [
        dict(
            name=name,
            ev=value,
            confirmed=None,
            samples=80,
            stands=None,
            positive=0.25,
            initial=None,
        )
        for name, value in [(best, gap), ("Pass", 0)]
    ]


def raw(options):
    return [
        dict(
            action=row["name"],
            expected_score=row["ev"],
            samples=row["samples"],
            positive_probability=row["positive"],
            paired_gap=options[0]["ev"] - row["ev"],
            paired_samples=row["samples"],
            paired_se=0.1,
            contender=row is options[0],
        )
        for row in options
    ]


def test_unjoined_redeal_keeps_both_turns_and_only_prior_bids():
    game = deal(bids=[(0, "Vraag", "C"), *((p, "Pass", None) for p in (1, 2, 3))])
    first, alone = review.decisions(game)
    assert first.inputs["bids"] == []
    assert first.chosen == "Vraag"
    assert alone.chosen == "Redeal" and alone.inputs["phase"] == "ask_alone"
    assert [b["seat"] for b in alone.inputs["bids"]] == [0, 1, 2, 3]
    assert "scores" not in alone.inputs


def test_reopened_join_and_play_have_different_information():
    game = deal(
        contract="Vraag + meegaan",
        side=[0, 1],
        trump="C",
        bids=[
            (0, "Pass", None),
            (1, "Vraag", "C"),
            (2, "Pass", None),
            (3, "Pass", None),
            (0, "Meegaan", None),
        ],
        hand=strategy.DECK[1:13],
        records=[(0, "H2"), (1, "C2"), (2, "S2"), (3, "D3")],
    )
    first, join, lead = review.decisions(game)
    assert not first.inputs["bids"]
    assert join.chosen == "Meegaan" and join.context == "Responding to Vraag"
    assert len(join.inputs["bids"]) == 4
    assert lead.inputs["bids"][-1]["joins"] == 1
    assert lead.inputs["declarer"] == 1 and lead.inputs["partner"] == 0
    assert lead.inputs["played_records"] == [] and "H2" in lead.inputs["hand"]
    assert lead.inputs["tricks_won"] == [0] * 4


def test_exchange_and_exposed_cards_are_restored_only_when_public():
    game = deal(
        contract="Miserie",
        side=[3],
        trump=None,
        bids=[
            (0, "Pass", None),
            (1, "Pass", None),
            (2, "Pass", None),
            (3, "Miserie", None),
            (0, "Pass", None),
            (1, "Pass", None),
            (2, "Pass", None),
        ],
        exchange=("H2", 0),
        records=[(0, "C8"), (1, "D3"), (2, "D5"), (3, "C2")],
        hand=strategy.DECK[1:13],
    )
    first, second, play = review.decisions(game)
    assert "C8" not in second.inputs["hand"] and "H2" in first.inputs["hand"]
    assert "exchange" not in first.inputs
    assert play.inputs["exchange"] == ("C8", "H2", 0) and "C8" in play.inputs["hand"]
    game.update(contract="Miserie op tafel", open={"3": ["S3", "S4"]}, exchange=None)
    game["bids"][3] = (3, "Miserie op tafel", None)
    play = list(review.decisions(game))[-1]
    assert set(play.inputs["open_hands"][3]) == {"C2", "S3", "S4"}


def test_forced_lead_has_a_forecast_but_no_error_and_keeps_bid_private(monkeypatch):
    game = deal(
        contract="Troel",
        side=[0, 1],
        trump="H",
        declaration=("Troel", 1),
        hand=strategy.DECK[:12],
        records=[(0, "HA"), (1, "C3"), (2, "D5"), (3, "S3")],
    )
    bid, lead = review.decisions(game)
    assert bid.inputs["base_declarer"] == 1 and "base_partner" not in bid.inputs
    monkeypatch.setattr(review, "_evaluate", lambda *_: raw(estimates("HA")[:1]))
    row = review.review(lead)
    assert lead.forced and row["forced"] and not row["flag"]
    assert row["gap"] == 0 and row["rows"][0]["positive_probability"] == 0.25
    assert row["verdict"] == "forced"


def test_screened_bid_compares_only_common_trials():
    a, b = raw(estimates())
    a.update(initial_score=None, confirmed=False, samples=100)
    b.update(
        initial_score=-1,
        confirmed=False,
        samples=12,
        paired_gap=0.8,
        paired_samples=12,
        pruned_early=True,
        initial_samples=8,
    )
    options = review._options([a, b])
    (turn,) = review.decisions(deal())
    result, verdict = review._grade(turn, [a, b])
    assert verdict == "recheck"
    assert result["gap"] == 0.8 and result["paired"] and not result["unresolved"]
    assert result["preferred"] == 2 and result["actual"] == 0
    assert result["paired_samples"] == 12 and result["paired_se"] == 0.1
    assert options[1]["samples"] == 12 and options[1]["pruned_early"]
    assert options[1]["initial_samples"] == 8 and not options[1]["contender"]


@pytest.mark.parametrize(
    "changes,paired",
    [
        (dict(paired_samples=0), False),
        (dict(paired_gap=None), False),
        (dict(contender=True, paired_se=0, paired_samples=2), True),
        (dict(paired_se=None), True),
    ],
)
def test_unresolved_choice_never_rechecked_or_flagged(monkeypatch, changes, paired):
    (turn,) = review.decisions(deal())
    a, b = raw(estimates())
    b.update(changes)
    trials = iter([[a, b]])
    monkeypatch.setattr(review, "_evaluate", lambda *_: next(trials))
    result = review.review(turn)
    assert result["paired"] is paired and result["unresolved"]
    assert not result["flag"] and "repeat" not in result


def test_exact_cards_and_alias_do_not_need_samples():
    rows = [
        dict(
            card=card,
            representative=rep,
            expected_score=ev,
            samples=0,
            exact=True,
            paired_gap=2 - ev,
            paired_samples=0,
            paired_se=0,
            contender=ev == 2,
        )
        for card, rep, ev in [("H5", "H5", 2), ("H7", "H5", 2), ("C3", "C3", 0)]
    ]
    for card, gap, expected in [
        ("H5", 0, "top"),
        ("H7", 0, "equivalent"),
        ("C3", 2, "recheck"),
    ]:
        result, verdict = review._grade(review.Turn("Play", card, "", {}), rows)
        assert verdict == expected
        if gap == 0:
            assert result["best"] == card
        assert result["paired"] and result["gap"] == gap
        assert not result["unresolved"]


@pytest.mark.parametrize(
    "actor,fixed,gap,flag",
    [
        (0, False, 0.5, True),
        (0, False, 0.499, False),
        (1, False, 1, False),
        (0, True, 1, False),
    ],
)
def test_confirmation_is_only_for_clear_public_personal_losses(
    monkeypatch, actor, fixed, gap, flag
):
    (turn,) = review.decisions(deal())
    turn.actor = actor
    if fixed:
        turn.inputs["fixed_hands"] = {}
    calls = []

    def evaluate(*_):
        calls.append(True)
        return raw(estimates(gap=gap))

    monkeypatch.setattr(review, "_evaluate", evaluate)
    monkeypatch.setattr(
        review,
        "_options",
        lambda _: pytest.fail("Constructed display options during grading"),
    )
    result = review.review(turn)
    assert result["flag"] is flag
    assert result["verdict"] == ("revisit" if flag else "alternative")
    assert len(calls) == (2 if flag else 1)


def test_unresolved_confirmation_blocks_flag(monkeypatch):
    (turn,) = review.decisions(deal())
    uncertain = raw(estimates())
    uncertain[1]["contender"] = True
    trials = iter([raw(estimates()), uncertain])
    monkeypatch.setattr(review, "_evaluate", lambda *_: next(trials))
    result = review.review(turn)
    assert result["repeat"]["unresolved"] and not result["flag"]
    assert result["verdict"] == "unresolved"


def test_rechecks_need_consistent_evidence(monkeypatch):
    (turn,) = review.decisions(deal())
    trials = iter(
        [
            estimates(),
            estimates("Piccolo"),
            estimates(gap=0.1),
            estimates(),
            estimates(),
        ]
    )
    monkeypatch.setattr(review, "_evaluate", lambda *_: raw(next(trials)))
    noisy, close, flag = [review.review(turn) for _ in range(3)]
    assert not noisy["flag"] and not close["flag"] and flag["flag"]
    assert flag["repeat"]["best"] == "Vraag"
    assert [r["verdict"] for r in (noisy, close, flag)] == [
        "changed",
        "alternative",
        "revisit",
    ]


def test_resume_preserves_completed_choices_and_does_not_save_unfinished_tables(
    tmp_path, monkeypatch
):
    path = tmp_path / "local.db"
    with pytest.raises(ValueError):
        review.save(path, "1", deal(phase="Auction"), [])
    assert not path.exists()
    game = deal(bids=[(0, "Vraag", "C"), *((p, "Pass", None) for p in (1, 2, 3))])
    review.save(path, "1", game, [])

    def interrupt(t):
        if t.chosen == "Redeal":
            raise RuntimeError("interrupted")
        return {"first": True}

    monkeypatch.setattr(review, "review", interrupt)
    with pytest.raises(RuntimeError):
        review.review_deal(path, "1")
    review.save(path, "1", game, [])
    monkeypatch.setattr(review, "review", lambda t: {"chosen": t.chosen})
    review.review_deal(path, "1")
    assert review.selected(path, "1")["results"] == [
        {"first": True},
        {"chosen": "Redeal"},
    ]


@pytest.mark.skipif(_wiezen_core is None, reason="Native practice table")
@pytest.mark.parametrize("destination", ["Play", "Assist"])
@pytest.mark.parametrize("poll", ["archive_poll", "review_poll"])
def test_late_review_refresh_cannot_replace_the_live_table(destination, archive, poll):
    from streamlit.testing.v1.element_tree import parse_tree_from_messages

    review.enqueue(review.HISTORY, "waiting", deal())
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    if poll == "review_poll":
        archive(app, "waiting")
        assert any("keep playing" in c.proto.body for c in app.get("html"))
    assert not app.exception
    # Capture the actual polling fragment. A normal AppTest click alone misses
    # refresh messages crossing a page switch in the frontend.
    tick = next(
        m.delta.fragment_id
        for m in app._last_run_msgs
        if m.delta.new_element.bidi_component.id.endswith(poll)
    )
    storage = app._fragment_storage
    refresh = storage.lookup(tick)
    pending = [m for m in app._last_run_msgs if m.delta.fragment_id == tick]
    app.segmented_control[0].select(destination).run()
    assert not app.exception and not app.error
    if destination == "Play":
        assert len(app.sidebar.selectbox) == 3
    else:
        assert app.text_input(key="player_name_0")

    # Even a partially delivered refresh must have a valid parent block.
    for offset in range(len(pending)):
        parse_tree_from_messages([*app._last_run_msgs, *pending[offset:]])
    assert not storage.contains(tick)
    # Simulate a callback already dispatched before Streamlit retired it.
    storage.register(tick, refresh)
    app._run(fragment_id=tick)
    assert not app.exception and app.segmented_control[0].value == destination
    assert not app.get("download_button")
    assert not any("keep playing" in c.proto.body for c in app.get("html"))
    app.segmented_control[0].select("Review").run()
    assert not app.exception
    if poll == "review_poll":
        assert any("keep playing" in c.proto.body for c in app.get("html"))
    else:
        assert archive(app)["games"][0]["key"] == "waiting"


@pytest.mark.skipif(_wiezen_core is None, reason="Native practice table")
def test_review_screen_preserves_table_and_opens_flagged_deal(
    tmp_path, monkeypatch, archive
):
    path = tmp_path / "practice.db"
    monkeypatch.setattr(review, "HISTORY", path)
    monkeypatch.setattr(review, "_evaluate", lambda *_: raw(estimates()))
    for i in range(3):
        review.save(path, str(i), deal(), [])
        review.review_deal(path, str(i))
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "practice"
    app.run()
    app.button(key="deal_practice").click().run()
    original = app.session_state["practice_match"]["table"].view()
    app.segmented_control(key="practice_page").select("Review").run()
    assert not app.exception
    import practice_coach

    key = archive(app)["games"][0]["key"]
    archive(app, key)
    saved = review.selected(path, key)
    first = practice_coach.replay(saved["game"], saved["results"])["events"][0]
    assert first["analysis"]["flag"]
    app.segmented_control(key="practice_page").select("Play").run()
    assert not app.exception
    assert app.session_state["practice_match"]["table"].view() == original


@pytest.mark.skipif(_wiezen_core is None, reason="Native practice table")
def test_finished_table_saves_once_and_opens_from_library(
    tmp_path, monkeypatch, archive
):
    path = tmp_path / "local.db"
    monkeypatch.setattr(review, "HISTORY", path)
    table = _wiezen_core.PracticeTable(0, 3, [("rust_a", 200, 500, None)] * 3)
    table.act(0, 79)
    while (v := table.view())["actor"] is not None:
        if v["actor"] == 0:
            table.act(v["version"], v["menu"][0][0])
        else:
            table.advance(v["version"])
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "practice"
    app.session_state["practice_match"] = dict(
        table=table,
        number=1,
        totals=[0] * 4,
        key="test",
        picks=[("Rust · full rollouts", 200, 500)] * 3,
    )
    app.run().run()
    assert not app.exception and len(review.cards(path)) == 1
    assert not any(b.label == "Review this deal" for b in app.button)
    app.segmented_control[0].select("Review").run()
    archive(app, next(iter(review.cards(path))))
    assert not app.exception
    assert review.status(path) == {} and not review.pending(path)
    key = app.session_state["review_key"]
    assert key in review.cards(path)
    assert len(app.get("download_button")) == 2
    next(b for b in app.button if b.label == "Back to games").click().run()
    card = archive(app)["games"][0]
    assert card["game_no"] == card["number"] == 1 and card["key"] == key
    game = review.selected(path, key)["game"]
    assert review.fixed_available(game)
    assert (
        game["bids"][0][1] == "Solo slim"
        and sum(map(len, game["remaining"].values())) + len(game["records"]) == 52
    )
    app.segmented_control(key="practice_page").select("Play").run()
    assert app.number_input(key="card_1").value == 0.2
    assert len(review.cards(path)) == 1


@pytest.mark.skipif(_wiezen_core is None, reason="Native practice table")
def test_assisted_practice_uses_live_view_and_keeps_same_table(monkeypatch):
    calls = []

    def advise(turn, *, bid_seconds, card_seconds):
        calls.append((turn.inputs, bid_seconds))
        return estimates()

    monkeypatch.setattr(review, "search", advise)
    app = AppTest.from_file(str(APP), default_timeout=45)
    app.query_params["mode"] = "practice"
    app.run()
    app.button(key="deal_practice").click().run()
    original = app.session_state["practice_match"]["table"].view()
    app.toggle(key="practice_help").set_value(True).run()
    app.slider(key="practice_bid_seconds").set_value(3).run()
    app.button(key="practice_hint").click().run()
    assert not app.exception
    assert len(calls) == 1 and calls[0][1] == 3
    key, hint = app.session_state["practice_advice"]
    assert hint["options"] == estimates() and hint["generated_utc"]
    assert hint["index"] == 0 and hint["phase"] == "auction"
    assert hint["settings"]["seconds"] == key[1] == 3
    assert sorted(original["hand"]) == calls[0][0]["hand"]
    assert "fixed_hands" not in calls[0][0] and calls[0][0]["bids"] == []
    assert app.session_state["practice_match"]["table"].view() == original
    assert "Suggested move" in app.success[0].value
    app.segmented_control(key="practice_page").select("Review").run()
    app.segmented_control(key="practice_page").select("Play").run()
    assert not app.exception and app.toggle(key="practice_help").value
    assert app.slider(key="practice_bid_seconds").value == 3
    assert len(calls) == 1 and "Suggested move" in app.success[0].value


def test_idle_archive_never_requests_native_resume(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(strategy, "_rust_core", SimpleNamespace(API_VERSION=4))
    review.save(review.HISTORY, "old", deal())
    app = AppTest.from_file(str(APP), default_timeout=45)
    app.query_params["mode"] = "practice"
    app.run()
    assert not app.exception
    assert not app.warning
    assert len(app.error) == 1 and "loaded Rust API 4" in app.error[0].value
    assert "resume" not in app.error[0].value
    assert review.status(review.HISTORY) == {}


def test_replay_rounds_follow_the_response_clock():
    import practice_coach
    import rules

    actions = [
        "Pass",
        "Vraag",
        "Meegaan",
        "Piccolo",
        "Pass",
        "Piccolo",
        "Miserie",
        "Miserie",
        "Miserie op tafel",
        "Pass",
        "Pass",
        "Pass",
    ]
    game = deal(
        contract="Miserie op tafel",
        bids=[(i % 4, action, None) for i, action in enumerate(actions)],
    )
    moves = [e for e in practice_coach._events(game) if e["kind"] == "bid"]
    assert [e["round"] for e in moves] == [
        f"Bidding {n}" for n in [1, 2, 2, 3, 3, 3, 4, 4, 5, 5, 5, 5]
    ]
    assert [e["label"] for e in moves] == [f"Bid {n + 1}" for n in range(len(actions))]
    assert [
        n
        for n, _ in rules.bidding_rounds(
            [dict(action="Abondance 9", trump=t) for t in ("H", "C")]
        )
    ] == [1, 2]
    assert [n for n, _ in rules.bidding_rounds([dict(action="Pass")] * 4)] == [1] * 4


def test_live_hint_groups_explicit_matches_only_on_the_human_turn(monkeypatch):
    def table():
        import streamlit as st

        import practice

        st.session_state.practice_play_seconds = 3
        practice.hints(st.session_state.view)

    app = AppTest.from_function(table)
    view = deal(
        phase="Play",
        actor=0,
        token="deal-1",
        contract="Piccolo",
        side=[0],
        trump=None,
        bids=[(0, "Piccolo", None), *((s, "Pass", None) for s in (1, 2, 3))],
        menu=[(i, c, None) for i, c in enumerate(strategy.DECK[:13])],
    )
    app.session_state["view"] = view
    calls = []

    def advise(*args, **kwargs):
        calls.append(kwargs)
        return [
            dict(
                card=c,
                representative=rep,
                expected_score=3,
                positive_probability=0.8,
                samples=12,
                evaluated_samples=0 if rep and c != rep else 12,
            )
            for c, rep in [("H2", "H2"), ("H3", "H2"), ("H4", None), ("H5", None)]
        ]

    monkeypatch.setattr(strategy, "recommend", advise)
    app.run()
    app.button(key="practice_hint").click().run()
    assert not app.exception
    assert "2♥ or 3♥" in app.success[0].value and "4♥" not in app.success[0].value
    assert list(app.dataframe[0].value["Card"]) == ["2♥ · 3♥", "4♥", "5♥"]
    assert not calls[0].get("exhaust_candidates") and "fixed_hands" not in calls[0]
    for updates in (dict(actor=1), dict(token="deal-2")):
        app.session_state["view"] = {**view, **updates}
        app.run()
        assert not app.exception and not app.success and not app.dataframe
    assert len(calls) == 1


def test_archive_progress_refresh_preserves_replay_and_rejects_stale_clicks(
    archive, component_click, monkeypatch
):
    for source in ("manual", "practice"):
        review.enqueue(review.HISTORY, source, deal(source=source))
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    original = archive(app)
    assert original["place"] == {}
    assert [g["status"] for g in original["games"]] == ["queued", "queued"]
    component_click(
        app,
        "wiezen_archive",
        "select",
        dict(
            token=original["token"],
            key="manual",
            search="solo",
            session="old",
            offset=27,
        ),
    )
    assert app.session_state["review_key"] == "manual"
    next(b for b in app.button if b.label == "Back to games").click().run()
    assert archive(app)["place"] == dict(
        key="manual", search="solo", session="old", offset=27
    )
    component_click(
        app, "wiezen_archive", "select", dict(token=original["token"], key="practice")
    )
    assert archive(app)["place"]["key"] == "manual" and not app.get("download_button")

    def forbidden(*args):
        pytest.fail("A progress poll loaded replay estimates")

    monkeypatch.setattr(review, "selected", forbidden)
    tick = next(
        m.delta.fragment_id
        for m in app._last_run_msgs
        if m.delta.new_element.bidi_component.id.endswith("archive_poll")
    )
    app._run(fragment_id=tick)
    assert not app.exception and not app.error
    assert archive(app)["place"]["key"] == "manual" and not app.get("download_button")
