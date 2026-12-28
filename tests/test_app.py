"""Exercise the actual Streamlit transitions with an isolated game log."""

import json
from pathlib import Path
from threading import Event

import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.util import patch_config_options

import game_history
import practice
import practice_review
import rules
import strategy

APP = Path(__file__).resolve().parents[1] / "app.py"
HEARTS = " ".join(rules.HEARTS)


class Token:
    def __init__(self):
        self.stopped = Event()

    def cancel(self):
        self.stopped.set()

    def cancelled(self):
        return self.stopped.is_set()


@pytest.fixture(autouse=True)
def stub_advice(monkeypatch):
    make_token = strategy.search_cancel_token
    monkeypatch.setattr(strategy, "search_cancel_token", Token)
    monkeypatch.setattr(strategy, "require_native", lambda: None)
    monkeypatch.setattr(strategy, "recommend", lambda *args, **kwargs: [])
    return make_token


def completed(app):
    rows = app.session_state["advice_job"].future.result(timeout=15)
    app.run()
    assert not app.exception and not app.error
    return rows


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def deal(hand=HEARTS):
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    click(app, "Save players and continue")
    app.text_input[0].input(hand)
    click(app, "Save hand and turn up dealer's card")
    assert app.session_state["phase"] == "trump"
    app.text_input[0].input("C2")
    click(app, "Reveal trump and continue")
    assert app.error and app.session_state["phase"] == "trump"
    assert app.session_state["turned_card"] is None
    app.text_input[0].input("H2")
    click(app, "Reveal trump and continue")
    assert app.session_state["phase"] == "troel"
    return app


def declare(app, declaration="No Troel"):
    app.radio[0].set_value(declaration)
    click(app, next(b.label for b in app.button if b.label.endswith("declaration")))


def bid(app, action):
    app.selectbox[0].select(action).run()
    click(app, next(b.label for b in app.button if b.label.endswith("action")))


def play(app, card):
    app.text_input[0].input(card)
    click(app, "Record card")


def ordinary_auction():
    app = deal()
    for _ in range(4):
        declare(app)
    assert app.session_state["phase"] == "auction"
    return app


def test_troel_declaration_partner_and_forced_opening():
    app = deal()
    declare(app, "Troela (4 aces)")
    assert app.error and app.session_state["declarations"] == {}
    declare(app, "Troel (3 aces)")
    for _ in range(3):
        declare(app)
    assert app.session_state["phase"] == "auction"
    assert app.session_state["troel_partner"] is None
    for _ in range(4):
        assert "Solo slim" in app.selectbox[0].options
        bid(app, "Pass")
    app.selectbox[0].select(2)
    click(app, "Confirm partner")
    assert app.error and app.session_state["phase"] == "troel_partner"
    app.selectbox[0].select(0)
    click(app, "Confirm partner")
    play(app, "H2")
    assert app.error and not app.session_state["played"]
    assert app.session_state["trump"] is None
    play(app, "HA")
    assert app.session_state["played"] == ["HA"]
    assert app.session_state["trump"] == "H"
    app.button(key="undo_card").click().run()
    assert app.session_state["trump"] is None and not app.session_state["played"]
    play(app, "H2")
    assert app.error and not app.session_state["played"]
    app.button(key="redo_card").click().run()
    assert app.session_state["played"] == ["HA"] and app.session_state["trump"] == "H"


def test_bid_again_after_overcall_including_opening_passers():
    app = ordinary_auction()
    assert "Abondance 13" not in app.selectbox[0].options
    bid(app, "Vraag")
    assert "Meegaan" in app.selectbox[0].options
    bid(app, "Pass")
    bid(app, "Piccolo")
    assert any(b.label.startswith("Analyse auction") for b in app.button)
    assert {"Vraag", "Meegaan", "Abondance 9"}.isdisjoint(app.selectbox[0].options)
    bid(app, "Pass")
    assert not any(b.label.startswith("Analyse auction") for b in app.button)
    bid(app, "Piccolo")
    assert {"Pass", "Piccolo", "Abondance 10"} <= set(app.selectbox[0].options)
    bid(app, "Pass")
    assert app.session_state["miserie_players"] == [3, 1]
    assert app.session_state["target"] == 1
    assert app.session_state["phase"] == "play"


@pytest.mark.parametrize("solo", ["Solo", "Solo slim"])
def test_overcalled_troel_partner_stays_hidden_and_solo_leads(solo):
    app = deal()
    declare(app, "Troel (3 aces)")
    for _ in range(3):
        declare(app)
    bid(app, "Pass")
    app.selectbox[0].select(solo).run()
    if solo == "Solo":
        app.selectbox[1].select("No trump")
    click(app, "Record Across's action")
    if solo == "Solo":
        for _ in range(3):
            bid(app, "Pass")
    assert app.session_state["phase"] == "play"
    assert app.session_state["declaration"] == ("Troel", 1, None)
    assert app.session_state["lead"] == 2
    assert app.session_state["trump"] == ("H" if solo == "Solo slim" else None)


@pytest.mark.parametrize("decision", ["withdraw", "swap", "keep"])
def test_exchange_after_refusal_preserves_public_ownership(decision, monkeypatch):
    observed = []

    def observe(hand, *args, **kwargs):
        observed.append((hand, kwargs["exchange"], kwargs["refused"]))
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    app = ordinary_auction()
    for action in ("Miserie", "Pass", "Pass", "Miserie"):
        bid(app, action)
    assert app.session_state["phase"] == "exchange"
    app.text_input[0].input("C2")
    app.checkbox[0].check()
    click(app, "Record request")
    assert app.session_state["refused"] == [("C2", 1)]
    assert set(app.session_state["your_hand"]) == set(rules.HEARTS)
    if decision == "withdraw":
        click(app, "Dealer withdraws from Miserie")
        assert app.session_state["declarer"] == 1
        assert not app.session_state["miserie_players"]
    elif decision == "keep":
        click(app, "Keep the turned-up card")
        assert app.session_state["miserie_players"] == [1, 0]
        assert not app.session_state["exchange"]
    else:
        app.checkbox[0].uncheck()
        app.text_input[0].input("C3")
        click(app, "Record request")
        assert app.session_state["exchange"] == ("H2", "C3", 1)
        assert set(app.session_state["pre_exchange_hand"]) == set(rules.HEARTS)
        assert set(app.session_state["your_hand"]) == set(rules.HEARTS) - {"H2"} | {
            "C3"
        }
    assert app.session_state["phase"] == "play"
    assert "C2" in practice.possible_cards(app.session_state, 1)
    play(app, "D2")
    assert "C2" not in practice.possible_cards(app.session_state, 2)
    play(app, "C2")
    assert app.error and app.session_state["played"] == ["D2"]
    play(app, "D3")
    play(app, "D4")
    completed(app)
    assert observed == [
        (app.session_state["your_hand"], app.session_state["exchange"], [("C2", 1)])
    ]


@pytest.mark.parametrize("decision", ["all pass", "decline", "alone"])
def test_unjoined_vraag_and_all_pass(decision):
    app = ordinary_auction()
    bid(app, "Pass" if decision == "all pass" else "Vraag")
    for _ in range(3):
        bid(app, "Pass")
    if decision == "all pass":
        click(app, "Redeal with the next dealer")
    else:
        if decision == "alone":
            click(app, "Confirm Left plays Vraag alone")
            assert app.session_state["contract"] == "Vraag alleen"
            assert app.session_state["target"] == 5
            assert app.session_state["dealer"] == 0
            return
        click(app, "Decline Vraag and redeal with the next dealer")
    assert app.session_state["phase"] == "hand"
    assert app.session_state["dealer"] == 1
    assert app.session_state["game_no"] == 1
    assert not app.session_state["game_history"]
    assert not app.session_state["bids"]


# The two full deals rerun app.py for every card. All output is explicit, so
# skip Streamlit's rewrite of bare expressions during these long sequences.
@patch_config_options({"runner.magicEnabled": False})
def test_three_miseries_preserve_defender_and_individual_scores(monkeypatch):
    observed = []

    def observe(*args, **kwargs):
        assert len(strategy.legal_cards(args[0], args[3], args[7])) > 1
        observed.append(kwargs["miserie_players"])
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    app = ordinary_auction()
    for _ in range(3):
        bid(app, "Miserie")
    assert "Miserie" not in app.selectbox[0].options
    bid(app, "Pass")
    assert set(app.session_state["miserie_players"]) == {1, 2, 3}
    for rank in rules.RANKS:
        for suit in "CDSH":
            play(app, suit + rank)
            assert not app.error
    assert len(observed) == 12  # The last card is forced.
    assert all(set(declarers) == {1, 2, 3} for declarers in observed)
    click(app, "Apply calculated score and start next game")
    (game,) = game_history.load_history()
    assert set(game["miserie_players"]) == {1, 2, 3}
    assert game["tricks_won"] == [0, 13, 0, 0]
    assert game["utility_per_opponent"] is None
    assert game["score_changes"] == [-7, -35, 21, 21]
    assert app.session_state["scores"] == game["score_changes"]


@patch_config_options({"runner.magicEnabled": False})
def test_complete_deal_restart_and_preserve_turn_on_rejection():
    app = ordinary_auction()
    for action in ("Vraag", "Meegaan", "Pass", "Pass"):
        bid(app, action)
    play(app, "H2")
    assert app.error and not app.session_state["played_records"]
    for rank in rules.RANKS:
        for suit in "CDSH" if rank == "2" else "HCDS":
            play(app, suit + rank)
            assert not app.error
    assert app.session_state["phase"] == "score"
    click(app, "Apply calculated score and start next game")
    (game,) = game_history.load_history()
    assert game["tricks_won"] == [13, 0, 0, 0]
    assert game["turned_card"] == "H2"
    assert game["score_changes"] == [20, -20, -20, 20]
    restarted = AppTest.from_file(str(APP), default_timeout=15).run()
    assert restarted.session_state["game_no"] == 2
    assert restarted.session_state["dealer"] == 1
    assert restarted.session_state["scores"] == game["score_changes"]


def test_open_miserie_reveal_and_public_ownership(monkeypatch):
    observed = []

    def observe(*args, **kwargs):
        observed.append(kwargs["open_hands"])
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    app = ordinary_auction()
    for action in ("Pass", "Miserie op tafel", "Pass", "Pass", "Pass"):
        bid(app, action)
    assert app.session_state["phase"] == "expose"
    assert app.session_state["target"] == 0
    assert observed == []
    assert not any(b.label.startswith("Continue without") for b in app.button)
    app.text_input[0].input("H3")
    click(app, "Record exposed hands")
    assert app.error and not app.session_state["open_hands"]
    diamonds = ["D" + rank for rank in rules.RANKS]
    app.text_input[0].input(" ".join(diamonds))
    click(app, "Record exposed hands")
    assert "D3" not in practice.possible_cards(app.session_state, 1)
    play(app, "D3")
    assert app.error and len(app.session_state["played"]) == 0
    for card in ("C3", "D3", "S3"):
        play(app, card)
    completed(app)
    assert observed == [{2: sorted(set(diamonds) - {"D3"})}]


def test_open_miserie_replaces_closed_and_exposes_every_declarer():
    app = ordinary_auction()
    for action in (
        "Miserie",
        "Miserie op tafel",
        "Miserie op tafel",
        "Miserie op tafel",
    ):
        bid(app, action)
    assert "Miserie" not in app.selectbox[0].options
    assert "Miserie op tafel" not in app.selectbox[0].options
    bid(app, "Pass")
    assert app.session_state["phase"] == "expose"
    assert app.session_state["miserie_players"] == [2, 3, 0]
    assert len(app.text_input) == 2
    assert any("already recorded" in item.value for item in app.markdown)
    diamonds = ["D" + rank for rank in rules.RANKS]
    spades = ["S" + rank for rank in rules.RANKS]
    for entry in app.text_input:
        entry.input(" ".join(diamonds))
    click(app, "Record exposed hands")
    assert app.error and app.session_state["phase"] == "expose"
    app.text_input[1].input(" ".join(spades))
    click(app, "Record exposed hands")
    assert app.session_state["phase"] == "play"
    assert app.session_state["open_hands"] == {
        0: app.session_state["your_hand"],
        2: diamonds,
        3: spades,
    }


def test_game_log_renders_legacy_and_auction_advice_and_duplicate_numbers():
    game = dict(
        game_no=1,
        dealer=3,
        players=["A", "B", "C", "D"],
        contract="Vraag alleen",
        declarer=0,
        score_changes=[6, -2, -2, -2],
        hand=rules.HEARTS,
        played_records=[(i % 4, card) for i, card in enumerate(sorted(rules.DECK))],
    )
    stats = dict(success_probability=0.25, expected_tricks=4)
    legacy = dict(game, bid_advice=[dict(stats, contract="Solo", expected_value=-20)])
    current = dict(
        game,
        auction_log=[
            dict(bid_index=3, advice=[dict(stats, action="Pass", expected_score=2.5)])
        ],
    )
    game_history.save_history([], [legacy, current, None])
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert not app.exception
    app.segmented_control(key="practice_page").select("Review").run()
    assert any("+2.50" in row.value for row in app.markdown)
    assert len(app.warning) == 1
    assert len(app.get("download_button")) == 2
    app.selectbox(key="review_key").select("log-0").run()
    assert any("-20.00" in row.value for row in app.markdown)
    first, second, _ = game_history.load_history()
    assert "posthoc_analysis" not in first
    assert "posthoc_analysis" not in second
    assert game_history.leaderboard([legacy, current], ["D", "a", "B", "C"]) == [
        -4,
        12,
        -4,
        -4,
    ]


def test_unreadable_or_stale_log_is_never_overwritten():
    game_history.HISTORY_FILE.write_text("{", encoding="utf-8")
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert app.error and not app.exception
    with pytest.raises(json.JSONDecodeError):
        game_history.save_history([], [{}])
    assert game_history.HISTORY_FILE.read_text(encoding="utf-8") == "{"
    game_history.HISTORY_FILE.write_text("[{}]", encoding="utf-8")
    with pytest.raises(ValueError, match="another session"):
        game_history.save_history([], [{"game_no": 1}])
    assert game_history.load_history() == [{}]


def test_new_scoreboard_saves_seats_and_rejects_stale_reset():
    old = dict(
        game_no=12,
        players=["A", "B", "C", "D"],
        dealer=1,
        score_changes=[3, -1, -1, -1],
    )
    game_history.save_history([], [old])
    stale = AppTest.from_file(str(APP), default_timeout=15).run()
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert app.session_state["game_no"] == 13
    app.text_input(key="player_name_0").input(" b ")
    click(app, "Start new scoreboard")
    assert app.error and game_history.load_history() == [old]
    app.text_input(key="player_name_1").input("A")
    click(app, "Start new scoreboard")
    assert app.session_state["phase"] == "hand"
    saved = game_history.load_history()
    assert saved[0] == old
    for table in (app, AppTest.from_file(str(APP), default_timeout=15).run()):
        assert table.session_state["scores"] == [0] * 4
        assert table.session_state["game_no"] == 1
        assert table.session_state["players"] == ["b", "A", "C", "D"]
        assert table.session_state["dealer"] == 2
    click(stale, "Start new scoreboard")
    assert "another session" in stale.error[0].value
    assert (
        stale.session_state["game_no"] == 13
        and stale.session_state["phase"] == "players"
    )
    assert game_history.load_history() == saved


def test_reset_between_games_keeps_draft_dealer_and_distinct_reviews():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    click(app, "Save players and continue")
    keys = []
    for _ in range(2):
        app.selectbox(key="draft_dealer").select(0)
        app.text_input(key="draft_hand").input(HEARTS)
        if keys:
            click(app, "Start new scoreboard")
            assert app.session_state["scores"] == [0] * 4
            assert app.session_state["game_no"] == 1
            assert app.text_input(key="draft_hand").value == HEARTS
            assert app.selectbox(key="draft_dealer").value == 0
            assert game_history.next_table(game_history.load_history())[2] == 0
        click(app, "Save hand and turn up dealer's card")
        app.text_input[0].input("H2")
        click(app, "Reveal trump and continue")
        click(app, "Everyone says No Troel")
        for action in ("Miserie", "Pass", "Pass", "Pass"):
            bid(app, action)
        assert not any(b.label == "Start new scoreboard" for b in app.button)
        for suit in "CDSH":
            play(app, suit + "2")
        assert app.session_state["phase"] == "score"
        assert not any(b.label == "Start new scoreboard" for b in app.button)
        keys.append(app.session_state["manual_key"])
        click(app, "Apply calculated score and start next game")
        assert app.session_state["scores"] == [7, -21, 7, 7]
        assert app.session_state["game_no"] == 2
    assert keys[0] != keys[1]
    assert practice_review.status(practice_review.HISTORY) == dict.fromkeys(
        keys, "queued"
    )
    history = game_history.load_history()
    assert [(g["review_key"], g["game_no"]) for g in history if "review_key" in g] == [
        (key, 1) for key in keys
    ]
    assert game_history.leaderboard(history, [" left ", "You", "Right", "Across"]) == [
        -21,
        7,
        7,
        7,
    ]
    click(app, "Start new scoreboard")
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert app.session_state["game_no"] == 1 and app.session_state["dealer"] == 1
    assert app.session_state["scores"] == [0] * 4
    app.segmented_control[0].select("Review").run()
    assert not app.warning and not app.exception
    assert len(app.selectbox(key="review_key").options) == 2
    for key in keys:
        app.selectbox(key="review_key").select(key).run()
        assert app.selectbox(key="review_key").value == key
        assert len(app.get("download_button")) == 2 and not app.exception


def test_manual_entry_disables_analysis_without_native(monkeypatch):
    def missing():
        raise RuntimeError("Rebuild Rust")

    monkeypatch.setattr(strategy, "require_native", missing)
    monkeypatch.setattr(
        strategy, "recommend", lambda *a, **k: pytest.fail("Python analysis")
    )
    app = ordinary_auction()
    for _ in range(3):
        bid(app, "Pass")
    assert not any(b.label.startswith("Analyse auction") for b in app.button)
    bid(app, "Solo slim")
    assert app.session_state["phase"] == "play"
    assert any("Rebuild Rust" in w.value for w in app.warning)
    play(app, "HA")
    assert app.session_state["played"] == ["HA"]


def test_user_auction_search_and_unjoined_choice(monkeypatch, stub_advice):
    from wiezen_core import _wiezen_core

    if _wiezen_core is None:
        pytest.skip("Needs the Rust engine")
    monkeypatch.setattr(strategy, "require_native", lambda: _wiezen_core)
    monkeypatch.setattr(strategy, "search_cancel_token", stub_advice)
    app = ordinary_auction()
    for _ in range(3):
        bid(app, "Pass")
    app.slider(key="bid_seconds").set_value(1).run()
    click(app, "Analyse auction (1s)")
    results = completed(app)
    assert results[0]["action"] == "Solo slim"
    assert results[0]["expected_score"] == pytest.approx(90)
    assert results[0]["contract_probability"] == pytest.approx(1)
    assert len(results) > 12
    bid(app, "Vraag")
    for _ in range(3):
        assert {"Pass", "Meegaan", "Piccolo"} <= set(app.selectbox[0].options)
        bid(app, "Pass")
    click(app, "Analyse Vraag alone vs redeal (1s)")
    assert [r["action"] for r in completed(app)] == [
        "Vraag alleen",
        "Redeal",
    ]
    click(app, "Confirm You plays Vraag alone")
    assert [row["phase"] for row in app.session_state["auction_log"]] == [
        "auction",
        "ask_alone",
    ]


def test_sole_open_declarer_reuses_own_hand():
    app = ordinary_auction()
    for action in ("Pass", "Pass", "Pass", "Miserie op tafel", "Pass", "Pass", "Pass"):
        bid(app, action)
    assert app.session_state["phase"] == "play"
    assert app.session_state["open_hands"] == {0: app.session_state["your_hand"]}
    assert not any(b.label == "Record exposed hands" for b in app.button)


def test_defender_enters_all_three_open_hands_before_play(monkeypatch):
    observed = []

    def observe(*args, **kwargs):
        observed.append(kwargs["open_hands"])
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    app = ordinary_auction()
    for action in ("Miserie op tafel",) * 3 + ("Pass",):
        bid(app, action)
    assert app.session_state["phase"] == "expose"
    assert len(app.text_input) == 3
    assert not any(b.label == "Record card" for b in app.button)
    exposed = {p: [s + r for r in rules.RANKS] for p, s in enumerate("CDS", 1)}
    for p, cards in exposed.items():
        app.text_input(key=f"expose_{p}").input(" ".join(cards))
    click(app, "Record exposed hands")
    assert app.session_state["phase"] == "play"
    for card in ("C2", "D2", "S2"):
        play(app, card)
    completed(app)
    assert observed == [{p: sorted(hand[1:]) for p, hand in exposed.items()}]


def test_miserie_failure_scores_after_one_trick_and_persists():
    app = ordinary_auction()
    for action in ("Miserie", "Pass", "Pass", "Pass"):
        bid(app, action)
    for suit in "CDSH":
        play(app, suit + "2")
    assert app.session_state["phase"] == "score"
    key = app.session_state["manual_key"]
    assert app.button(key="undo_card").proto.shortcut == "left"
    assert not any(b.key == "redo_card" for b in app.button)
    assert not practice_review.history(practice_review.HISTORY)
    click(app, "Review this deal")
    assert not any(b.proto.shortcut in ("left", "right") for b in app.button)
    assert app.selectbox(key="review_key").value == key
    assert not any(b.label == "Analyze this deal" for b in app.button)
    app.segmented_control(key="practice_page").select("Assist").run()
    assert app.session_state["phase"] == "score"
    app.button(key="undo_card").click().run()
    assert not app.exception
    assert app.session_state["phase"] == "play"
    assert app.button(key="redo_card").proto.shortcut == "right"
    assert app.session_state["trick"] == [(1, "C2"), (2, "D2"), (3, "S2")]
    assert app.session_state["tricks_won"] == [0] * 4
    assert "pending_manual" not in app.session_state
    assert not practice_review.history(practice_review.HISTORY)
    app.segmented_control[0].select("Review").run()
    assert app.info
    app.segmented_control[0].select("Assist").run().run()
    assert app.session_state["played"] == ["C2", "D2", "S2"]
    play(app, "H3")
    assert app.session_state["phase"] == "score"
    assert not app.session_state["redo_cards"]
    assert not any(b.key == "redo_card" for b in app.button)
    click(app, "Apply calculated score and start next game")
    assert practice_review.status(practice_review.HISTORY) == {key: "queued"}
    view, _ = practice_review.history(practice_review.HISTORY)[key]
    assert view["source"] == "manual" and not practice_review.fixed_available(view)
    assert view["records"][-1] == [0, "H3"]
    (game,) = game_history.load_history()
    assert game["played_records"] == view["records"]
    assert game["ended_early"] and len(game["played_records"]) == 4
    assert game["score_changes"] == [7, -21, 7, 7]
    assert app.session_state["scores"] == game["score_changes"]
    assert app.text_input(key="draft_hand").value == ""
    assert app.selectbox(key="draft_dealer").value == 1
    click(app, "Review last deal")
    assert app.selectbox(key="review_key").value == key
    assert len(app.selectbox[0].options) == 1 and not any(
        b.label == "Run deep review" for b in app.button
    )
    assert len(app.get("download_button")) == 2


def test_join_still_leaves_an_opening_passer_a_chance_to_raise():
    app = ordinary_auction()
    bid(app, "Pass")
    bid(app, "Vraag")
    for action in ("Pass", "Meegaan"):
        assert app.session_state["phase"] == "auction"
        assert "Meegaan" in app.selectbox[0].options
        assert "Vraag alleen" not in app.selectbox[0].options
        assert not any("plays Vraag alone" in b.label for b in app.button)
        bid(app, action)
    assert app.session_state["phase"] == "auction"
    assert "Piccolo" in app.selectbox[0].options
    assert "Meegaan" not in app.selectbox[0].options
    bid(app, "Pass")
    assert app.session_state["phase"] == "play"
    assert app.session_state["contract"] == "Vraag + meegaan"
    assert app.session_state["target"] == 8
    assert app.session_state["declarer"] == 2
    assert app.session_state["partner"] == 0
    assert app.session_state["lead"] == 1


def test_opening_passer_can_join_after_the_other_two_refuse():
    app = ordinary_auction()
    for action in ("Pass", "Vraag", "Pass", "Pass"):
        bid(app, action)
    assert {"Pass", "Meegaan", "Piccolo"} <= set(app.selectbox[0].options)
    bid(app, "Meegaan")
    assert app.session_state["phase"] == "play"
    assert app.session_state["contract"] == "Vraag + meegaan"
    assert app.session_state["partner"] == 1


def test_manual_shortcut_and_optional_card_advice(monkeypatch):
    calls = []
    monkeypatch.setattr(strategy, "recommend", lambda *a, **k: calls.append(a) or [])
    app = deal()
    app.toggle(key="auto_cards").set_value(False).run()
    click(app, "Everyone says No Troel")
    assert app.session_state["declarations"] == dict.fromkeys(range(4), "No Troel")
    for action in ("Miserie", "Pass", "Pass", "Pass"):
        bid(app, action)
    assert set(practice.possible_cards(app.session_state, 1)) == rules.DECK - set(
        rules.HEARTS
    )
    play(app, "C2")
    assert "C2" not in practice.possible_cards(app.session_state, 2)
    play(app, "D2")
    play(app, "S2")
    assert not calls
    click(app, "Analyse cards (9s)")
    completed(app)
    assert len(calls) == 1
    assert app.session_state["played"] == ["C2", "D2", "S2"]


def test_no_troel_shortcut_validates_before_recording():
    app = deal("H2 H3 H4 H5 H6 H7 H8 H9 H10 HJ HA CA DA")
    click(app, "Everyone says No Troel")
    assert app.error and app.session_state["declarations"] == {}
    assert app.session_state["phase"] == "troel"


def test_single_selector_preserves_assist_draft_and_settings():
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    assert len(app.segmented_control) == 1 and not app.tabs
    assert app.segmented_control[0].options == ["Play", "Review", "Assist"]
    assert app.segmented_control[0].value == "Assist"
    click(app, "Save players and continue")
    app.slider(key="play_seconds").set_value(7)
    app.toggle(key="auto_cards").set_value(False)
    app.selectbox(key="draft_dealer").select(2)
    app.text_input(key="draft_hand").input("H2 H3")
    app.segmented_control[0].select("Review").run()
    assert app.info and not app.exception
    app.segmented_control[0].select("Assist").run()
    # The server can retain a value without sending it back to the browser.
    hand = app.text_input(key="draft_hand")
    assert hand.value == "H2 H3" and hand.proto.set_value
    assert app.selectbox(key="draft_dealer").value == 2
    assert app.slider(key="play_seconds").value == 7
    assert not app.toggle(key="auto_cards").value
    assert not app.exception


def test_correct_card_across_trick_boundary_and_reject_stale_click(monkeypatch):
    from types import SimpleNamespace

    app = ordinary_auction()
    for action in ("Vraag", "Meegaan", "Pass", "Pass"):
        bid(app, action)
    for card in ("C2", "D2", "S2"):
        play(app, card)
    old = {}

    def board(*, data, **kwargs):
        if not old:
            old.update(token=data["token"], action=str(strategy.DECK.index("H2")))
        return SimpleNamespace(move=old)

    monkeypatch.setattr(practice, "board", board)
    app.run()
    assert app.session_state["played"][-1] == "H2"
    assert app.session_state["tricks_won"] == [1, 0, 0, 0]
    play(app, "H3")
    for _ in range(2):
        app.button(key="undo_card").click().run()
    app.run()
    assert app.session_state["played"] == ["C2", "D2", "S2"]
    assert app.session_state["lead"] == 1
    assert app.session_state["tricks_won"] == [0] * 4
    assert app.session_state["voids"][0] == set()
    assert "advice_job" not in app.session_state
    app.button(key="undo_card").click().run()
    assert app.session_state["voids"][3] == set()
    app.button(key="redo_card").click().run()
    assert app.session_state["voids"][3] == {"C"}
    play(app, "H4")
    assert app.session_state["lead"] == 0
    assert not app.session_state["redo_cards"]
    assert app.session_state["played"] == ["C2", "D2", "S2", "H4"]


def test_correct_setup_before_bidding_retains_valid_selections():
    app = ordinary_auction()
    key = app.session_state["manual_key"]
    click(app, "Edit turned card")
    assert app.text_input(key="draft_turned").value == "H2"
    assert not app.session_state["declarations"]
    app.text_input(key="draft_turned").input("H3").run()
    click(app, "Edit hand")
    assert app.text_input(key="draft_hand").value == HEARTS
    assert app.selectbox(key="draft_dealer").value == 0
    app.text_input(key="draft_hand").input(HEARTS.replace("H4", "C4"))
    click(app, "Save hand and turn up dealer's card")
    assert app.text_input(key="draft_turned").value == "H3"
    click(app, "Reveal trump and continue")
    click(app, "Edit hand")
    app.text_input(key="draft_hand").input(HEARTS.replace("H3", "C3"))
    click(app, "Save hand and turn up dealer's card")
    assert app.text_input(key="draft_turned").value == ""
    assert app.session_state["manual_key"] == key
    assert not practice_review.history(practice_review.HISTORY)


def blocked(*args, cancel, **kwargs):
    # Return late even after cancellation. A stale completion must never
    # appear in the panel or get credited to the next recorded move.
    assert cancel.stopped.wait(25)
    return args, kwargs


def stopped(job):
    assert job.token.cancelled()
    return job.future.result(timeout=3)


def test_early_bids_refresh_navigation_and_unjoined_vraag(monkeypatch):
    monkeypatch.setattr(strategy, "auction_tree_advice", blocked)
    app = deal()
    click(app, "Everyone says No Troel")
    for _ in range(3):
        bid(app, "Pass")
    state = app.session_state
    app.toggle(key="auto_bids").set_value(True).run()
    first = state["advice_job"]
    app.run()
    assert state["advice_job"] is first and not first.future.done()
    click(app, "Refresh analysis")
    stopped(first)
    second = state["advice_job"]
    assert second.token is not first.token
    app.slider(key="bid_seconds").set_value(17).run()
    stopped(second)
    third = state["advice_job"]
    app.segmented_control[0].select("Review").run()
    stopped(third)
    assert "advice_job" not in state
    app.segmented_control[0].select("Assist").run()
    fourth = state["advice_job"]
    bid(app, "Vraag")
    _, snapshot = stopped(fourth)
    assert len(snapshot["bids"]) == 3 and snapshot["time_budget"] == 17
    for _ in range(3):
        bid(app, "Pass")
    alone = state["advice_job"]
    click(app, "Confirm You plays Vraag alone")
    assert stopped(alone)[1]["phase"] == "ask_alone"
    assert state["phase"] == "play" and not state["auction_log"]


def test_pending_card_advice_survives_invalid_entry_only(monkeypatch):
    monkeypatch.setattr(strategy, "recommend", blocked)
    app = deal()
    click(app, "Everyone says No Troel")
    for action in ("Miserie", "Pass", "Pass", "Pass"):
        bid(app, action)
    for card in ("C2", "D2", "S2"):
        play(app, card)
    state = app.session_state
    first = state["advice_job"]
    play(app, "C2")
    assert app.error and state["advice_job"] is first and not first.future.done()
    app.button(key="undo_card").click().run()
    stopped(first)
    app.button(key="redo_card").click().run()
    second = state["advice_job"]
    play(app, "H2")
    args, _ = stopped(second)
    assert args[1] == ["C2", "D2", "S2"]
    assert not state["decision_log"] and not app.error
    app.button(key="undo_card").click().run()
    click(app, "Analyse cards (9s)")
    third = state["advice_job"]
    app.button(key="redo_card").click().run()
    stopped(third)
    assert state["played"][-1] == "H2" and not state["decision_log"]


def test_refresh_drops_late_failure_and_logs_answer_before_next_tick(monkeypatch):
    finish = Event()
    rows = [
        dict(
            card="H3",
            expected_score=1,
            positive_probability=0.6,
            samples=4,
            pruned_early=False,
        )
    ]
    calls = []

    def search(*args, cancel, **kwargs):
        calls.append(cancel)
        if len(calls) == 1:
            assert cancel.stopped.wait(25)
            raise RuntimeError("superseded")
        assert finish.wait(25)
        return rows

    monkeypatch.setattr(strategy, "recommend", search)
    app = deal()
    app.toggle(key="auto_cards").set_value(False).run()
    click(app, "Everyone says No Troel")
    for action in ("Miserie", "Pass", "Pass", "Pass"):
        bid(app, action)
    for card in ("C2", "D2", "S2"):
        play(app, card)
    click(app, "Analyse cards (9s)")
    first = app.session_state["advice_job"]
    click(app, "Refresh analysis")
    with pytest.raises(RuntimeError, match="superseded"):
        stopped(first)
    app.run()
    assert not app.error
    finish.set()
    assert app.session_state["advice_job"].future.result(timeout=3) == rows
    play(app, "H2")
    assert len(calls) == 2 and not app.error
    (decision,) = app.session_state["decision_log"]
    assert decision["chosen_card"] == "H2" and decision["recommendations"] == rows
    app.button(key="undo_card").click().run()
    assert not app.session_state["decision_log"]


@pytest.mark.parametrize("practice_mode", [False, True], ids=["assist", "play"])
@pytest.mark.parametrize("samples", [0, 1, 17])
def test_interchangeable_cards_hide_only_the_single_draw(practice_mode, samples):
    def panel(rows, bot_table):
        import live_advice

        live_advice.show_cards(rows, practice=bot_table)

    values = (
        dict(ev=3, positive=1)
        if practice_mode
        else dict(expected_score=3, positive_probability=1, pruned_early=False)
    )
    rows = [
        {
            "name" if practice_mode else "card": card,
            "representative": "H3",
            "samples": samples,
            "evaluated_samples": samples if card == "H3" else 0,
            "exact": samples == 0,
            **values,
        }
        for card in ("H5", "H3")
    ]
    app = AppTest.from_function(panel, args=(rows, practice_mode)).run()
    assert not app.exception
    message = app.success[0].value
    assert "3♥ or 5♥" in message
    if samples == 1:
        assert "2 legal cards are interchangeable" in message
        assert (
            "rank between" in app.caption[0].value
            and "1 sampled deal" in app.caption[0].value
        )
        assert "points" not in message and "%" not in message
        assert not app.dataframe and not app.expander
    else:
        assert "+3.00 expected points" in message and "100.0%" in message
        table = app.dataframe[0].value
        assert list(table["Deals"]) == [samples]
        assert list(table["Gap to best"]) == ["0.00"]


@pytest.mark.parametrize("practice_mode", [False, True], ids=["assist", "play"])
def test_hint_compares_only_distinct_choices_on_shared_deals(practice_mode):
    def panel(rows, bot_table):
        import live_advice

        live_advice.show_cards(rows, practice=bot_table)

    rows = [
        dict(
            card=card,
            expected_score=score,
            positive_probability=0.5,
            pruned_early=False,
            samples=30,
            paired_gap=gap,
            paired_samples=count,
            paired_se=0.0,
            contender=True,
        )
        for card, score, gap, count in (
            ("H2", 3, 0, 30),
            ("H5", 2, 0.3, 2),
            ("C3", 1, None, 0),
        )
    ]
    if practice_mode:
        rows = practice_review._options(rows)
    app = AppTest.from_function(panel, args=(rows, practice_mode)).run()
    assert not app.exception
    table = app.dataframe[0].value
    assert list(table["Paired gap"]) == ["Top", "+0.30 · unresolved", "Unpaired"]
    assert list(table["Shared deals"].dropna()) == [2]
    assert list(table["Paired SE"].dropna()) == [0]


def test_assist_shows_shared_estimate_and_records_exact_card(monkeypatch):
    # H4 has already been played. The engine can group H3 with H5.
    rows = [
        dict(
            card=card,
            representative=representative,
            expected_score=2.5,
            positive_probability=0.75,
            samples=17,
            evaluated_samples=17 if representative == card else 0,
            pruned_early=False,
        )
        for card, representative in [("H5", "H3"), ("H2", "H2"), ("H3", "H3")]
    ]
    monkeypatch.setattr(strategy, "recommend", lambda *args, **kwargs: rows)
    app = deal("H2 H3 H5 C4 D5 D6 D7 D8 D9 D10 DJ DQ DK")
    click(app, "Everyone says No Troel")
    for action in ("Piccolo", "Pass", "Pass", "Pass"):
        bid(app, action)
    for card in ("C6", "C3", "H4", "C4", "H6", "H7", "H9"):
        play(app, card)
    completed(app)
    assert "3♥ or 5♥" in app.success[0].value and "2♥" not in app.success[0].value
    table = app.dataframe[0].value
    assert list(table["Card"]) == ["3♥ · 5♥", "2♥"]
    assert list(table["Deals"]) == [17, 17]
    assert list(table["Gain points"]) == ["75.0%"] * 2
    play(app, "H5")
    (decision,) = app.session_state["decision_log"]
    assert decision["chosen_card"] == "H5" and decision["recommendations"] == rows
    assert app.session_state["played_records"][-1] == (0, "H5")
    app.button(key="undo_card").click().run()
    assert not app.success and not app.session_state["decision_log"]
    app.button(key="redo_card").click().run()
    assert app.session_state["played_records"][-1] == (0, "H5")
