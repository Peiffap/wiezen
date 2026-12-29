"""Use in-memory game records only, without reading the personal history."""

import json

import pytest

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
            p: strategy.codec.mask([s + r for r in rules.RANKS])
            for p, s in enumerate(rules.SUITS)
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
    assert fixed[0] == strategy.codec.mask(list(rules.HEARTS))
    dealer = strategy.codec.labels(fixed[3])
    assert "S2" in dealer and "H2" not in dealer
    assert "exchange" not in opening.inputs
    view = practice_review.manual_view(game())
    view.update(
        contract="Vraag alleen",
        trump="S",
        bids=[(p, "Pass" if p else "Vraag", None) for p in range(4)],
    )
    # Seat three holds all spades, so wins and leads from trick two.
    for i in range(4, 52, 4):
        view["records"][i : i + 4] = [
            view["records"][i + 3],
            *view["records"][i : i + 3],
        ]
    raw = [dict(rows=[], seed=i) for i, _ in enumerate(practice_review.decisions(view))]
    new = game_review.personal_report(
        view, {}, raw, practice_review.DecisionIndex(view)
    )
    assert new["posthoc_auction"][-1]["phase"] == "ask_alone"
    assert new["posthoc_auction"][-1]["bid_index"] == 4


@pytest.mark.parametrize("manual", [True, False])
def test_downloads_use_selected_run_without_replacing_saved_advice(monkeypatch, manual):
    import practice_coach

    view = practice_review.manual_view(game())
    view["source"] = "manual" if manual else "practice"
    view["decision_log"] = [dict(trick_number=1, chosen_card="H2")]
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
        "deal",
        view,
        [result],
        payload,
        index=practice_review.DecisionIndex(view),
        run=run,
        raw=raw,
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
    assert data["results"] == [result] and "automatic_review" not in data
    assert data["decision_log"] == view["decision_log"]
    assert data["source"] == view["source"]
    assert "posthoc_analysis" not in view and "review_settings" not in view
    report = files["text/markdown"]()
    assert "28 seconds per bid and 7 seconds per play" in report
    assert (
        "Player view" in report and "A \\| B" in report and "Turned card S2" in report
    )


@pytest.mark.parametrize(
    "contract,partner,expected",
    [
        ("Vraag + meegaan", 1, "| -20 | -18 |"),
        ("Vraag alleen", None, "| +27 | +60 |"),
        ("Troela", 2, "| +10 | +24 |"),
        ("High-heart variant", 2, "| +10 | +24 |"),
        ("Open Miserie", None, "exactly 0 tricks. Success earns 14 points"),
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
    estimate = dict(
        actual=1,
        preferred=3,
        gap=2,
        best="Vraag",
        flag=True,
        verdict="revisit",
    )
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
