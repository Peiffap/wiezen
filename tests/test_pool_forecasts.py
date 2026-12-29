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


def test_matched_losses_work_and_repeat_persistence():
    from experiments.mechanism.pool_report import summary, table

    c = dict(
        view(),
        visits=500,
        choice=52,
        actor_repeats=[dict(choice=i, visits=50) for i in [54, 54, 52]],
    )
    c["pools"] = [pool_checks.parse(c, fixture()) for _ in range(3)]
    for p in c["pools"]:
        p["menus"]["points"] = {54: (1, 0.9), 52: (0, 0.1)}
    games = [
        dict(actions=[53, 52], visits=1000, retained=True, end="Play", exchanges=0)
    ]
    s = summary(games, [c])
    assert s["work"]["total"] == 1000 + 500 + 150 + 3 * 700
    assert s["work"]["per_view"]["first"]["mean"] == 300
    assert s["work"]["reset_over_continuous"]["mean"] == 4
    assert s["original"]["changes"]["probabilities"]["brier"]["mean"] == pytest.approx(
        0.36 - 0.81
    )
    assert s["repeats"]["changes"]["probabilities"]["brier"]["mean"] == pytest.approx(
        (2 * (0.16 - 0.01) + 0.36 - 0.81) / 3
    )
    assert s["repeats"]["favorites"]["points"]["mistaken_above"] == 3
    assert s["repeats"]["favorites"]["points"]["all_three_above"] == 1
    assert "No supported" in "\n".join(table(s))
    assert "No eligible" in "\n".join(table(summary(games, [])))
    for p in c["pools"]:
        for r in p["calls"].values():
            r.update(visits=0, invite=0, accept=0, direct=0)
    w = summary(games, [c])["work"]
    assert w["zero_denominators"] == 1 and w["reset_over_continuous"] is None


def test_cross_hand_and_leave_one_out_weights():
    from experiments.mechanism.pool_report import summary, table

    offers = []
    for i, choice in enumerate([52, 54, 52]):
        c = dict(
            view(),
            cluster=i,
            choice=choice,
            visits=100,
            actor_repeats=[dict(choice=choice, visits=10)] * 3,
        )
        c["pools"] = [pool_checks.parse(c, fixture()) for _ in range(3)]
        offers.append(c)
    offers.append(dict(offers[0], turn=2, prefix=[53, 52]))
    s = summary([], offers)
    assert s["original"]["observed"]["mean"] == pytest.approx(1 / 3)
    assert s["original"]["rank"]["rates"] == [0.5] * 4
    assert s["original"]["changes"]["probabilities"]["brier"]["leave_one"] == [0, 0]
    assert "Matched ranks" in "\n".join(table(s))


def test_native_pool_smoke():
    """Read the standalone native fixture before admitting a study binary."""
    import os
    from pathlib import Path

    folder = os.environ.get("WIEZEN_POOL_SMOKE")
    if not folder:
        pytest.skip(
            "Set WIEZEN_POOL_SMOKE to the isolated pool.in and pool.out directory"
        )
    from experiments.ordered_measure import blocks, header
    from wiezen_core import _wiezen_core as native

    root = Path(folder)
    requests = (root / "pool.in").read_text().splitlines()
    exports = blocks((root / "pool.out").read_text().splitlines())
    for i, (prefix, request, rows) in enumerate(
        zip(([53], [53, 52, 52]), requests, exports, strict=True)
    ):
        csv = ",".join(map(str, prefix))
        assert request == f"0 {csv} pools 1 {800 + i} {900 + i} 16 2 2 0.05 0.5"
        replay, actor, legal, phase, _, played, obs = native.position_view(0, prefix)
        assert replay == prefix and played == 0 and 54 in legal
        c = dict(actor=actor, legal=legal, phase=phase, observation=obs)
        header(c, rows)
        calls = pool_checks.parse(c, rows)["calls"]
        bank = calls["continuous"]
        assert bank["nested_worlds"] == sum(
            calls[g]["nested_worlds"] for g in pool_checks.GROUPS
        )
        print(
            obs,
            actor,
            len(legal),
            bank["ticket"],
            bank["visits"],
            calls["control4"]["visits"],
        )
