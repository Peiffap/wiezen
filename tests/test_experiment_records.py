import pytest

from experiments.records import estimate, put, read


def test_equal_deal_weighting():
    assert estimate([]) is None
    assert estimate([(9, 2)]) == dict(n=1, mean=2.0, low=None, high=None)
    row = estimate([(9, 1), (9, 3), (10, 8)])
    assert row == dict(n=2, mean=5.0, low=2.0, high=8.0)


def test_saved_records_are_exclusive(tmp_path):
    path = tmp_path / "receipt.jsonl"
    put(path, {"visits": 32})
    with pytest.raises(FileExistsError):
        put(path, {"visits": 0})
    assert read(path) == [{"visits": 32}]
