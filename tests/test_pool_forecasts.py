import pytest

from experiments.mechanism import pool_checks, pools
from experiments.mechanism.volunteer import STUDIES, teachers
from experiments.ordered_study.files import put
from rl.measurement import digest


def view():
    return dict(
        cluster=4,
        turn=1,
        actor=2,
        phase="bid",
        observation="abc",
        legal=[54, 52],
        seed=(pools.START << 48) + 4,
        prefix=[53],
    )


def fixture():
    rows = ["case 0 Auction abc"]
    for tag, i, n in (
        ("block", 0, 16),
        ("block", 0, 4),
        ("block", 4, 4),
        ("block", 8, 4),
        ("block", 12, 4),
        ("control", 0, 4),
        ("control", 0, 16),
    ):
        sample = 1 + int(n == 16 or tag == "control")
        rows.append(f"{tag} {i} {n} 100 2 3 {i:016x} 60 15 {sample} 0")
    for name in pool_checks.NAMES:
        rows.extend([f"forecast {name} 2 54 1 0.6", f"forecast {name} 2 52 0 0.4"])
    rows.append("verified 0")
    return [r.split() for r in rows]


def test_pool_stream_freeze_and_tamper(tmp_path):
    (tmp_path / "probe").write_bytes(b"synthetic")
    info = dict(sha=digest(tmp_path / "probe"), bridge=pools.BRIDGE)
    m = pools.manifest(info)
    assert len(m["teacher"]) == 144
    for start, _ in STUDIES.values():
        assert set(m["teacher"]).isdisjoint(teachers(start))
    c = view()
    for k in range(3):
        (q,) = pools.requests([c], k)
        fields = q.split()
        assert fields[:4] == [str(c["seed"]), "53", "pools", "1"]
        assert [int(f) >> 48 for f in fields[4:6]] == [0xDCB5 + k, 0xDCB8 + k]
        assert fields[6:] == ["16", "2", "2", "0.05", "0.5"]
    put(tmp_path / "probe.json", info)
    put(tmp_path / "freeze.json", m)
    pin = digest(tmp_path / "freeze.json")
    assert pools.frozen(tmp_path, pin) == info
    (tmp_path / "probe").write_bytes(b"changed")
    with pytest.raises(ValueError, match="identity"):
        pools.frozen(tmp_path, pin)


def test_control_sampler_calls_include_shared_root_once():
    row = pool_checks.parse(view(), fixture())
    assert row["calls"]["continuous"]["direct"] == 25
    assert row["calls"]["block0"]["sample_calls"] == 1
    assert row["calls"]["control4"]["sample_calls"] == 2
    assert row["menus"]["points"][54] == (1, 0.6)


@pytest.mark.parametrize(
    "line,field,value",
    [
        (3, 1, "8"),
        (6, 6, "1111111111111111"),
        (1, 9, "1"),
        (3, 10, "1"),
        (7, 3, "99"),
        (1, 7, "99"),
        (8, 2, "1"),
        (9, 3, "54"),
        (10, 4, "inf"),
        (18, 4, "2"),
        (20, 5, "0.5"),
        (-1, 1, "1"),
    ],
)
def test_pool_fail_closed(line, field, value):
    rows = fixture()
    rows[line][field] = value
    with pytest.raises(ValueError):
        pool_checks.parse(view(), rows)
