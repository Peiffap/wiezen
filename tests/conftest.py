"""App tests must never open the table's review library or launch real workers."""

import pytest


@pytest.fixture(autouse=True)
def isolate_reviews(request, tmp_path, monkeypatch):
    if request.path.name in {
        "test_app.py",
        "test_practice.py",
        "test_practice_review.py",
        "test_game_review.py",
    }:
        import practice_review

        monkeypatch.setattr(practice_review, "HISTORY", tmp_path / "practice.db")
        monkeypatch.setattr(practice_review, "_start", lambda db, path: None)
