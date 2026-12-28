"""Run these checks both in a clean source checkout and with the wheel."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import game_history
import game_review
import practice_review
import strategy

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.mark.parametrize(
    "core",
    [
        None,
        SimpleNamespace(API_VERSION=4),
        SimpleNamespace(API_VERSION=strategy._NATIVE_API_VERSION),
    ],
)
def test_missing_stale_or_partial_engine_blocks_settlement(monkeypatch, core):
    monkeypatch.setattr(strategy, "_rust_core", core)
    for operation in (
        lambda: strategy.contract_utility("Piccolo", 1, 1, 1),
        lambda: strategy.score_game("Solo", 13, [13, 0, 0, 0], 0),
        lambda: strategy.score_game(
            "Miserie", 0, [0, 0, 6, 7], 0, miserie_players=[0, 1]
        ),
        lambda: strategy.cumulative_scores(
            [dict(contract="Solo", declarer=0, tricks_won=[13, 0, 0, 0])]
        ),
    ):
        with pytest.raises(RuntimeError, match="uv sync|restart the Streamlit server"):
            operation()
    assert strategy.cumulative_scores([{"score_changes": [75, -25, -25, -25]}]) == [
        75,
        -25,
        -25,
        -25,
    ]


def test_both_tables_blocked_but_saved_log_downloads_available(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
    game = dict(
        players=["Me", "B", "C", "D"],
        game_no=1,
        dealer=3,
        hand=strategy.DECK[:13],
        turned_card="S2",
        played_records=list(enumerate(["H2", "C2", "D2", "S2"])),
        contract="Miserie",
        declarer=0,
        trump=None,
        tricks_won=[1, 0, 0, 0],
        score_changes=[-21, 7, 7, 7],
    )
    original = game_history.save_history([], [game])
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    for page in ("Assist", "Play"):
        app.segmented_control[0].select(page).run()
        assert not app.exception and "uv sync" in app.error[0].value
        assert (
            "practice_match" not in app.session_state
            and "phase" not in app.session_state
        )
        assert not app.button and not app.slider
    app.segmented_control[0].select("Review").run()
    assert not app.exception and not app.error
    assert len(app.get("download_button")) == 2
    assert (
        json.loads(game_review.export_json(game))["score_changes"]
        == game["score_changes"]
    )
    assert "-21" in game_review.export_markdown(game)
    assert (
        game_history.load_history() == original and not practice_review.HISTORY.exists()
    )
    del game["score_changes"]
    assert "Me | 1 | —" in game_review.export_markdown(game)


def test_broken_binary_blocks_scoring_and_surfaces_loader_error(tmp_path):
    import subprocess
    import sys

    # Exercise a fresh import without touching the actual extension or module cache.
    (tmp_path / "wiezen_core.py").write_text('raise ImportError("bad local ABI")')
    root = Path(strategy.__file__).parent
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"""
import sys
sys.path.insert(1, {str(root)!r})
import strategy
try:
    strategy.contract_utility("Piccolo", 1, 1, 1)
except RuntimeError as error:
    assert "bad local ABI" in str(error) and isinstance(error.__cause__, ImportError)
else:
    raise AssertionError("Scoring allowed with a broken extension")
""",
        ],
        cwd=tmp_path,
        check=True,
    )
