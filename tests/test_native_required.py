"""Run these checks both in a clean source checkout and with the wheel."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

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
    ):
        with pytest.raises(RuntimeError, match="uv sync|restart the Streamlit server"):
            operation()


def test_missing_engine_blocks_tables_but_allows_empty_archive(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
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
    assert app.info and not app.get("download_button")
    assert not practice_review.HISTORY.exists()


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


@pytest.mark.parametrize(
    "source, label",
    [("practice", "Vraag alleen"), ("manual", "Vraag alleen"), ("manual", "Alleen")],
)
def test_stored_review_and_both_downloads_without_play_rules(
    monkeypatch, source, label, archive
):
    from streamlit.delta_generator import DeltaGenerator

    import practice_coach
    import review_store
    import rules

    path = practice_review.HISTORY
    record = dict(
        players=["You", "B", "C", "D"],
        game_no=1,
        dealer=3,
        hand=["H" + r for r in "2 3 4 5 6 7 8 9 10 J Q K A".split()],
        turned_card="S2",
        contract=label,
        target=5,
        declarer=0,
        trump="S",
        bids=[dict(seat=i, action="Pass" if i else "Vraag") for i in range(4)],
        played_records=list(enumerate(["H2", "C2", "D2", "S2"])),
        tricks_won=[0, 0, 0, 1],
        score_changes=[-9, 3, 3, 3],
        decision_log=[
            dict(
                trick_number=1,
                chosen_card="H2",
                recommendations=[dict(card="H2", expected_score=1.5)],
            )
        ],
    )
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
            ("trick_winner", "legal_cards", "score_game"),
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
    archive(app, "saved")
    assert [button.label for button in app.button] == ["Back to games"]
    assert not app.exception and not app.error and not app.slider
    assert any("Read-only review" in c.value for c in app.caption)
    assert app.selectbox(key="saved_review_saved").value == run
    assert practice_review.cards(path)["saved"]["target"] == views[-1]["target"] == 5
    events = views[-1]["events"]
    assert events[4]["label"] == "Unjoined Vraag"
    assert [events[i]["turn"] for i in (0, 4, 5)] == [0, 1, 2]
    assert events[5]["live"]["chosen"] == "H2"
    assert events[5]["analysis_origin"]["run"] == run
    assert events[5]["analysis"]["options"][0]["ev"] == 2
    assert events[-2]["winner"] is None
    assert events[-1]["won"] == view.get("tricks_won", [None] * 4)
    data = json.loads(files["application/json"]())
    assert data["contract"] == label
    assert data["target"] == 5
    assert data["posthoc_auction"][1]["phase"] == "ask_alone"
    assert data["posthoc_analysis"][0]["chosen_card"] == "H2"
    assert data["posthoc_analysis"][0]["seed"] == 12
    assert data["source"] == source and data["scores"] == record["score_changes"]
    assert "automatic_review" not in data
    markdown = files["text/markdown"]()
    assert "Unjoined Vraag" in markdown and "H2" in markdown and "-9" in markdown
    app.selectbox(key="saved_review_saved").select(0).run()
    assert not app.exception and "posthoc_analysis" not in json.loads(
        files["application/json"]()
    )
    assert path.read_bytes() == original


def test_offline_padding_and_mismatched_captures_are_not_responses(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
    entry = dict(phase="ask_alone", index=1, chosen="Vraag alleen", expected_score=2)
    game = dict(
        contract="Alleen",
        bids=[(0, "Vraag", None)],
        records=[(0, "H2")],
        at_play=[
            dict(entry, cancelled=True),
            dict(entry, actor=1),
            dict(entry, index=0),
            dict(entry, index=True),
            dict(entry, actor=False),
            dict(entry, phase="auction"),
            dict(entry, chosen="Redeal"),
        ],
    )
    index = practice_review.DecisionIndex(game, [{}, {}, {"fixed": {"best": "H2"}}])
    assert index.response is None and index.cards == [(0, 1)]


def test_release_caption_uses_serving_revision_even_in_read_only_review(monkeypatch):
    revision = "ab12" * 16
    monkeypatch.setenv("WIEZEN_REVISION", revision)
    monkeypatch.setenv("WIEZEN_RELEASED_AT", "29 Dec 01:55 CET")
    monkeypatch.setattr(strategy, "_rust_core", None)
    app = AppTest.from_file(str(APP), default_timeout=30)
    app.query_params["mode"] = "review"
    app.run()
    assert not app.exception
    caption = app.sidebar.caption[0].value
    assert (
        f"[{revision[:8]}](https://github.com/Peiffap/wiezen/commit/{revision})"
        in caption
    )
    assert "29 Dec 01:55 CET" in caption
    monkeypatch.delenv("WIEZEN_REVISION")
    app.run()
    assert all(revision not in c.value for c in app.sidebar.caption)


def test_sparse_exchange_without_engine_keeps_play_and_saved_bid(monkeypatch, archive):
    import practice_coach

    monkeypatch.setattr(strategy, "_rust_core", None)
    path = practice_review.HISTORY
    practice_review.save(
        path,
        "swap",
        dict(
            phase="Done",
            source="manual",
            dealer=3,
            contract="Miserie",
            declaration=None,
            bids=[(0, "Pass", None), (3, "Miserie", None)],
            turned="S2",
            exchange=("H2", 0),
            side=[3],
            scores=[6, 6, 6, -18],
            hand=["H" + r for r in "3 4 5 6 7 8 9 10 J Q K A".split()],
            records=[(0, "S2"), (1, "C2"), (2, "D2"), (3, "H2")],
            auction_log=[
                dict(
                    phase="auction",
                    bid_index=0,
                    advice=[dict(action="Pass", expected_score=1, samples=8)],
                )
            ],
        ),
    )
    before = path.read_bytes()
    views = []
    monkeypatch.setattr(practice_coach, "viewer", lambda data, key: views.append(data))
    app = AppTest.from_file(str(APP), default_timeout=20)
    app.query_params["mode"] = "review"
    app.run()
    archive(app, "swap")
    assert not app.exception and len(app.get("download_button")) == 2
    data = views[-1]
    assert data["read_only"] and data["bidding_hands"] is None
    assert data["exchange"] and "S2" in data["hands"][0]
    assert data["events"][0]["live"]["options"][0]["ev"] == 1
    assert path.read_bytes() == before
