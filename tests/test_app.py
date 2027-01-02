"""Exercise the actual Streamlit transitions with an isolated SQLite archive."""

from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.util import patch_config_options

import live_advice
import practice
import practice_review
import rules
import scoreboard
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
    monkeypatch.setattr(strategy, "recommend", lambda *args, **kwargs: [])
    return make_token


def completed(app):
    rows, _ = app.session_state["advice_job"].future.result(timeout=15)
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


def test_retract_forced_lead_and_change_trump_without_reusing_old_trick(monkeypatch):
    app = deal(HEARTS.replace("HA", "C3"))
    declare(app, "Troel (3 aces)")
    for _ in range(3):
        declare(app)
    for _ in range(4):
        bid(app, "Pass")
    app.selectbox[0].select(2)
    click(app, "Confirm partner")
    state = app.session_state
    play(app, "CA")
    play(app, "C4")
    assert state["trump"] == "C" and state["play_actor"] == 0
    assert state["trick"] == [(2, "CA"), (3, "C4")]
    for _ in range(2):
        app.button(key="undo_card").click().run()
    assert state["trump"] is None and state["play_actor"] == 2
    assert not state["trick"] and not state["played_records"]
    play(app, "SA")
    assert state["trump"] == "S" and state["trick"] == [(2, "SA")]
    assert not state["redo_cards"]
    before = state["play_revision"]
    monkeypatch.delattr(strategy.require_native(), "replay_prefix")
    app.button(key="undo_card").click().run()
    assert not app.exception and app.error
    assert state["played_records"] == [(2, "SA")] and state["trump"] == "S"
    assert state["play_revision"] == before and not state["redo_cards"]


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
    assert app.session_state["assist_board"].dealer == 1
    assert scoreboard.load(practice_review.HISTORY).game_no == 1
    assert not app.session_state["bids"]


@pytest.mark.parametrize("declined", [False, True])
def test_assist_redeal_bidding_review(declined):
    app = ordinary_auction()
    key = app.session_state["manual_key"]
    for action in ("Vraag" if declined else "Pass", "Pass", "Pass", "Pass"):
        bid(app, action)
    click(
        app,
        "Decline and enter hands for review"
        if declined
        else "Enter hands for bidding review",
    )
    assert app.session_state["phase"] == "redeal_hands"
    assert not practice_review.status(practice_review.HISTORY)
    hands = [HEARTS.replace("H", suit) for suit in "HCDS"]
    app.text_input(key="expose_1").input(hands[1]).run()
    app.text_input(key="expose_2").input(hands[1]).run()
    assert (
        app.error
        and next(b for b in app.button if b.label == "Save hands and redeal").disabled
    )
    app.text_input(key="expose_2").input(hands[2]).run()
    assert not app.error
    click(app, "Save hands and redeal")
    assert app.session_state["dealer"] == 1
    assert app.session_state["game_no"] == 1
    assert practice_review.status(practice_review.HISTORY) == {key: "queued"}
    game = practice_review.selected(practice_review.HISTORY, key)["game"]
    assert game["scores"] == [0] * 4 and not game["records"] and not game.get("open")
    assert list(practice_review.automatic_seats(game)) == list(range(4))
    for seat in range(4):
        turns = list(practice_review.decisions(game, seat))
        assert len(turns) == 1 + (declined and seat == 1)
        for turn in turns:
            assert set(turn.inputs["hand"]) == set(hands[seat].split())
            assert "fixed_hands" not in turn.inputs
            assert (
                len(practice_review._fixed_turn(game, turn).inputs["fixed_hands"]) == 4
            )
    click(app, "Review last deal")
    assert not app.error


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
    (key,) = practice_review.cards(practice_review.HISTORY)
    game = practice_review.selected(practice_review.HISTORY, key)["game"]
    assert set(game["side"]) == {1, 2, 3}
    assert game["tricks_won"] == [0, 13, 0, 0]
    assert game["utility_per_opponent"] is None
    assert game["scores"] == [-7, -35, 21, 21]
    assert app.session_state["scores"] == game["scores"]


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
    (key,) = practice_review.cards(practice_review.HISTORY)
    game = practice_review.selected(practice_review.HISTORY, key)["game"]
    assert game["tricks_won"] == [13, 0, 0, 0]
    assert game["turned"] == "H2"
    assert game["scores"] == [20, -20, -20, 20]
    restarted = AppTest.from_file(str(APP), default_timeout=15).run()
    assert restarted.session_state["game_no"] == 2
    assert restarted.session_state["dealer"] == 1
    assert restarted.session_state["scores"] == game["scores"]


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


def test_review_only_lists_sqlite_games(archive):
    from test_game_review import game

    view = practice_review.manual_view(game())
    for key in ("first", "second"):
        practice_review.save(practice_review.HISTORY, key, view)
    app = AppTest.from_file(str(APP), default_timeout=15)
    app.query_params["mode"] = "review"
    app.session_state["review_key"] = "log-0"
    app.run()
    assert not app.exception and not app.error
    result = archive(app)
    assert [g["key"] for g in result["games"]] == ["second", "first"]
    assert not app.get("download_button")
    archive(app, "first")
    assert len(app.get("download_button")) == 2
    assert not practice_review.status(practice_review.HISTORY)


def test_unreadable_archive_is_never_overwritten():
    path = practice_review.HISTORY
    path.write_bytes(b"not a database")
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert app.error and not app.exception
    assert path.read_bytes() == b"not a database"


def new_session(app):
    click(app, "New session")
    click(app, "Confirm new session")


def test_new_session_restores_defaults_and_rejects_stale_reset():
    path = practice_review.HISTORY
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    click(app, "New session")
    click(app, "Cancel")
    assert not scoreboard.sessions(path)
    app.text_input(key="player_name_0").input("Left")
    click(app, "Save players and continue")
    assert app.error and not scoreboard.sessions(path)
    app.text_input(key="player_name_0").input("Alice")
    click(app, "Save players and continue")
    app.slider(key="play_seconds").set_value(4)
    app.toggle(key="auto_cards").set_value(False)
    app.selectbox(key="draft_dealer").select(2).run()
    stale = AppTest.from_file(str(APP), default_timeout=15).run()
    assert stale.session_state["players"][0] == "Alice"
    assert stale.session_state["dealer"] == 2
    assert stale.slider(key="play_seconds").value == 4
    assert not stale.toggle(key="auto_cards").value
    app.text_input(key="draft_hand").input("H4 C4")
    click(app, "New session")
    click(app, "Cancel")
    assert app.text_input(key="draft_hand").value == "H4 C4"
    new_session(app)
    saved = scoreboard.load(path)
    assert len(scoreboard.sessions(path)) == 2
    for table in (app, AppTest.from_file(str(APP), default_timeout=15).run()):
        assert table.session_state["phase"] == "players"
        assert table.session_state["scores"] == [0] * 4
        assert table.session_state["game_no"] == 1
        assert table.session_state["players"] == ["You", "Left", "Across", "Right"]
        assert table.text_input(key="player_name_0").value == "You"
        assert table.session_state["dealer"] == 0
        assert table.toggle(key="auto_cards").value
        assert table.slider(key="play_seconds").value == 9
    new_session(stale)
    assert "another session" in stale.error[0].value
    assert scoreboard.load(path) == saved
    click(app, "Save players and continue")
    assert app.text_input(key="draft_hand").value == ""


def test_new_session_between_games_keeps_distinct_reviews(archive):
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    keys = []
    for _ in range(2):
        if keys:
            new_session(app)
            assert app.session_state["scores"] == [0] * 4
            assert app.session_state["game_no"] == 1
        click(app, "Save players and continue")
        app.text_input(key="draft_hand").input(HEARTS)
        click(app, "Save hand and turn up dealer's card")
        app.text_input[0].input("H2")
        click(app, "Reveal trump and continue")
        click(app, "Everyone says No Troel")
        for action in ("Miserie", "Pass", "Pass", "Pass"):
            bid(app, action)
        for rank in rules.RANKS:
            for suit in "CDSH":
                play(app, suit + rank)
        assert app.session_state["phase"] == "score"
        keys.append(app.session_state["manual_key"])
        click(app, "Apply calculated score and start next game")
        assert app.session_state["scores"] == [7, -21, 7, 7]
        assert app.session_state["game_no"] == 2
    assert keys[0] != keys[1]
    assert practice_review.status(practice_review.HISTORY) == dict.fromkeys(
        keys, "queued"
    )
    cards = practice_review.cards(practice_review.HISTORY)
    assert [(key, cards[key]["game_no"]) for key in reversed(cards)] == [
        (key, 1) for key in keys
    ]
    assert scoreboard.load(practice_review.HISTORY).scores(
        [" left ", "You", "Right", "Across"]
    ) == [
        -21,
        7,
        7,
        7,
    ]
    assert cards[keys[0]]["session_id"] != cards[keys[1]]["session_id"]
    new_session(app)
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert app.session_state["game_no"] == 1 and app.session_state["dealer"] == 0
    assert app.session_state["scores"] == [0] * 4
    app.segmented_control[0].select("Review").run()
    assert not app.warning and not app.exception
    assert len(archive(app)["games"]) == 2
    for key in keys:
        archive(app, key)
        assert len(app.get("download_button")) == 2 and not app.exception
        click(app, "Back to games")
        assert archive(app)["place"]["key"] == key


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
    for entry in app.session_state["auction_log"]:
        assert entry["settings"]["seconds"] == 1
        assert entry["settings"]["displayed"] and entry["generated_utc"]
        assert entry["model"] == "rust_a"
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


def test_assist_abondance_ten_keeps_recording_after_four_losses():
    state = SimpleNamespace(
        opening_leader=1,
        opening_trump="S",
        contract="Abondance 10",
        target=10,
        declarer=1,
        partner=None,
        miserie_players=None,
    )
    records = []
    pos = practice.play_state(state, records)
    for trick, rank in enumerate(rules.RANKS):
        for seat in (1, 2, 3, 0) if not trick else (2, 3, 0, 1):
            assert pos["phase"] == "play" and pos["play_actor"] == seat
            records.append((seat, "HCSD"[seat] + rank))
            pos = practice.play_state(state, records)
            assert pos["payout_fixed"] == (len(records) >= 16)
    assert pos["phase"] == "score" and pos["tricks_won"] == [0, 0, 13, 0]


def test_miserie_failure_still_records_all_tricks_for_review(archive, monkeypatch):
    app = ordinary_auction()
    for action in ("Miserie", "Pass", "Pass", "Pass"):
        bid(app, action)
    for suit in "CDSH":
        play(app, suit + "2")
    assert app.session_state["phase"] == "play"
    assert app.session_state["payout_fixed"]
    assert any("score is fixed" in box.value for box in app.info)
    assert not any(b.label.startswith("Apply calculated score") for b in app.button)
    key = app.session_state["manual_key"]
    assert app.button(key="undo_card").proto.shortcut == "left"
    assert not any(b.key == "redo_card" for b in app.button)
    assert not practice_review.cards(practice_review.HISTORY)
    assert not any(b.label == "Review this deal" for b in app.button)
    app.segmented_control[0].select("Review").run()
    assert app.info and not app.get("download_button")
    assert not any(b.proto.shortcut in ("left", "right") for b in app.button)
    app.segmented_control(key="practice_page").select("Assist").run()
    assert app.session_state["phase"] == "play"
    app.button(key="undo_card").click().run()
    assert not app.session_state["payout_fixed"]
    assert not app.exception
    assert app.session_state["phase"] == "play"
    assert app.button(key="redo_card").proto.shortcut == "right"
    assert app.session_state["trick"] == [(1, "C2"), (2, "D2"), (3, "S2")]
    assert app.session_state["tricks_won"] == [0] * 4
    assert not practice_review.cards(practice_review.HISTORY)
    app.segmented_control[0].select("Review").run()
    assert app.info
    app.segmented_control[0].select("Assist").run().run()
    assert app.session_state["played"] == ["C2", "D2", "S2"]
    play(app, "H3")
    assert app.session_state["payout_fixed"] and not app.session_state["redo_cards"]
    monkeypatch.setattr(live_advice, "play_adviser", lambda *_: pytest.fail("settled"))
    play(app, "C2")
    assert app.error and len(app.session_state["played_records"]) == 4
    for rank in rules.RANKS[1:]:
        for suit in "CDSH":
            play(app, suit + ("2" if suit == "H" and rank == "3" else rank))
            assert not app.error and app.session_state["payout_fixed"]
    assert app.session_state["phase"] == "score"
    app.button(key="undo_card").click().run()
    assert app.session_state["phase"] == "play" and app.session_state["payout_fixed"]
    app.button(key="redo_card").click().run()
    assert app.session_state["phase"] == "score"
    click(app, "Apply calculated score and start next game")
    assert practice_review.status(practice_review.HISTORY) == {key: "queued"}
    view = practice_review.selected(practice_review.HISTORY, key)["game"]
    assert view["source"] == "manual" and practice_review.fixed_available(view)
    assert list(practice_review.automatic_seats(view)) == list(range(4))
    assert view["records"][3] == [0, "H3"]
    game = view
    assert not game["ended_early"] and len(game["records"]) == 52
    assert game["tricks_won"] == [0, 13, 0, 0]
    assert game["scores"] == [7, -21, 7, 7]
    assert app.session_state["scores"] == game["scores"]
    assert app.text_input(key="draft_hand").value == ""
    assert app.selectbox(key="draft_dealer").value == 1
    click(app, "Review last deal")
    assert app.session_state["review_key"] == key
    assert len(app.get("download_button")) == 2
    click(app, "Back to games")
    assert len(archive(app)["games"]) == 1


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
    styles = [element.proto.body for element in app.get("html")]
    assert any(".st-key-practice_page" in style for style in styles)
    assert any('data-wiezen="manual">Assist</span>' in style for style in styles)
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
    assert not practice_review.cards(practice_review.HISTORY)


def blocked(*args, cancel, **kwargs):
    # Return late even after cancellation. A stale completion must never
    # appear in the panel or get credited to the next recorded move.
    assert cancel.stopped.wait(25)
    return args, kwargs


def stopped(job):
    assert job.token.cancelled()
    return job.future.result(timeout=3)[0]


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
    assert app.session_state["advice_job"].future.result(timeout=3)[0] == rows
    play(app, "H2")
    assert len(calls) == 2 and not app.error
    (decision,) = app.session_state["decision_log"]
    assert decision["chosen_card"] == "H2" and decision["recommendations"] == rows
    assert decision["play_index"] == 3 and decision["generated_utc"]
    assert decision["settings"]["seconds"] == 9
    assert not decision["settings"]["displayed"]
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
    assert not app.caption
    assert any("excludes model bias" in m.value for m in app.get("popover")[0].markdown)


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


def test_new_session_stops_advice_only_after_confirmation(monkeypatch):
    monkeypatch.setattr(strategy, "auction_tree_advice", blocked)
    app = ordinary_auction()
    for _ in range(3):
        bid(app, "Pass")
    app.toggle(key="auto_bids").set_value(True).run()
    job = app.session_state["advice_job"]
    click(app, "New session")
    click(app, "Cancel")
    assert app.session_state["advice_job"] is job and not job.token.cancelled()
    new_session(app)
    stopped(job)
    app.run()
    assert app.session_state["phase"] == "players"
    assert not app.toggle(key="auto_bids").value
    assert "advice_job" not in app.session_state
    assert not app.session_state["auction_log"] and not app.session_state["bids"]
    assert not practice_review.cards(practice_review.HISTORY)


def test_assist_projects_bidder_and_ordered_menu_once(monkeypatch, auction_projections):
    app = ordinary_auction()
    bid(app, "Vraag")
    state = app.session_state
    choices = rules.auction_view(state["bids"], state["turned_card"])["choices"]
    views = []
    monkeypatch.setattr(practice, "live_view", lambda view: views.append(view) or view)
    auction_projections.clear()
    app.run()
    assert not app.exception
    assert views[0]["actor"] == 2
    assert views[0]["menu"] == [(i, *choice) for i, choice in enumerate(choices, 52)]
    assert app.selectbox[0].options == list(dict.fromkeys(a for a, _ in choices))
    assert auction_projections == [1]


def test_assist_bid_draw_changes_by_deal_and_turn_but_survives_refresh(monkeypatch):
    seeds = []
    monkeypatch.setattr(
        live_advice, "_advise", lambda *a, **kw: seeds.append(kw["seed"])
    )
    state = SimpleNamespace(
        manual_key="manual-1",
        phase="auction",
        bids=[],
        bid_seconds=30,
        auto_bids=False,
        your_hand=rules.HEARTS,
        dealer=3,
        turned_card="C2",
        bid_order=[0, 1, 2, 3],
        base_contract=None,
        troel_leader=None,
    )
    live_advice.auction_adviser(state)
    state.bid_seconds = 60
    live_advice.auction_adviser(state)
    state.manual_key = "manual-2"
    live_advice.auction_adviser(state)
    state.bids = [dict(seat=0, action="Vraag")] + [
        dict(seat=p, action="Pass") for p in (1, 2, 3)
    ]
    state.phase = "ask_alone"
    live_advice.auction_adviser(state)
    assert seeds[0] == seeds[1] and len(set(seeds)) == 3
    assert all(0 <= seed < 2**64 for seed in seeds)


def test_recommendation_is_separate_from_points_order(monkeypatch):
    messages = []
    monkeypatch.setattr(live_advice.st, "caption", messages.append)
    best = {"expected_score": 2}
    second = {"expected_score": 1}
    rows = [best, second]
    assert live_advice.suggested_bid(rows) is best
    assert not messages
    second["vraag_probability"] = 0.0
    assert live_advice.suggested_bid(rows) is second
    assert len(messages) == 1 and "Vraag 0%" in messages[0]
    del second["vraag_probability"]
    second["meegaan_probability"] = 0.6
    assert live_advice.suggested_bid(rows) is second
    assert "Meegaan" in messages[-1] and "60%" in messages[-1]
    assert rows == [best, second]


def test_other_players_exchange_and_refusal(monkeypatch):
    monkeypatch.setattr(strategy, "recommend", lambda *a, **kw: [])
    app = ordinary_auction()
    app.session_state["dealer"] = 3
    app.session_state["turned_card"] = "S2"
    app.run()
    for action in ("Pass", "Miserie", "Pass", "Miserie", "Pass"):
        bid(app, action)
    assert app.session_state["phase"] == "exchange"
    app.selectbox[0].set_value(1).run()
    app.text_input[0].input("C4")
    app.checkbox[0].check()
    click(app, "Record request")
    app.selectbox[0].set_value(2).run()
    app.text_input[0].input("D5")
    click(app, "Record request")
    state = app.session_state
    assert state["refused"] == [("C4", 1)]
    assert state["exchange"] == ("S2", "D5", 2)
    app.button(key="undo_step").click().run()
    assert state["phase"] == "exchange" and state["exchange"] is None
    assert state["refused"] == [("C4", 1)]
    app.button(key="undo_step").click().run()
    assert not state["refused"]
    for _ in range(2):
        app.button(key="redo_step").click().run()
    assert state["phase"] == "play" and state["exchange"] == ("S2", "D5", 2)
    assert set(state["your_hand"]) == set(rules.HEARTS)
    for card, owner in [("C4", 1), ("S2", 2), ("D5", 3)]:
        for actor in (1, 2, 3):
            assert (card in practice.possible_cards(state, actor)) == (owner == actor)


def test_assist_history_crosses_auction_and_restores_the_card_branch():
    app = ordinary_auction()
    state = app.session_state
    for action in ("Vraag", "Meegaan", "Pass", "Pass"):
        bid(app, action)
    play(app, "C2")
    app.button(key="undo_card").click().run()
    auction = list(state["bids"])
    for _ in range(3):
        app.button(key="undo_step").click().run()
    assert state["phase"] == "auction" and state["bids"] == auction[:1]
    assert not state["contract"] and not state["partner"]
    assert "Meegaan" in app.selectbox[0].options
    for _ in range(3):
        app.button(key="redo_step").click().run()
    assert state["phase"] == "play" and state["bids"] == auction
    app.button(key="redo_card").click().run()
    assert state["played"] == ["C2"]
    app.button(key="undo_card").click().run()
    for _ in range(3):
        app.button(key="undo_step").click().run()
    bid(app, "Pass")
    assert not state["future_steps"] and not state["redo_cards"]
    assert not app.exception


def test_assist_history_declarations_and_unjoined_auction():
    app = deal()
    click(app, "Everyone says No Troel")
    app.button(key="undo_step").click().run()
    assert app.session_state["phase"] == "troel"
    assert not app.session_state["declarations"]
    app.button(key="redo_step").click().run()
    for action in ("Vraag", "Pass", "Pass", "Pass"):
        bid(app, action)
    assert app.session_state["phase"] == "ask_alone"
    click(app, "Decline and enter hands for review")
    for phase in ("ask_alone", "auction"):
        app.button(key="undo_step").click().run()
        assert app.session_state["phase"] == phase
    for phase in ("ask_alone", "redeal_hands"):
        app.button(key="redo_step").click().run()
        assert app.session_state["phase"] == phase
    assert not app.exception
