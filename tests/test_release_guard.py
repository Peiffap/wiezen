import os
import subprocess
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import release_guard as guard

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Local POSIX deployment")


@pytest.fixture
def gate(tmp_path, monkeypatch):
    path = tmp_path / "hands"
    monkeypatch.setenv("WIEZEN_HAND_GUARD", str(path))
    return path


def render(state):
    assert guard.render(state, lambda: None)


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


def test_review_does_not_hide_an_unfinished_assist_hand(gate):

    app = AppTest.from_file(
        str(Path(guard.__file__).with_name("app.py")), default_timeout=20
    ).run()

    def click(label):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception and not app.error

    click("Save players and continue")
    with guard.between_hands(gate) as safe:
        assert safe
    app.text_input(key="draft_hand").input("H2").run()
    app.segmented_control[0].select("Review").run()
    assert not app.exception
    with guard.between_hands(gate) as safe:
        assert not safe
    app.segmented_control[0].select("Assist").run()
    click("New session")
    click("Confirm new session")
    with guard.between_hands(gate) as safe:
        assert safe
