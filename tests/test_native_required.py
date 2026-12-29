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
        hand=["H" + r for r in "2 3 4 5 6 7 8 9 10 J Q K A".split()],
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


@pytest.mark.parametrize("source", ["practice", "manual"])
def test_stored_review_and_both_downloads_without_play_rules(monkeypatch, source):
    from streamlit.delta_generator import DeltaGenerator

    import practice_coach
    import review_store
    import rules

    path = practice_review.HISTORY
    record = dict(
        review_key="saved",
        players=["You", "B", "C", "D"],
        game_no=1,
        dealer=3,
        hand=["H" + r for r in "2 3 4 5 6 7 8 9 10 J Q K A".split()],
        turned_card="S2",
        contract="Vraag alleen",
        declarer=0,
        trump="S",
        bids=[dict(seat=i, action="Pass" if i else "Vraag") for i in range(4)],
        played_records=list(enumerate(["H2", "C2", "D2", "S2"])),
        tricks_won=[0, 0, 0, 1],
        score_changes=[-9, 3, 3, 3],
        decision_log=[dict(trick_number=1, chosen_card="H2")],
    )
    if source == "manual":
        game_history.save_history([], [record])
    view = dict(practice_review.manual_view(record), source=source)
    practice_review.save(path, "saved", view)

    def estimates(*_):
        for i, name in enumerate(("Vraag", "Vraag alleen", "H2")):
            row = {
                "card" if i == 2 else "action": name,
                "expected_score": 2,
                "samples": 5,
            }
            yield (
                0,
                i,
                False,
                dict(best=name, actual=2, preferred=2, gap=0, rows=[row], seed=10 + i),
            )

    run = practice_review.request_review(path, "saved", 4, 2)
    review_store.checkpoint(path, "saved", estimates)
    with review_store.write(path) as db:
        review_store.publish(db, "saved")
        db.execute("UPDATE jobs SET state='done'")
    original = path.read_bytes()

    def forbidden(*args, **kwargs):
        pytest.fail("The archive invoked play rules")

    monkeypatch.setattr(
        strategy,
        "_rust_core",
        None if source == "manual" else SimpleNamespace(API_VERSION=4),
    )
    for module, names in (
        (
            strategy,
            ("trick_winner", "legal_cards", "score_game", "validate_recorded_game"),
        ),
        (rules, ("bidding_rounds", "standing_contract")),
        (practice_review, ("decisions", "resume", "request_review")),
    ):
        for name in names:
            monkeypatch.setattr(module, name, forbidden)

    files, views = {}, []

    def collect(self, label, data, **kwargs):
        files[kwargs["mime"]] = data

    monkeypatch.setattr(DeltaGenerator, "download_button", collect)
    monkeypatch.setattr(practice_coach, "viewer", lambda data, key: views.append(data))
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "review"
    app.run()
    assert not app.exception and not app.error and not app.button and not app.slider
    assert any("Read-only review" in c.value for c in app.caption)
    assert app.selectbox(key="saved_review_saved").value == run
    events = views[-1]["events"]
    assert events[4]["label"] == "Unjoined Vraag"
    assert events[5]["analysis"]["options"][0]["ev"] == 2
    assert events[-2]["winner"] is None
    assert events[-1]["won"] == (
        record["tricks_won"] if source == "manual" else [None] * 4
    )
    data = json.loads(files["application/json"]())
    assert data["posthoc_auction"][1]["phase"] == "ask_alone"
    assert data["posthoc_analysis"][0]["chosen_card"] == "H2"
    assert data["posthoc_analysis"][0]["seed"] == 12
    if source == "manual":
        assert data["decision_log"] == record["decision_log"]
    markdown = files["text/markdown"]()
    assert "Unjoined Vraag" in markdown and "H2" in markdown and "-9" in markdown
    app.selectbox(key="saved_review_saved").select(0).run()
    assert not app.exception and "posthoc_analysis" not in json.loads(
        files["application/json"]()
    )
    assert path.read_bytes() == original
