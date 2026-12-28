"""Keep app tests independent of the playing table and local worker processes."""

from importlib import import_module

import pytest


@pytest.fixture(autouse=True, scope="module")
def streamlit_dependencies(request):
    if hasattr(request.module, "AppTest"):
        # Streamlit lazily imports the favicon and dataframe stacks in its
        # script thread. A cold environment can spend the entire interaction
        # timeout loading their native libraries. Keep the actual timeout.
        for module in ("PIL.ImageFile", "pandas", "pyarrow"):
            import_module(module)


@pytest.fixture(autouse=True)
def isolate_histories(request, tmp_path, monkeypatch):
    import data_paths
    import game_history
    import practice_review

    monkeypatch.setenv("WIEZEN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(data_paths, "DATA_DIR", tmp_path)
    monkeypatch.setattr(game_history, "HISTORY_FILE", tmp_path / "log.json")
    monkeypatch.setattr(practice_review, "HISTORY", tmp_path / "practice.db")
    if hasattr(request.module, "AppTest"):
        monkeypatch.setattr(practice_review, "engine_build", lambda: "test")
        monkeypatch.setattr(practice_review, "_start", lambda db, path: None)
