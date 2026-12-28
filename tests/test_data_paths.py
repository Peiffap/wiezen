"""Release and worker processes share only an explicit temporary data directory."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import data_paths


def test_default_is_beside_app_and_bad_configuration_never_falls_back(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("WIEZEN_DATA_DIR")
    monkeypatch.chdir(tmp_path)
    assert data_paths.data_directory() == Path(__file__).resolve().parents[1]
    file = tmp_path / "file"
    file.touch()
    for value in ("", ".", str(file), str(tmp_path / "missing")):
        monkeypatch.setenv("WIEZEN_DATA_DIR", value)
        with pytest.raises(ValueError, match="WIEZEN_DATA_DIR"):
            data_paths.data_directory()


def test_release_and_review_worker_share_data_across_working_directories(tmp_path):
    data = tmp_path / "shared data"
    data.mkdir()
    root = Path(__file__).resolve().parents[1]
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from test_data_paths import exercise_release; exercise_release()",
        ],
        cwd=tmp_path,
        env=dict(
            os.environ,
            WIEZEN_DATA_DIR=str(data),
            PYTHONPATH=os.pathsep.join(map(str, (root, root / "tests"))),
        ),
        check=True,
        timeout=120,
    )
    assert {p.name for p in data.iterdir()} == {
        "wiezen_game_history.json",
        "practice_history.sqlite3",
    }


def exercise_release():
    from test_review_storage import redeal

    import game_history
    import practice_review as review
    import review_store

    data = Path.cwd() / "shared data"
    assert game_history.HISTORY_FILE == data / "wiezen_game_history.json"
    assert review.HISTORY == data / "practice_history.sqlite3"
    results = [{"game_no": 1, "score_changes": [3, -1, -1, -1]}]
    game_history.save_history([], results)
    assert game_history.load_history() == results

    # A fully checkpointed manual redeal lets a real worker finish without search.
    view = redeal()
    view.pop("remaining")
    review.save(review.HISTORY, "sample", view)
    saved = {"best": "Pass", "options": []}
    review_store.checkpoint(review.HISTORY, "sample", lambda *_: [(0, 0, False, saved)])
    review.resume(review.HISTORY, ["sample"])
    deadline = time.monotonic() + 60
    while (
        review.status(review.HISTORY)["sample"] == "running"
        and time.monotonic() < deadline
    ):
        time.sleep(0.05)
    assert review.status(review.HISTORY) == {"sample": "done"}
    assert review.load_deal(review.HISTORY, "sample")[1] == [saved]
