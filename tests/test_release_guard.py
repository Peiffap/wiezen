import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.runtime.memory_session_storage import MemorySessionStorage
from streamlit.runtime.session_manager import SessionInfo
from streamlit.testing.v1 import AppTest
from test_app import APP, bid, click, deal, new_session, play
from test_optin_ui import finished_play

import practice_review as review
import release_guard as guard
import rules

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Local POSIX deployment")


@pytest.fixture
def gate(tmp_path, monkeypatch):
    path = tmp_path / "hands"
    monkeypatch.setenv("WIEZEN_HAND_GUARD", str(path))
    return path


def render(state):
    assert guard.render(state, lambda: None)


def fail_save(*args):
    raise OSError("synthetic write failure")


def test_assist_holds_until_score_save_succeeds(gate, monkeypatch):
    app = deal()
    app.toggle(key="auto_cards").set_value(False).run()
    click(app, "Everyone says No Troel")
    for action in ("Miserie", "Pass", "Pass", "Pass"):
        bid(app, action)
    for suit in "CDSH":
        play(app, suit + "2")
    assert app.session_state["payout_fixed"]
    with guard.between_hands(gate) as safe:
        assert not safe
    for rank in rules.RANKS[1:]:
        for suit in "CDSH":
            play(app, suit + rank)
    assert app.session_state["phase"] == "score"
    confirm = "Apply calculated score and start next game"
    with monkeypatch.context() as patch:
        patch.setattr(review, "archive_manual", fail_save)
        click(app, confirm)
    assert any("synthetic write failure" in w.value for w in app.warning)
    assert app.session_state["phase"] == "score"
    with guard.between_hands(gate) as safe:
        assert not safe
    click(app, confirm)
    assert len(review.cards(review.HISTORY)) == 1
    with guard.between_hands(gate) as safe:
        assert safe


def test_play_holds_until_archive_retry_succeeds(gate, monkeypatch):
    app = finished_play()
    with monkeypatch.context() as patch:
        patch.setattr(review, "archive_play", fail_save)
        app.run()
    assert "synthetic write failure" in app.error[0].value
    with guard.between_hands(gate) as safe:
        assert not safe
    app.run().run()
    assert not app.exception and not app.error
    assert len(review.cards(review.HISTORY)) == 1
    with guard.between_hands(gate) as safe:
        assert safe


def test_new_session_only_discards_its_own_table(gate):
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    click(app, "Save players and continue")
    app.text_input(key="draft_hand").input("H2").run()
    app.segmented_control[0].select("Play").run()
    click(app, "Deal cards")
    assert "practice_match" in app.session_state
    new_session(app)
    assert "practice_match" not in app.session_state
    with guard.between_hands(gate) as safe:
        assert not safe  # The other table still has an unfinished draft.
    app.segmented_control[0].select("Assist").run()
    assert app.text_input(key="draft_hand").value == "H2"
    new_session(app)
    assert not app.error and app.session_state["phase"] == "players"
    with guard.between_hands(gate) as safe:
        assert safe


def test_play_waits_for_explicit_deal_and_releases_after_discard(gate):
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "practice"
    app.run().run()
    app.text_input(key="practice_name").input("South")
    click(app, "Save table settings")
    assert "practice_match" not in app.session_state and not app.error
    board = app.session_state["play_board"]
    with guard.between_hands(gate) as safe:
        assert safe

    click(app, "Deal cards")
    match = app.session_state["practice_match"]
    before = match["table"].view()
    assert len(before["hand"]) == 13
    click(app, "Discard hand")
    with guard.between_hands(gate) as safe:
        assert not safe
    click(app, "Keep playing")
    assert app.session_state["practice_match"]["table"].view() == before
    app.segmented_control[0].select("Review").run()
    with guard.between_hands(gate) as safe:
        assert not safe
    app.segmented_control[0].select("Play").run()
    assert app.session_state["practice_match"] is match
    click(app, "Discard hand")
    click(app, "Confirm discard")
    app.run()
    assert "practice_match" not in app.session_state
    assert app.session_state["play_board"] == board
    assert not review.cards(review.HISTORY)
    with guard.between_hands(gate) as safe:
        assert safe

    click(app, "Deal cards")
    fresh = app.session_state["practice_match"]
    assert fresh["key"] != match["key"] and fresh["names"][0] == "South"
    assert fresh["number"] == match["number"]
    new_session(app)
    assert "practice_match" not in app.session_state
    assert app.text_input(key="practice_name").value == "You"
    with guard.between_hands(gate) as safe:
        assert safe


def test_next_deal_is_explicit_and_saved_history_survives_discard(
    gate, component_click
):
    app = finished_play()
    # Make the next deal start on the human seat, before any bot can act.
    table = app.session_state["practice_match"]["table"]
    view = table.view()
    view.update(
        dealer=2,
        turned=view["remaining"][2][0],
        bids=view["bids"][-1:] + view["bids"][:-1],
    )
    table.view = lambda: view
    app.run()
    before = app.session_state["play_board"]
    token = app.session_state["practice_match"]["saved"]
    assert "Discard hand" not in [b.label for b in app.button]
    with guard.between_hands(gate) as safe:
        assert safe
    component_click(app, "wiezen_table", "move", dict(token=token, action="next"))
    match = app.session_state["practice_match"]
    assert match["number"] == before.game_no and match["key"] != "test"
    assert match["table"].view()["dealer"] == before.dealer
    click(app, "Discard hand")
    click(app, "Confirm discard")
    assert app.session_state["play_board"] == before
    assert list(review.cards(review.HISTORY)) == [token]
    with guard.between_hands(gate) as safe:
        assert safe


def test_multiple_tabs_and_release_exclusion(gate):
    with pytest.raises(FileNotFoundError), guard.between_hands(gate):
        pass
    assist = dict(phase="hand", draft_hand="H2")
    play = dict(practice_match={})
    render(assist)
    render(play)
    assert gate.read_bytes() == b""
    assist["hidden_inputs"] = {"draft_hand": assist.pop("draft_hand")}
    assist["practice_page"] = "Review"
    render(assist)
    play["practice_match"]["saved"] = "archived"
    render(play)
    with guard.between_hands(gate) as safe:
        assert not safe
    assist["hidden_inputs"].clear()
    render(assist)
    with guard.between_hands(gate) as safe:
        assert safe
        assert not guard.render({}, lambda: pytest.fail("overlapping release"))
    render(play)
    assert not any(key.startswith("_release") for key in play)


def test_unfinished_both_modes_and_interrupted_rerun(gate):
    state = dict(phase="score", practice_match={})

    def rerun():
        with guard.between_hands(gate) as safe:
            assert not safe
        raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError, match="interrupted"):
        guard.render(state, rerun)
    check = [sys.executable, str(Path(guard.__file__)), str(gate)]
    assert subprocess.run(check).returncode == 1
    state["practice_match"]["saved"] = "archived"
    render(state)
    with guard.between_hands(gate) as safe:
        assert not safe
    state.update(phase="players", practice_match={"started": True})
    render(state)
    with guard.between_hands(gate) as safe:
        assert not safe
    state.pop("practice_match")
    render(state)
    assert subprocess.run(check).returncode == 0


def test_assist_draft_survives_review_and_temporary_disconnect(gate):
    app = AppTest.from_file(str(APP), default_timeout=20).run()
    click(app, "Save players and continue")
    assert not app.error
    with guard.between_hands(gate) as safe:
        assert safe
    app.text_input(key="draft_hand").input("H2").run()
    app.segmented_control[0].select("Review").run()
    assert not app.exception

    # Only Streamlit's disconnected-session cache retains this tab.
    storage = MemorySessionStorage()
    storage.save(SessionInfo(client=None, session=SimpleNamespace(id="tab", app=app)))
    del app
    with guard.between_hands(gate) as safe:
        assert not safe

    app = storage.get("tab").session.app
    storage.delete("tab")
    app.segmented_control[0].select("Assist").run()
    assert app.text_input(key="draft_hand").value == "H2"
    with guard.between_hands(gate) as safe:
        assert not safe
    new_session(app)
    assert not app.error
    with guard.between_hands(gate) as safe:
        assert safe
