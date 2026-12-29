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


def test_meter_charges_once_and_matches_full_menu():
    from experiments.mechanism.volunteer_checks import priced

    view = dict(actor=0, turn=1, legal=[54, 52], phase="bid", observation="abc")
    block = [
        line.split()
        for line in ["case 0 Auction abc", "price 0 54 2 0.6", "price 0 52 0 0.4"]
    ]
    records = [
        dict(
            call="0",
            event="1",
            proved="0",
            status="actor",
            observed="-",
            observer="0",
            actor="0",
            worlds="4",
            action=a,
            points=ev,
            probability=p,
            visits="100",
            iv="60",
            av="30",
        )
        for _, _, a, ev, p in block[1:]
    ]
    assert priced(view, block, records, 4) == dict(p=0.6, visits=200)
    with pytest.raises(ValueError, match="meter"):
        priced(view, block, records, 16)
    records[1]["visits"] = "89"
    with pytest.raises(ValueError, match="meter"):
        priced(view, block, records, 4)


def test_repeat_loss_and_support():
    from experiments.mechanism.volunteer_report import losses, summary, table

    r = losses([0, 1, 1], 1)
    assert r["floor"] == pytest.approx(1 / 3)
    assert r["single_brier"] == pytest.approx(1 / 3)
    assert r["p_brier"] == pytest.approx(1 / 9)
    games, offers = v.panel(fixture(2), v.teachers()[:2])
    for c in offers:
        c["actor_repeats"] = [dict(choice=a, visits=10) for a in [54, 52, 54]]
        c["four"] = [dict(p=p, visits=2) for p in [0.2, 0.4, 0.6]]
        c["sixteen"] = [dict(p=0.4, visits=8) for _ in range(3)]
    result = summary(games, offers)
    assert result["total"] == 2 * 457 + 2 * 357 + 12 * 20
    assert result["stats"]["delta"]["p_brier"]["mean"] == pytest.approx(0)
    assert result["stats"]["delta"]["single_brier"]["mean"] < 0
    assert result["stats"]["arms"]["four"]["excess"]["mean"] < 0
    assert result["stats"]["rank"] is None
    assert "Insufficient cross-hand" in "\n".join(table(result))
    offers[0]["choice"] = 54
    ranked = summary(games, offers)
    assert ranked["stats"]["rank"]["rates"] == [0.5, 0.5, 0.5]
    assert "Matched rank" in "\n".join(table(ranked))
    assert "No eligible decisions" in "\n".join(table(summary(games, [])))


def test_scale_study_is_disjoint_and_changes_only_scale():
    start, arms = v.STUDIES["scale"]
    jobs = v.teachers(start)
    assert len(jobs) == 144 and set(jobs).isdisjoint(v.teachers())
    assert int(jobs[0].split()[0]) == 0xDCA0 << 48
    assert int(jobs[-1].split()[1]) == (0xDCA1 << 48) + 143 * 256
    c = dict(cluster=143, turn=3, prefix=[53, 52, 52], seed=int(jobs[-1].split()[0]))
    streams = set()
    for k in range(3):
        a, b = [v.proxy(c, k, n, scale, start).split() for n, scale in arms.values()]
        assert a[:8] + a[9:] == b[:8] + b[9:]
        assert a[6:9] == ["4", "2", "2"] and b[8] == "1"
        streams.update(a[4:6])
        streams.add(v.selection(c, start + 2 + k).split()[4])
    assert sorted(int(x) >> 48 for x in streams) == list(range(0xDCA2, 0xDCAB))
