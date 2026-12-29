import pytest

from experiments.mechanism.streams import request, verify_bank


def test_domains():
    c = dict(cluster=256, turn=2, token="1@4@2", prefix=[52, 52])
    seeds = set()
    models = set()
    for b in (True, False):
        for i in range(2):
            for j in range(3):
                row = request(c, i, j, b).split()
                seeds.add(row[4])
                models.add(row[5])
                assert len(row) == (11 if b else 16)
    assert len(seeds) == 4 and len(models) == 6 and seeds.isdisjoint(models)


def test_bank_controls():
    one = "event 0 0 0 53 include abc -1".split()
    two = "event 1 0 0 53 include bcd -1".split()
    assert verify_bank([one, two], [one, two[:-1] + ["-2"]]) == 1
    for index in (0, 1, 6, 7):
        wrong = one.copy()
        wrong[index] = "other"
        with pytest.raises(ValueError):
            verify_bank([one], [wrong])
    with pytest.raises(ValueError, match="Unmatched"):
        verify_bank([two], [two[:6] + ["bad", "-1"]])
