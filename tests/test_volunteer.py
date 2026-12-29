import pytest

from experiments.mechanism import volunteer as v


def fixture(n=1):
    for i, job in enumerate(v.teachers()[:n]):
        s = int(job.split()[1])
        yield f"step {i} 0 Auction a 3 2 {s} 53 100 192 0 Auction 52,53 2"
        yield f"step {i} 1 Auction b 0 2 {s + 1} 52 123 192 0 Auction 52,54 2"
        yield f"step {i} 2 Auction c 1 2 {s + 2} 54 234 192 0 Auction 52,54 2"
        yield f"end {i} Play"


def test_offer_cap_and_no_future_information():
    games, offers = v.panel(fixture(65), v.teachers()[:65])
    assert len(games) == 65 and len(offers) == 128 and not games[-1]["retained"]
    assert offers[-1]["cluster"] == 63 and games[0]["visits"] == 457
    assert [r["prefix"] for r in offers[:2]] == [[53], [53, 52]]
    assert [r["choice"] for r in offers[:2]] == [52, 54]
    assert len(v.teachers()) == 144
    keys = set()
    for c in offers:
        for k in range(3):
            a, b = (v.proxy(c, k, n).split() for n in (4, 16))
            assert a[:6] == b[:6] and a[7:] == b[7:]
            keys.update(a[4:6])
            keys.add(v.selection(c, 0xDC92 + k).split()[4])
    assert len(keys) == len(offers) * 9


def test_bad_stream_and_incomplete_teacher():
    rows = list(fixture())
    with pytest.raises(ValueError, match="Missing teacher"):
        v.panel(rows[:-1], v.teachers()[:1])
    rows[1] = rows[1].replace(rows[1].split()[7], "0")
    with pytest.raises(ValueError, match="stream"):
        v.panel(rows, v.teachers()[:1])


def test_replay_work_gate(monkeypatch):
    monkeypatch.setattr(
        v, "decision", lambda *args: dict(choice=54, draws=192, visits=200)
    )
    rows = [dict(choice=54, draws=192, visits=201)]
    with pytest.raises(ValueError, match="parity"):
        v.validate(rows, ["case 0 Auction a"], True)
