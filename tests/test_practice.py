"""Private table boundary, engine selection and manual-session isolation."""

import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest
from safetensors.numpy import save_file
from streamlit.testing.v1 import AppTest

import practice
import practice_review
import rules
import scoreboard
import strategy
from wiezen_core import _wiezen_core as native

APP = Path(__file__).resolve().parents[1] / "app.py"
requires_table = pytest.mark.skipif(native is None, reason="Needs Rust practice table")


def checkpoint(root):
    path = root / "az-example"
    path.mkdir()
    (path / "settings.json").write_text(
        json.dumps(dict(search="observer_puct_v1", previous_deals=128, games=64))
    )
    weights = {
        "hidden.weight": np.arange(2048, dtype=np.float32).reshape(2, 1024) / 10,
        "hidden.bias": np.zeros(2, dtype=np.float32),
        "head.weight": np.zeros((84, 2), dtype=np.float32),
        "head.bias": np.zeros(84, dtype=np.float32),
    }
    save_file(weights, path / "0000320.safetensors")
    (path / "0000384.tmp").touch()
    return path / "0000320.safetensors"


def test_identifies_frozen_training_round_and_exports_rust_layout(tmp_path):
    path = checkpoint(tmp_path)
    assert practice.checkpoints(tmp_path) == {"Network-guided search · 448 deals": path}
    w = practice.weights(path)
    assert w[0][:4] == pytest.approx([0, 102.4, 0.1, 102.5])
    assert [len(row) for row in w] == [2048, 2, 168, 84]


def settings():
    from types import SimpleNamespace

    import practice

    practice.setup(SimpleNamespace(PracticeTable=lambda seed, dealer, seats: seats))


def test_only_highest_cumulative_checkpoint_is_offered_at_all_seats(tmp_path):
    root = tmp_path / "tournament_results"
    root.mkdir()
    winner = checkpoint(root)
    # A larger filename in an earlier run, a round-zero copy of the
    # winner, and an unfinished round must not add options.
    for name, previous, count in (
        ("earlier", 0, 384),
        ("resumed", 448, 0),
        ("partial", 448, 63),
    ):
        run = root / name
        run.mkdir()
        (run / "settings.json").write_text(
            json.dumps(
                dict(search="observer_puct_v1", previous_deals=previous, games=64)
            )
        )
        (run / f"{count:07d}.safetensors").touch()
    label = "Network-guided search · 448 deals"
    assert practice.checkpoints(root) == {label: winner}

    app = AppTest.from_function(settings)
    app.run()
    assert not app.exception
    assert [seat.options for seat in app.selectbox] == [
        [practice.RUST_PLAYER, label]
    ] * 3
    app.selectbox[0].select(label)
    next(b for b in app.button if b.label == "Save table settings").click().run()
    assert "practice_match" not in app.session_state
    app.button(key="deal_practice").click().run()
    match = app.session_state["practice_match"]
    assert match["picks"][0][0] == label
    (winner.parent / "0000384.safetensors").write_bytes(winner.read_bytes())
    next(b for b in app.button if b.label == "Refresh checkpoints").click().run()
    assert not app.exception
    assert [seat.options for seat in app.selectbox] == [
        [practice.RUST_PLAYER, "Network-guided search · 512 deals"]
    ] * 3
    assert app.session_state["practice_match"] is match


def test_old_opponent_names_load_without_resaving():
    app = AppTest.from_function(settings).run()
    old = [["Rust · full rollouts", 500, 3000] for _ in range(3)]
    app.session_state["play_board"].setup["picks"] = old
    app.run()
    assert not app.warning
    assert [seat.value for seat in app.selectbox] == ["Private rollouts"] * 3
    app.button(key="deal_practice").click().run()
    assert (
        app.session_state["practice_match"]["table"]
        == [("rust_a", 500, 3000, None)] * 3
    )
    assert old[0][0] == "Rust · full rollouts"


def test_three_default_seats_without_any_published_checkpoint():
    app = AppTest.from_function(settings).run()
    assert not app.exception
    assert [seat.options for seat in app.selectbox] == [["Private rollouts"]] * 3
    assert "practice_match" not in app.session_state
    app.button(key="deal_practice").click().run()
    assert (
        app.session_state["practice_match"]["table"]
        == [("rust_a", 250, 2000, None)] * 3
    )
    match = app.session_state["practice_match"]
    assert not scoreboard.sessions(practice_review.HISTORY)
    next(b for b in app.button if b.label == "New session").click().run()
    next(b for b in app.button if b.label == "Confirm new session").click().run()
    assert "practice_match" not in app.session_state
    app.button(key="deal_practice").click().run()
    fresh = app.session_state["practice_match"]
    assert fresh["number"] == 1 and fresh["totals"] == [0] * 4
    assert fresh["key"] != match["key"]
    assert not scoreboard.sessions(practice_review.HISTORY, "manual")


@requires_table
def test_practice_ui_freezes_three_independent_seats(tmp_path, monkeypatch):
    checkpoint(tmp_path)
    monkeypatch.setattr(
        practice,
        "checkpoints",
        lambda _: {"Net example": tmp_path / "az-example" / "0000320.safetensors"},
    )
    app = AppTest.from_file(str(APP), default_timeout=45)
    app.query_params["mode"] = "practice"
    app.run()
    assert not app.exception and len(app.selectbox) == 3
    for seat in app.selectbox:
        assert seat.options == ["Private rollouts", "Net example"]
        assert seat.value == "Private rollouts"
    app.selectbox[0].select("Net example")
    app.number_input[0].set_value(0.5)
    app.number_input[1].set_value(5.0)
    next(b for b in app.button if b.label == "Save table settings").click().run()
    assert not app.exception and not app.error
    assert "practice_match" not in app.session_state
    app.button(key="deal_practice").click().run()
    match = app.session_state["practice_match"]
    assert match["picks"][0] == ("Net example", 500, 5000)
    assert match["picks"][1][0] == "Private rollouts"
    assert len(match["table"].view()["hand"]) == 13


@requires_table
def test_legal_hand_and_choices_no_private_information_leak():
    seats = [("rust_a", 250, 2000, None)] * 3
    with pytest.raises(ValueError):
        native.PracticeTable(0, 3, seats[:2])
    for mode in ("neural", "contract_ranks", "uniform", "inference", "follow_count"):
        with pytest.raises(ValueError):
            native.PracticeTable(0, 3, [*seats[:2], (mode, 250, 2000, None)])
    candidate = native.PracticeTable(1, 3, [("ordered", 250, 2000, None)] * 3)
    with pytest.raises(ValueError):
        native.PracticeTable(1, 3, [("ordered", 250, 2000, ([], [], [], []))] * 3)
    t = native.PracticeTable(1, 3, seats)
    v = t.view()
    assert candidate.view() == v
    assert v["declaration"] == ("Troel", 1)
    assert not {"side", "open", "trump", "hands"} & v.keys()
    assert not {"Vraag", "Meegaan", "Piccolo"} & {a[1] for a in v["menu"]}
    with pytest.raises(ValueError):
        t.act(0, 53)
    assert t.view() == v
    with pytest.raises(ValueError):
        t.advance(0)
    t.act(0, 52)
    assert t.view()["menu"] == []
    with pytest.raises(ValueError):
        t.act(0, 52)


@requires_table
def test_final_view_separates_the_unjoined_decision_from_auction_passes(tmp_path):
    def bidder(ask):
        model = practice.weights(checkpoint_dir)
        model[3][53 if ask else 52] = 100.0
        model[3][81] = 100.0
        if ask:
            model[3][52] = 50.0
        return "neural", 50, 50, model

    checkpoint_dir = checkpoint(tmp_path)
    t = native.PracticeTable(0, 3, [bidder(True), bidder(False), bidder(False)])
    t.act(0, 52)
    for version in (1, 2, 3):
        t.advance(version)
        assert "bot_decisions" not in t.view()
    t.act(4, 52)
    assert t.view()["phase"] == "Alone"
    with pytest.raises(ValueError):
        t.advance(4)
    t.advance(5)
    v = t.view()
    assert v["contract"] == "Redeal" and len(v["bids"]) == 5
    assert [
        (r["seat"], r["phase"], r["index"], r["chosen"], r["action"])
        for r in v["bot_decisions"]
    ] == [
        (1, "auction", 1, "Vraag", 53),
        (2, "auction", 2, "Pass", 52),
        (3, "auction", 3, "Pass", 52),
        (1, "ask_alone", 5, "Redeal", 81),
    ]
    assert v["bot_decisions"][-1]["expected_score"] == 0
    practice_review.archive_play(
        "alone", v, scoreboard.Board("practice"), [("Neural", 50, 50)] * 3
    )
    saved = practice_review.selected(practice_review.HISTORY, "alone")["at_play"]
    assert {pair: row["chosen"] for pair, row in saved.items()} == {
        (1, 0): "Vraag",
        (1, 1): "Redeal",
        (2, 0): "Pass",
        (3, 0): "Pass",
    }
    assert saved[1, 1]["expected_score"] == 0 and not saved[1, 1]["options"]


@requires_table
def test_deal_play_score_and_rotation(tmp_path):
    network = checkpoint(tmp_path)
    digest = sha256(network.read_bytes()).hexdigest()
    seats = [
        ("neural", 100, 500, practice.weights(network)),
        ("rust_a", 100, 500, None),
        ("rust_a", 100, 500, None),
    ]
    t = native.PracticeTable(0, 3, seats)
    first = t.view()
    assert len(first["hand"]) == len(set(first["hand"])) == 13
    assert first["hand"] == sorted(
        first["hand"], key=lambda c: (rules.SUITS.index(c[0]), rules.RANKS.index(c[1:]))
    )
    assert first["turned"] not in first["hand"]
    assert len([b for b in first["menu"] if b[1] == "Abondance 9"]) == 4
    with pytest.raises(ValueError):
        t.next_deal(0)
    t.act(0, 79)  # No bid can beat Solo slim.
    assert t.view()["phase"] == "Play"
    for _ in range(56):
        v = t.view()
        if v["actor"] is None:
            break
        assert "bot_decisions" not in v
        if v["actor"] == 0:
            assert v["phase"] == "Play"
            cards = v["records"]
            n = len(cards) % 4
            assert [b[1] for b in v["menu"]] == strategy.legal_cards(
                v["hand"], cards[-n:] if n else [], v["trump"]
            )
            t.act(v["version"], v["menu"][0][0])
        else:
            assert not v["menu"]
            t.advance(v["version"])
    assert v["phase"] == "Done" and sum(v["scores"]) == 0
    assert (
        v["scores"]
        == strategy.score_game("Solo slim", 13, v["won"], 0)["score_changes"]
    )
    estimates = v["bot_decisions"]
    assert t.view()["bot_decisions"] == estimates
    assert len({r["index"] for r in estimates}) == len(estimates)
    for r in estimates:
        assert r["phase"] == "play"
        assert r["seat"] in (1, 2, 3)
        assert tuple(v["records"][r["index"]]) == (r["seat"], r["chosen"])
        assert strategy.DECK[r["action"]] == r["chosen"]
        assert (r["card_ms"], r["bid_ms"]) == (100, 500)
        assert r["generated_ms"] > 0 and r["elapsed_ms"] >= 0
        assert not {"seed", "hand", "hands", "weights"} & r.keys()
        if r["seat"] == 1:
            assert r["policy"] == native.RL_SEARCH
            assert "rows" not in r and "positive_probability" not in r
            assert r["tree_visits"] > 0
        else:
            assert r["policy"] == native.AUCTION_POLICY
            options = r["rows"]
            choice = next(x for x in options if x["card"] == r["chosen"])
            assert (
                choice["expected_score"]
                == options[0]["expected_score"]
                == r["expected_score"]
            )
            assert choice["positive_probability"] == r["positive_probability"]
            assert choice["representative"] == options[0]["representative"]
            assert choice["tree_visits"] == r["tree_visits"]
            assert len(options) > 1
    board = scoreboard.Board("practice", setup={"checkpoints": [digest, None, None]})
    practice_review.archive_play(
        "mixed",
        dict(v, remaining=t.completed_hands()),
        board,
        [player[:3] for player in seats],
    )
    t.next_deal(v["version"])
    snapshot = practice_review.selected(practice_review.HISTORY, "mixed")
    assert not snapshot["runs"] and not practice_review.pending(practice_review.HISTORY)
    saved = snapshot["at_play"]
    assert len(saved) == len(estimates)
    for record in estimates:
        seat, index = record["seat"], record["index"]
        turn = sum(p == seat for p, *_ in v["bids"] + v["records"][:index])
        row = saved[seat, turn]
        settings = row["settings"]
        assert row["chosen"] == record["chosen"] and row["model"] == record["policy"]
        assert row["expected_score"] == record["expected_score"]
        assert (
            datetime.fromisoformat(row["generated_utc"]).timestamp()
            == record["generated_ms"] / 1000
        )
        assert (
            settings["seconds"] == 0.1
            and settings["build"] == practice_review.engine_build()
        )
        assert settings["checkpoint"] == (digest if seat == 1 else None)
        assert [o["name"] for o in row["options"]] == [
            r["card"] for r in record.get("rows", [])
        ]
    assert "bot_decisions" not in t.view()
    assert t.view()["dealer"] == 0 and len(t.view()["hand"]) == 13
    with pytest.raises(ValueError):
        t.next_deal(v["version"])


def test_live_table_only_receives_latest_tricks_and_keeps_public_trump():
    records = [(i % 4, card) for i, card in enumerate(["DA", *strategy.DECK[:14]])]
    game = {"records": records, "contract": "Troel"}
    view = practice.live_view(game)
    assert view["records"] == records[8:]
    assert view["trump_card"] == "DA"
    assert len(game["records"]) == 15
    assert practice.live_view(dict(game, records=[]))["trump_card"] is None
    assert practice.live_view(dict(game, contract="Solo"))["trump_card"] is None


def test_play_skips_replaced_network_until_explicit_save(tmp_path):
    root = tmp_path / "tournament_results"
    root.mkdir()
    file = checkpoint(root)
    app = AppTest.from_function(settings).run()
    app.selectbox[0].select(app.selectbox[0].options[1])
    next(b for b in app.button if b.label == "Save table settings").click().run()
    assert not app.error
    old = scoreboard.load(practice_review.HISTORY, "practice")
    assert old.setup["checkpoints"][0]
    from safetensors.numpy import load_file

    data = load_file(str(file))
    data["head.bias"] = np.ones(84, dtype=np.float32)
    save_file(data, file)
    changed = AppTest.from_function(settings).run()
    changed.button(key="deal_practice").click().run()
    assert "changed" in changed.error[0].value
    assert "practice_match" not in changed.session_state
    file.unlink()
    missing = AppTest.from_function(settings).run()
    missing.button(key="deal_practice").click().run()
    assert "unavailable" in missing.error[0].value
    assert "practice_match" not in missing.session_state
    assert scoreboard.load(practice_review.HISTORY, "practice") == old
    missing.selectbox[0].select(practice.RUST_PLAYER)
    next(b for b in missing.button if b.label == "Save table settings").click().run()
    assert not missing.error and "practice_match" not in missing.session_state
    missing.button(key="deal_practice").click().run()
    assert not missing.error and "practice_match" in missing.session_state


@requires_table
def test_play_reload_independent_settings_and_new_session(archive):
    from test_app import click, new_session
    from test_game_review import game

    def open_play():
        app = AppTest.from_file(str(APP), default_timeout=30)
        app.query_params["mode"] = "practice"
        app.run()
        assert not app.error and not app.exception
        return app

    path = practice_review.HISTORY
    names = ["Left", "Left", "Across", "Right"]
    picks = [(practice.RUST_PLAYER, 350, 750)] * 3
    view = practice_review.manual_view(game())
    view.update(source="practice", players=names, dealer=2, game_no=1)
    old = practice_review.archive_play(
        "first", view, scoreboard.load(path, "practice"), picks
    )
    app = open_play()
    click(app, "Deal cards")
    match = app.session_state["practice_match"]
    assert match["number"] == 2 and match["totals"] == [75, -25, -25, -25]
    assert match["picks"] == picks
    assert app.text_input(key="practice_name").value == "Left"
    app.toggle(key="practice_help").set_value(True).run()
    app.slider(key="practice_bid_seconds").set_value(4).run()
    app.number_input(key="card_1").set_value(0.5)
    click(app, "Save table settings")
    assert app.session_state["practice_match"]["table"].view() == match["table"].view()
    app = open_play()
    assert app.number_input(key="card_1").value == 0.5
    assert app.slider(key="practice_bid_seconds").value == 4
    app.segmented_control[0].select("Assist").run()
    assert app.slider(key="bid_seconds").value == 30
    app.slider(key="bid_seconds").set_value(19).run()
    click(app, "Save players and continue")
    app.text_input(key="draft_hand").input("H3 D2")
    app.segmented_control[0].select("Play").run()
    assert app.slider(key="practice_bid_seconds").value == 4
    new_session(app)
    for loaded in (app, open_play()):
        assert not loaded.toggle(key="practice_help").value
        assert loaded.number_input(key="card_1").value == 0.25
        assert loaded.number_input(key="bid_1").value == 2.0
        assert loaded.text_input(key="practice_name").value == "You"
        assert "practice_match" not in loaded.session_state
        board = loaded.session_state["play_board"]
        assert board.scores(board.players) == [0] * 4 and board.game_no == 1
    app.segmented_control[0].select("Assist").run()
    assert app.slider(key="bid_seconds").value == 19
    assert app.text_input(key="draft_hand").value == "H3 D2"
    app.segmented_control[0].select("Review").run()
    card = archive(app)["games"][0]
    assert card["session_id"] == old.session_id
    archive(app, card["key"])
    assert len(app.get("download_button")) == 2


@requires_table
def test_practice_undo_restores_the_bot_reply_and_rejects_stale_events():
    t = native.PracticeTable(0, 3, [("rust_a", 40, 100, None)] * 3)
    start = t.view()
    assert not t.can_undo() and not t.can_redo()
    t.act(0, 53)
    t.advance(1)
    reply = t.view()
    t.undo(2)
    assert t.view() == dict(start, version=3)
    assert t.can_redo() and not t.can_undo()
    with pytest.raises(ValueError):
        t.act(0, 52)
    with pytest.raises(ValueError):
        t.redo(2)
    with pytest.raises(ValueError):
        t.completed_hands()
    t.redo(3)
    assert t.view() == dict(reply, version=4)
    t.undo(4)
    t.act(5, 79)
    assert not t.can_redo()
    play = t.view()
    t.act(6, play["menu"][0][0])
    t.undo(7)
    assert t.view() == dict(play, version=8)
    t.undo(8)
    assert t.view() == dict(start, version=9)
    t.redo(9)
    assert t.view() == dict(play, version=10)


@requires_table
def test_play_controls_restore_a_bid_without_replaying_the_component(monkeypatch):
    from types import SimpleNamespace

    event = {}
    monkeypatch.setattr(practice, "board", lambda **kw: SimpleNamespace(move=event))
    app = AppTest.from_file(str(APP), default_timeout=30).run()
    app.segmented_control(key="practice_page").select("Play").run()
    table = native.PracticeTable(0, 3, [("rust_a", 40, 100, None)] * 3)
    app.session_state["practice_match"] = dict(
        table=table,
        picks=[(practice.RUST_PLAYER, 250, 2000)] * 3,
        seed=0,
        totals=[0] * 4,
        number=1,
        key="undo",
    )
    event.update(token="undo-0", action=79)
    app.run()
    assert table.view()["phase"] == "Play"
    app.button(key="undo_undo-1").click().run()
    assert table.view()["phase"] == "Auction"
    app.button(key="redo_undo-2").click().run()
    assert table.view()["phase"] == "Play" and not app.exception
    assert not practice_review.cards(practice_review.HISTORY)
