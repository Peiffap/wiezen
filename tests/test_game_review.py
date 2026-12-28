"""Use in-memory game records only, without reading the personal history."""

import json

import pytest
from streamlit.testing.v1 import AppTest

import game_review
import practice_review
import rules
import strategy


def game():
    return {
        "players": ["You", "A | B", "Left", "Dealer"],
        "game_no": 8,
        "dealer": 3,
        "turned_card": "S2",
        "hand": list(rules.HEARTS),
        "bids": [
            {"seat": 0, "action": "Vraag"},
            {"seat": 1, "action": "Piccolo"},
            {"seat": 2, "action": "Pass"},
            {"seat": 3, "action": "Pass"},
            {"seat": 0, "action": "Solo", "trump": None},
            {"seat": 1, "action": "Pass"},
            {"seat": 2, "action": "Pass"},
            {"seat": 3, "action": "Pass"},
        ],
        "contract": "Solo",
        "trump": None,
        "declarer": 0,
        "opening_leader": 0,
        "played_records": [
            [p, suit + rank] for rank in rules.RANKS for p, suit in enumerate("HCDS")
        ],
        "tricks_won": [13, 0, 0, 0],
        "score_changes": [75, -25, -25, -25],
    }


@pytest.fixture
def simulations(monkeypatch):
    seen = []

    def auction(hand, **kwargs):
        seen.append((hand, kwargs))
        return [
            dict(
                action="Solo",
                trump=None,
                expected_score=10,
                success_probability=0.55,
                stands_probability=0.8,
                contract_probability=0.7,
                contract_expected_score=25,
            ),
            dict(action="Solo", trump="D", expected_score=8),
            dict(action="Vraag", expected_score=3),
        ]

    def play(record, time_budget_per_move, seed, progress):
        seen.append((record["hand"], time_budget_per_move))
        progress(13, 13)
        return [
            dict(
                trick_number=1,
                chosen_card="H2",
                recommendations=[
                    dict(
                        card="H2",
                        expected_score=3,
                        expected_value=1,
                        positive_probability=0.52,
                    ),
                    dict(
                        card="H3",
                        expected_score=9,
                        expected_value=3,
                        positive_probability=0.56,
                    ),
                ],
                hindsight_ranking=[
                    dict(card="H2", score=75, utility=25, tricks_won=[13, 0, 0, 0])
                ],
            )
        ]

    monkeypatch.setattr(strategy, "require_native", lambda: None)
    monkeypatch.setattr(strategy, "auction_tree_advice", auction)
    monkeypatch.setattr(strategy, "analyse_recorded_game", play)
    return seen


def test_review_each_bid_without_future_information(simulations):
    original = game()
    progress = []
    new = game_review.deep_review(
        original, 120, 30, lambda *args: progress.append(args)
    )
    assert "posthoc_analysis" not in original
    assert [entry["bid_index"] for entry in new["posthoc_auction"]] == [0, 4]
    assert [kw["bids"] for _, kw in simulations[:-1]] == [
        [],
        [],
        original["bids"][:4],
        original["bids"][:4],
    ]
    for (_, public), (_, known) in zip(
        simulations[:4:2], simulations[1:4:2], strict=True
    ):
        assert "fixed_hands" not in public
        assert known["fixed_hands"] == {
            p: sorted(s + r for r in rules.RANKS) for p, s in enumerate(rules.SUITS)
        }
    assert all(item["hindsight_ranking"] for item in new["posthoc_auction"])
    assert all(kw["time_budget"] == 120 for _, kw in simulations[:-1])
    assert simulations[-1] == (original["hand"], 30)
    assert [p[:2] for p in progress] == [(0, 15), (1, 15), (2, 15), (15, 15)]


def test_troel_partner_stays_anonymous(simulations):
    record = dict(
        game(),
        declaration=["Troel", 2, 0],
        contract="Troel",
        partner=0,
        declarer=2,
        bids=[dict(seat=0, action="Pass")],
    )
    game_review.deep_review(record, 1, 1, lambda *_: None)
    _, kwargs = simulations[0]
    assert kwargs["troel_overcall"]
    assert kwargs["base_contract"] == "Troel"
    assert kwargs["base_declarer"] == 2
    assert kwargs["base_partner"] is None


def test_pre_exchange_hand_and_vraag_decision(simulations):
    record = game()
    record.update(
        contract="Miserie",
        exchange=["S2", "H2", 0],
        pre_exchange_hand=record["hand"],
        hand=["S2" if c == "H2" else c for c in record["hand"]],
    )
    record["played_records"][0][1], record["played_records"][3][1] = "S2", "H2"
    game_review.deep_review(record, 1, 1, lambda *_: None)
    assert simulations[0][0] == record["pre_exchange_hand"]
    fixed = simulations[1][1]["fixed_hands"]
    assert fixed[0] == sorted(record["pre_exchange_hand"])
    assert "S2" in fixed[3] and "H2" not in fixed[3]
    assert simulations[-1][0] == record["hand"]
    assert "exchange" not in simulations[0][1]
    record = game()
    record["contract"] = "Vraag alleen"
    record["bids"] = [dict(seat=i, action="Pass" if i else "Vraag") for i in range(4)]
    new = game_review.deep_review(record, 1, 1, lambda *_: None)
    assert simulations[-2][1]["phase"] == "ask_alone"
    assert simulations[-2][1]["bids"] == record["bids"]
    assert new["posthoc_auction"][-1]["bid_index"] == 4


def test_exports_include_context_personal_points_and_separate_hindsight(simulations):
    reviewed = game_review.deep_review(game(), 1, 1, lambda *_: None)
    portable = json.loads(game_review.export_json(reviewed))
    assert portable.pop("review_guide") == game_review.GUIDE
    assert portable.pop("follow_up_prompt") == game_review.PROMPT
    assert portable.pop("table_rules") == game_review.TABLE_RULES
    assert "Success scores +75 and failure scores -75" in portable.pop(
        "contract_scoring"
    )
    assert portable == reviewed
    report = game_review.export_markdown(reviewed)
    assert "A \\| B" in report
    assert "Turned card S2" in report
    assert "Solo (no trump)" in report
    assert all(card in report for card in rules.DECK)
    assert "Trick 1 | H2 | H3 | 6.00 | points" in report
    assert "55.0% | 80.0% | 70.0% | +25.00" in report
    assert report.index("Deep review") < report.index("Full-deal hindsight")
    assert "H2 | +75.00" in report.split("Full-deal hindsight")[1]
    assert game_review.PROMPT in report


def test_timed_hindsight_uses_personal_points_and_reports_search_uncertainty():
    rows = [
        dict(
            card=card,
            expected_score=score,
            expected_value=score / 3,
            positive_probability=0.64,
            success_probability=0.36,
            samples=8,
            effective_samples=8,
            pruned_early=False,
            standard_error=1.25,
            elapsed_ms=85.211,
            tree_visits=42,
        )
        for card, score in (("H2", 3), ("H3", 9))
    ]
    reviewed = dict(
        game(),
        review_settings={"fixed_deal": True},
        posthoc_analysis=[
            dict(trick_number=1, chosen_card="H2", hindsight_ranking=rows)
        ],
    )
    report = game_review.export_markdown(reviewed)
    assert "Trick 1 | H2 | H3 | 6.00 | points" in report
    assert "H3 | +9.00 | 64.0% | 36.0%" in report
    assert "SE (points) | Elapsed (ms) | Tree visits" in report
    assert "1.250 | 85.2 | 42" in report
    assert "Tricks by seat" not in report


@pytest.mark.parametrize("manual", [True, False])
def test_downloads_use_selected_run_without_replacing_saved_advice(monkeypatch, manual):
    import practice_coach

    record = dict(game(), decision_log=[dict(trick_number=1, chosen_card="H2")])
    record["review_settings"] = {"completed_utc": "earlier"}
    view = practice_review.manual_view(record)
    if not manual:
        view["source"] = "practice"
    raw = []
    for i, turn in enumerate(practice_review.decisions(view)):
        action = (
            dict(card=turn.chosen)
            if turn.card
            else dict(action=turn.chosen.split()[0], trump=None)
        )
        raw.append(
            dict(
                rows=[dict(action, expected_score=3, tree_visits=42)],
                fixed=[dict(action, expected_score=75)],
                seed=i,
                fixed_seed=100 + i,
            )
        )
    run = dict(
        run=4, completed_utc="today", bid_seconds=28, move_seconds=7, fixed_deal=True
    )
    result = dict(actual=3, preferred=3, gap=0, best="Vraag", flag=False)
    payload = practice_coach.replay(view, [result])
    files = {}

    def collect(label, data, **kwargs):
        files[kwargs["mime"]] = data

    monkeypatch.setattr(game_review.st, "caption", lambda *_: None)
    monkeypatch.setattr(game_review.st, "columns", lambda n: [game_review.st] * n)
    monkeypatch.setattr(game_review.st, "download_button", collect)
    game_review.downloads(
        "deal", record if manual else None, view, [result], payload, run=run, raw=raw
    )
    data = json.loads(files["application/json"]())
    assert data["review_settings"] == run
    assert [b["bid_index"] for b in data["posthoc_auction"]] == [0, 4]
    assert data["posthoc_auction"][1]["advice"] == raw[1]["rows"]
    play = data["posthoc_analysis"][0]
    assert play["record_index"] == 0 and play["chosen_card"] == "H2"
    assert play["recommendations"][0]["tree_visits"] == 42
    assert play["chosen_hindsight_score"] == 75
    assert play["seed"] == 2 and play["fixed_seed"] == 102
    snapshot = data["automatic_review"] if manual else data
    assert snapshot["results"] == [result]
    report = files["text/markdown"]()
    assert "28 seconds per bid and 7 seconds per play" in report
    if manual:
        assert data["decision_log"] == record["decision_log"]
        assert "Full-deal hindsight" in report
    assert "posthoc_analysis" not in record and record["review_settings"] == {
        "completed_utc": "earlier"
    }


@pytest.mark.parametrize(
    "contract,partner,expected",
    [
        ("Vraag + meegaan", 1, "| -20 | -18 |"),
        ("Vraag alleen", None, "| +27 | +60 |"),
        ("Troela", 2, "| +10 | +24 |"),
        ("Piccolo", None, "exactly 1 trick. Success earns 5 points"),
        ("Miserie op tafel", None, "exactly 0 tricks. Success earns 14 points"),
    ],
)
def test_scoring_explanation(contract, partner, expected):
    assert expected in game_review.scoring_guide(
        dict(contract=contract, partner=partner)
    )


@pytest.mark.skipif(
    strategy._rust_core is None, reason="Native extension not installed"
)
def test_native_review_full_deal():
    record = game_review.deep_review(game(), 1.0, 0.1, lambda *_: None)
    assert len(record["posthoc_auction"]) == 2
    assert len(record["posthoc_analysis"]) == 13
    assert record["review_settings"]["fixed_deal"]
    assert all(item["hindsight_ranking"] for item in record["posthoc_auction"])
    assert all(
        "expected_score" in move["hindsight_ranking"][0]
        for move in record["posthoc_analysis"]
    )
    for row in (
        record["posthoc_auction"][0]["hindsight_ranking"][0],
        record["posthoc_analysis"][0]["hindsight_ranking"][0],
    ):
        assert {
            "positive_probability",
            "elapsed_ms",
            "tree_visits",
            "standard_error",
        } <= row.keys()
    assert "Full-deal hindsight" in game_review.export_markdown(record)
    assert len(json.loads(game_review.export_json(record))["played_records"]) == 52


def _app():
    script = """
import streamlit as st
import practice_coach
state = st.session_state
state.setdefault("game_history", GAMES)
def persist(records):
    state.game_history = records
    return True
practice_coach.render(persist)
"""
    return AppTest.from_string(script.replace("GAMES", repr([game(), game()]))).run()


def test_selected_game_only_saved_after_explicit_run(simulations):
    app = _app()
    assert not app.exception and not simulations
    assert len(app.get("download_button")) == 2
    assert "Entry 2" in app.selectbox[0].options[0]
    key = list(game_review.manual_entries([game()]))[0][0]
    app.selectbox[0].select(key).run()
    app.slider[0].set_value(118)
    app.slider[1].set_value(27)
    app.button(key="posthoc_0").click().run()
    assert app.success and not app.exception
    first, second = app.session_state["game_history"]
    assert first["review_settings"]["bid_seconds"] == 118
    assert first["review_settings"]["move_seconds"] == 27
    assert second == game()


def test_native_guard_and_failed_review_never_save(monkeypatch, simulations):
    def unavailable(*args, **kwargs):
        raise RuntimeError("Engine unavailable")

    monkeypatch.setattr(strategy, "analyse_recorded_game", unavailable)
    app = _app()
    app.button(key="posthoc_1").click().run()
    assert app.error and not app.exception
    assert app.session_state["game_history"] == [game(), game()]
    monkeypatch.setattr(strategy, "require_native", unavailable)
    app.run()
    assert [button.label for button in app.button] == ["Analyze this deal"]
    assert len(app.get("download_button")) == 2
    app.button[0].click().run()
    assert app.error and not app.exception
    assert not practice_review.HISTORY.exists()
    with pytest.raises(RuntimeError, match="Engine unavailable"):
        game_review.deep_review(game(), 1, 1, lambda *_: None)


@pytest.mark.skipif(strategy._rust_core is None, reason="Native extension required")
def test_short_deep_review_uses_only_recorded_turns():
    data = game()
    data.update(
        contract="Miserie",
        target=0,
        ended_early=True,
        bids=[dict(seat=p, action="Pass" if p else "Miserie") for p in range(4)],
        played_records=data["played_records"][:4],
        tricks_won=[1, 0, 0, 0],
        score_changes=[-21, 7, 7, 7],
    )
    updates = []
    result = game_review.deep_review(data, 1, 0.5, lambda *args: updates.append(args))
    assert updates[-1][:2] == (2, 2)
    assert len(result["posthoc_analysis"]) == 1
    assert not result["posthoc_analysis"][0]["hindsight_ranking"]
    assert not result["review_settings"]["fixed_deal"]
    assert all("hindsight_ranking" not in item for item in result["posthoc_auction"])
    report = game_review.export_markdown(result)
    assert "Full-deal hindsight is unavailable" in report
    assert "## Full-deal hindsight" not in report


def test_shared_archive_links_imports_and_only_queues_on_request(simulations):
    import hashlib

    first = practice_review.manual_view(game())
    key = (
        "import-"
        + hashlib.sha256(json.dumps([0, first], sort_keys=True).encode()).hexdigest()
    )
    practice_review.save(practice_review.HISTORY, key, first)
    app = _app()
    assert not app.exception
    saved = app.selectbox(key="review_key")
    assert len(app.selectbox) == 1 and len(saved.options) == 2
    assert saved.value == key
    assert app.button(key="posthoc_0")
    newer = next(
        k for k, index, _ in game_review.manual_entries([game(), game()]) if index == 1
    )
    saved.select(newer).run()
    assert app.button(key="posthoc_1") and not app.exception
    assert list(practice_review.summaries(practice_review.HISTORY)) == [key]
    assert not practice_review.status(practice_review.HISTORY)
    next(b for b in app.button if b.label == "Analyze this deal").click().run()
    assert not app.exception
    assert practice_review.status(practice_review.HISTORY) == {newer: "queued"}
    assert len(app.selectbox[0].options) == 2 and app.selectbox[0].value == newer
    assert app.session_state["game_history"] == [game(), game()]


def test_archive_report_separates_hindsight_and_keeps_redeal():
    import practice_coach

    view = dict(
        dealer=3,
        turned="S2",
        hand=list(rules.HEARTS),
        declaration=None,
        contract="Redeal",
        records=[],
        scores=[0] * 4,
        exchange=None,
        bids=[(p, "Pass", None) for p in range(4)],
    )
    estimate = dict(actual=1, preferred=3, gap=2, best="Vraag", flag=True)
    payload = practice_coach.replay(
        view, [dict(estimate, fixed=dict(estimate, actual=-4))]
    )
    report = game_review.archive_report(payload)
    assert "Redeal" in report and "Bid 4" in report
    player, actual = game_review.automatic_report(payload["events"]).split(
        "### Actual deal"
    )
    assert "Player view" in player and "+1.00" in player and "| Revisit |" in player
    assert "-4.00" in actual and "Revisit" not in actual
