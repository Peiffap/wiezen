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


def test_repeated_bids_and_anonymous_troel_use_public_prefixes():
    record = game()
    view = practice_review.manual_view(record)
    first, second, *_ = practice_review.decisions(view)
    assert first.inputs["bids"] == []
    assert second.inputs["bids"] == [dict(b, trump=None) for b in record["bids"][:4]]
    for turn in (first, second):
        assert "fixed_hands" not in turn.inputs
        fixed = practice_review._fixed_turn(view, turn)
        assert fixed.inputs["fixed_hands"] == {
            p: sorted(s + r for r in rules.RANKS) for p, s in enumerate(rules.SUITS)
        }
    view.update(
        declaration=("Troel", 2),
        contract="Troel",
        side=[2, 0],
        bids=[(0, "Pass", None)],
    )
    opening = next(practice_review.decisions(view))
    assert opening.inputs["troel_overcall"]
    assert opening.inputs["base_contract"] == "Troel"
    assert opening.inputs["base_declarer"] == 2
    assert opening.inputs.get("base_partner") is None


def test_pre_exchange_hand_and_vraag_decision():
    view = practice_review.manual_view(game())
    view.update(
        contract="Miserie",
        exchange=("H2", 0),
        side=[3],
        bids=[(p, "Miserie" if p == 3 else "Pass", None) for p in range(4)],
    )
    view["records"][0][1], view["records"][3][1] = "S2", "H2"
    opening = next(practice_review.decisions(view))
    assert opening.inputs["hand"] == sorted(rules.HEARTS)
    fixed = practice_review._fixed_turn(view, opening).inputs["fixed_hands"]
    assert fixed[0] == sorted(rules.HEARTS)
    assert "S2" in fixed[3] and "H2" not in fixed[3]
    assert "exchange" not in opening.inputs
    view = practice_review.manual_view(game())
    view.update(
        contract="Vraag alleen",
        trump="S",
        bids=[(p, "Pass" if p else "Vraag", None) for p in range(4)],
    )
    raw = [dict(rows=[], seed=i) for i, _ in enumerate(practice_review.decisions(view))]
    new = game_review.personal_report(view, {}, raw)
    assert new["posthoc_auction"][-1]["phase"] == "ask_alone"
    assert new["posthoc_auction"][-1]["bid_index"] == 4
    alone = new["posthoc_auction"][-1]
    alone["advice"] = [dict(action="Redeal", expected_score=0)]
    record = dict(contract="Redeal", posthoc_auction=[alone])
    assert game_review._reviews(record)["Deep review"][0].chosen == "Redeal"


def test_exports_include_context_personal_points_and_separate_hindsight():
    # Saved historical outcomes must remain readable without recomputation.
    reviewed = dict(
        game(),
        posthoc_auction=[
            dict(
                bid_index=4,
                advice=[
                    dict(
                        action="Solo",
                        trump=None,
                        expected_score=10,
                        success_probability=0.55,
                        stands_probability=0.8,
                        contract_probability=0.7,
                        contract_expected_score=25,
                    )
                ],
            )
        ],
        posthoc_analysis=[
            dict(
                trick_number=1,
                chosen_card="H2",
                recommendations=[
                    dict(card="H2", expected_score=3, positive_probability=0.52),
                    dict(card="H3", expected_score=9, positive_probability=0.56),
                ],
                hindsight_ranking=[
                    dict(card="H2", score=75, utility=25, tricks_won=[13, 0, 0, 0])
                ],
            )
        ],
    )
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


@pytest.mark.skipif(strategy._rust_core is None, reason="Native extension required")
def test_native_review_full_deal(review_report):
    record = review_report(game())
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
st.session_state.setdefault("game_history", GAMES)
practice_coach.render()
"""
    return AppTest.from_string(script.replace("GAMES", repr([game(), game()]))).run()


def test_log_only_personal_request_uses_selected_deal_and_clocks(monkeypatch, archive):
    calls = []

    def request(path, key, bid, move, *, view):
        calls.append((key, bid, move, view))
        raise RuntimeError("Archive busy")

    monkeypatch.setattr(practice_review, "request_review", request)
    app = _app()
    assert not app.exception and not calls
    assert len(app.get("download_button")) == 2
    assert archive(app)["games"][0]["entry"] == 2
    key = list(game_review.manual_entries([game()]))[0][0]
    archive(app, key)
    app.slider[0].set_value(118)
    app.slider[1].set_value(27)
    next(b for b in app.button if b.label == "Start personal review").click().run()
    assert "Archive busy" in app.error[0].value
    assert calls == [(key, 118, 27, practice_review.manual_view(game()))]
    assert app.session_state["game_history"] == [game(), game()]
    assert not practice_review.HISTORY.exists()


def test_native_guard_preserves_reading_and_export(monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("Engine unavailable")

    monkeypatch.setattr(strategy, "require_native", unavailable)
    app = _app()
    assert not app.exception and not app.button
    assert any("Engine unavailable" in c.value for c in app.caption)
    assert len(app.get("download_button")) == 2


@pytest.mark.skipif(strategy._rust_core is None, reason="Native extension required")
def test_short_deep_review_uses_only_recorded_turns(review_report):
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
    result = review_report(data)
    assert len(result["posthoc_analysis"]) == 1
    assert not result["posthoc_analysis"][0]["hindsight_ranking"]
    assert not result["review_settings"]["fixed_deal"]
    assert all("hindsight_ranking" not in item for item in result["posthoc_auction"])
    report = game_review.export_markdown(result)
    assert "Full-deal hindsight is unavailable" in report
    assert "## Full-deal hindsight" not in report


def test_shared_archive_links_imports_and_only_queues_on_request(monkeypatch, archive):
    import hashlib

    first = practice_review.manual_view(game())
    key = (
        "import-"
        + hashlib.sha256(json.dumps([0, first], sort_keys=True).encode()).hexdigest()
    )
    practice_review.save(practice_review.HISTORY, key, first)
    app = _app()
    assert not app.exception
    saved = archive(app)
    assert not app.selectbox and len(saved["games"]) == 2
    assert saved["selected"] == key
    assert len(app.get("download_button")) == 2
    newer = next(
        k for k, index in game_review.manual_entries([game(), game()]) if index == 1
    )
    archive(app, newer)
    assert len(app.get("download_button")) == 2 and not app.exception
    assert list(practice_review.summaries(practice_review.HISTORY)) == [key]
    assert not practice_review.status(practice_review.HISTORY)
    next(b for b in app.button if b.label == "Analyze this deal").click().run()
    assert not app.exception
    assert practice_review.status(practice_review.HISTORY) == {newer: "queued"}
    assert len(archive(app)["games"]) == 2 and archive(app)["selected"] == newer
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


def test_adaptive_report_preserves_the_comparison_on_shared_deals():
    rows = [
        dict(action="Vraag", expected_score=6, samples=108, contender=True),
        dict(
            action="Pass",
            expected_score=2,
            samples=12,
            paired_gap=0.8,
            paired_se=0.2,
            paired_samples=12,
            contender=False,
            confirmed=False,
            initial_score=None,
            initial_samples=35,
            confirmation_samples=12,
            paired_stage="confirm",
        ),
    ]
    choice = game_review._compare("Bid 1", "Pass", rows, "bid")
    assert choice.gap == 0.8 and "12 shared" in choice.explanation
    assert "Paired SE" in choice.table and "108" in choice.table
    assert "35 initial · 12 recheck for comparison" in choice.table
    assert "only in the first round" not in choice.explanation
    rows[1].update(paired_gap=0, paired_se=0, paired_samples=2, contender=True)
    choice = game_review._compare("Bid 1", "Pass", rows, "bid")
    assert choice.gap is None and "unresolved" in choice.explanation
    assert "+0.00 · unresolved" in choice.table
    assert (
        "remain in contention"
        in game_review._compare("Bid 1", "Vraag", rows, "bid").explanation
    )
    rows[1].update(paired_gap=None, paired_samples=0)
    choice = game_review._compare("Bid 1", "Pass", rows, "bid")
    assert choice.gap is None and "Unpaired" in choice.explanation
    report = game_review.automatic_report(
        [
            dict(
                label="Bid 1",
                seat=0,
                action="Pass",
                analysis=dict(actual=2, preferred=6, gap=4, paired=False, flag=True),
            )
        ]
    )
    assert "Unpaired" in report and "| Revisit |" not in report


def test_sparse_log_validation_preserves_input_and_rejects_bad_totals():
    record = game()
    del record["bids"], record["turned_card"]
    before = json.dumps(record)
    assert game_review.replay_view(record) == practice_review.manual_view(record)
    assert json.dumps(record) == before
    with pytest.raises(ValueError, match="trick totals"):
        game_review.replay_view(dict(record, tricks_won=[12, 1, 0, 0]))
    with pytest.raises(ValueError, match="clockwise"):
        game_review.replay_view(dict(record, opening_leader=1))
    with pytest.raises(ValueError, match="anonymous"):
        game_review.replay_view(dict(record, declaration=["Troel", 1, 2]))


@pytest.mark.parametrize("early", [False, True])
def test_superseded_log_stays_separate_from_primary_downloads(
    archive, monkeypatch, early
):
    from streamlit.delta_generator import DeltaGenerator

    import game_history

    current = game()
    if early:
        assert strategy.payouts_fixed("Abondance 12", 12, [12, 0, 0, 0], 0)
        current.update(
            contract="Abondance 12",
            trump="H",
            bids=[
                dict(
                    seat=p,
                    action="Pass" if p else "Abondance 12",
                    trump=None if p else "H",
                )
                for p in range(4)
            ],
        )
    old = dict(
        current,
        bids=[],
        score_changes=[-90, 30, 30, 30],
        decision_log=[{"original": 1}],
    )
    del old["turned_card"]
    if early:
        current.update(
            played_records=current["played_records"][:48],
            remaining={p: [s + "A"] for p, s in enumerate("HCDS")},
        )
    path = practice_review.HISTORY
    practice_review.save(path, "primary", practice_review.manual_view(current))
    game_history.save_history([], [old])
    before = path.read_bytes(), game_history.HISTORY_FILE.read_bytes()
    files = {}

    def download(self, label, data, **kwargs):
        files[label] = data() if callable(data) else data

    monkeypatch.setattr(DeltaGenerator, "download_button", download)
    monkeypatch.setattr(
        game_review.st,
        "download_button",
        lambda *args, **kwargs: download(None, *args, **kwargs),
    )
    app = AppTest.from_string(
        """
import streamlit as st
import practice_coach, game_history
st.session_state.setdefault("game_history",game_history.load_history())
st.session_state.setdefault("review_key","log-0")
practice_coach.render()
""",
        default_timeout=20,
    ).run()
    assert not app.exception and not app.error
    result = archive(app)
    assert result["selected"] == "primary"
    assert [g["key"] for g in result["games"]] == ["primary"]
    assert result["games"][0]["score"] == 75
    selected = json.loads(files["Download game JSON"])
    assert selected["turned"] == "S2" and selected["scores"][0] == 75
    assert "decision_log" not in selected and "automatic_review" not in selected
    assert "-90" not in files["Download Markdown report"]
    assert json.loads(files["Download earlier log JSON"]) == old
    assert before == (path.read_bytes(), game_history.HISTORY_FILE.read_bytes())


def test_unlinked_manual_matches_require_unique_deals_and_exact_ownership():
    path = practice_review.HISTORY
    current = game()
    old = dict(current, turned_card=None)

    def matches(*history):
        return game_review.superseded_logs(
            history,
            dict(game_review.manual_entries(history)),
            practice_review.cards(path),
        )

    view = practice_review.manual_view(current)
    practice_review.save(path, "practice", dict(view, source="practice"))
    practice_review.save(
        path, "unrelated", dict(view, records=view["records"][4:] + view["records"][:4])
    )
    assert not matches(old)
    practice_review.save(path, "primary", view)
    assert matches(old) == {"log-0": "primary"}
    for change in (
        dict(dealer=1),
        dict(game_no=9),
        dict(trump="H"),
        dict(declarer=2),
        dict(players=old["players"][::-1]),
        dict(review_key="different"),
        dict(turned_card="S2"),
    ):
        assert not matches(dict(old, **change))
    assert not matches(old, old)
    assert not matches(old, dict(current, review_key="primary"))
    practice_review.save(path, "duplicate", view)
    assert not matches(old)
    prefix = view["records"][:48]
    for bad in (None, 42, [42], "HA"):
        remaining = {str(i): [s + "A"] for i, s in enumerate("HCDS")}
        remaining["0"] = bad
        assert not game_review._same_play(
            view["records"], dict(records=prefix, remaining=remaining)
        )
    assert not game_review._same_play(
        view["records"], dict(records=prefix, remaining=None)
    )
    assert not game_review._same_play(
        view["records"],
        dict(
            records=prefix, remaining={str(i): [s + "A"] for i, s in enumerate("CHDS")}
        ),
    )
