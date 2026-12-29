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


def test_unpaired_gaps_and_fresh_stage_separation():
    from experiments.mechanism.stream_report import fixed_options

    d = [
        dict(
            actions={
                a: {0: dict(n=48, value=a), 1: dict(n=48, value=3 * a)} for a in (4, 3)
            }
        )
        for _ in range(6)
    ]
    p = [{3: 1, 4: 2}, {3: 2, 4: 5}]
    result = fixed_options([4, 3], d, p)
    assert result["initial"]["gaps"] == [1] * 6
    assert result["confirm"]["gaps"] == [3] * 6
    assert result["confirm"]["reference"] == 2
    d[0]["actions"][3][0]["n"] = 17
    assert set(fixed_options([4, 3], d, p)) == {"confirm"}
    d[2]["actions"][3].pop(1)
    assert not fixed_options([4, 3], d, p)
