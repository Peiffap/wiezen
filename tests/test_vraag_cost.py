"""Synthetic Vraag cost controls only. Never invoke a probe."""

import pytest

from experiments.mechanism import vraag_checks as checks
from experiments.mechanism import vraag_controls as controls
from experiments.mechanism import vraag_cost as cost
from experiments.mechanism import vraag_panel as panel


def sample(count=1, price=10, index=0):
    v = dict(
        actor=0,
        declared=False,
        observation="0" * 16,
        events=[(0, 53, [52, 53]), (1, 52, [52, 54])],
    )
    menu = 0
    for x in (52, 54):
        menu = ((menu ^ x) * 0x100000001B3) & panel.MASK
    lines = [
        f"case {index} Auction {'0' * 16} 0 1 1 0",
        "event 0 - 0 53 own - 52 53",
        f"event 1 0 1 52 include {panel.event_key(price, 1)} 52 54",
    ]
    for q in range(count):
        lines.append(f"row {index} {q} {q:016x} {q % 16} 2 3 2 {'a' * 16}")
        for arm, flip in (("A", 0), ("I", 0), ("C", (q ^ 2) & 3), ("B", 0)):
            lines.append(
                f"arm {index} {q} {arm} {flip} 10 8 3 2 8 0 {'a' * 16} {'b' * 16} {'c' * 16} {menu:016x}"
            )
    lines.append(f"end {index} {count} {40 * count}")
    return lines, v


def test_block_and_complements():
    rows, v = sample(16)
    data = checks.bank(iter(rows), 0, v, 10, 16, {})
    assert data["eligible"] and data["visits"] == 640
    assert data["stats"]["C_complements"] == 8
    assert data["stats"]["I_complements"] == 0
    assert data["stats"]["non_ties"] == 32
    assert data["stats"]["I_flips"] == 0


@pytest.mark.parametrize(
    ("i", "old", "new"),
    [
        (0, "1 1 0", "1 - -"),
        (1, "52 53", "53 52"),
        (1, "own -", "own 0"),
        (2, "52 54", "52 55"),
        (2, "include ", "include 3"),
        (3, "2 3 2", "2 3 4"),
        (5, "I 0", "I 1"),
        (6, "C 2", "C 0"),
        (7, "B 0", "B 2"),
        (6, "a" * 16, "b" * 16),
        (5, "b" * 16, "c" * 16),
        (4, "8 3 2", "3 3 2"),
        (4, "8 3 2", "8 9 2"),
        (4, "8 0 ", "8 2 "),
        (8, "40", "30"),
    ],
)
def test_corrupt_rows(i, old, new):
    rows, v = sample()
    assert old in rows[i]
    rows[i] = rows[i].replace(old, new)
    with pytest.raises(ValueError):
        checks.bank(iter(rows), 0, v, 10, 1, {})


def test_balance_and_repeat_identity():
    rows, v = sample(16)
    rows[8] = rows[8].replace(" 1 2 3 2 ", " 5 2 3 2 ")
    with pytest.raises(ValueError, match="block"):
        checks.bank(iter(rows), 0, v, 10, 16, {})
    base = {}
    rows, v = sample()
    checks.bank(iter(rows), 0, v, 10, 1, base)
    rows, v = sample(price=11, index=1)
    with pytest.raises(ValueError, match="Replayed A pricing"):
        checks.bank(iter(rows), 1, v, 11, 1, base)
    for i in (4, 5, 6):
        rows[i] = rows[i].replace("a" * 16, "d" * 16)
    checks.bank(iter(rows), 1, v, 11, 1, base)
    rows[3] = rows[3].replace("a" * 16, "b" * 16)
    with pytest.raises(ValueError, match="across repeats"):
        checks.bank(iter(rows), 1, v, 11, 1, base)


def test_no_exposure_nested_changes_only_with_flip():
    rows, v = sample()
    rows[6] = rows[6].replace("b" * 16, "f" * 16)
    checks.bank(iter(rows), 0, v, 10, 1, {})
    rows[6] = rows[6].replace("C 2", "C 0")
    rows[3] = rows[3].replace(" 2 3 2 ", " 2 0 0 ")
    with pytest.raises(ValueError, match="unflipped"):
        checks.bank(iter(rows), 0, v, 10, 1, {})


def test_gate_boundaries_and_empty_groups():
    strong = dict(
        views=20,
        exposed_hands=4,
        exposed_views=4,
        A_visits=100,
        I_visits=95,
        C_visits=105,
    )
    assert all(checks.gate(strong).values())
    for key, value, arm in [
        ("views", 21, "exposure"),
        ("exposed_hands", 3, "exposure"),
        ("I_visits", 94, "I"),
        ("C_visits", 106, "C"),
    ]:
        result = checks.gate({**strong, key: value})
        assert [k for k, x in result.items() if not x] == [arm]
    empty = checks.summarize([], [])
    assert not empty["passed"] and empty["groups"]["strong-1"]["ratios"]["I"] is None
    assert len(empty["groups"]) == 15


def test_exposure_union_counts_distinct_hands_and_both_redraws():
    views = [
        dict(cluster=1, world=w, generator=g)
        for w, g in [(0, "strong"), (0, "shallow"), (0, "public"), (1, "strong")]
    ]
    repeat = [
        dict(
            eligible=True,
            stats=dict(non_ties=n, A_visits=100, I_visits=95, C_visits=105),
        )
        for n in (0, 0, 1, 1)
    ]
    report = checks.summarize(views, [repeat] * 4)
    s = report["groups"]["strong"]
    assert s["exposed_hands"] == 1 and s["exposed_views"] == 2 and s["views_2"] == 1
    assert s["A_visits"] == 800 and s["ratios"] == {"I": 0.95, "C": 1.05}
    assert report["common_hands"]["all"] == [15, 1, 0]
    assert not report["passed"]


def test_shared_budget_and_partial_costs():
    log = "charged 12 8\ntest result: ok. 1 passed; 0 failed;"
    assert controls.charge(log, 20) == 12
    for text in (log * 2, log.replace("12", "11"), "charged 12 8"):
        with pytest.raises(ValueError):
            controls.charge(text, 20)
    failed = cost.failure("case 7 ordinal 9 arm I used 11 visit cap exceeded by 3", 8)
    assert failed == dict(
        case=7,
        repeat=3,
        proposal=9,
        arm="I",
        partial=11,
        total=cost.LIMIT + 3,
        overshoot=3,
    )
    assert cost.failure(log, 20)["partial"] == 12
    assert cost.failure("cut after 5 visits", 8)["partial"] == 5
    assert cost.failure("", 8)["total"] is None
    assert cost.failure("visit cap exhausted before next call", 8)["partial"] == 8


def test_synthetic_streams_and_exclusions(monkeypatch):
    from experiments import vraag_history

    monkeypatch.setattr(panel, "BASE", 0x1234)
    jobs = list(panel.designs())
    assert len(jobs) == 96
    assert len({j["token"] for j in jobs}) == 32
    assert [int(jobs[i]["token"].split("@")[1]) for i in range(0, 24, 6)] == [
        5,
        6,
        4,
        7,
    ]
    assert panel.slot(jobs[-1]) == 95
    for v in (0, 1, 95):
        roots = [panel.seeds(v, r) for r in range(4)]
        assert len(set(b for b, *_ in roots)) == 1
        assert len({p for _, p, *_ in roots}) == 4
        for r, (_, _, perm, iid) in enumerate(roots):
            assert (perm & ((1 << 48) - 1)) == 8 * (4 * v + r)
            assert iid - perm == 1 << 48
    assert vraag_history.reservation_id(panel.reservation())["count"] == 226640
    with pytest.raises(ValueError, match="Duplicate"):
        vraag_history.reservation_id([77, 77])


def test_serial_manifest_and_budget(tmp_path, monkeypatch):
    from experiments.ordered_study import files

    probe = tmp_path / "probe"
    probe.write_bytes(b"synthetic")
    info = {"sha": files.digest(probe), "harness": "synthetic"}
    files.put(tmp_path / "probe.json", info)
    folder = tmp_path / "bank"
    folder.mkdir()

    def fake(cmd, env, stdout, **kw):
        assert cmd[2] == "table::ordered_probe::vraag::cost"
        assert env["WIEZEN_VISIT_CAP"] == "21" and "WIEZEN_PRICES_OUTPUT" not in env
        assert env["RAYON_NUM_THREADS"] == "1"
        (folder / "bank.out").write_text("synthetic\n")
        stdout.write("charged 17 4\ntest result: ok. 1 passed; 0 failed;\n")

    monkeypatch.setenv("WIEZEN_PRICES_OUTPUT", "inherited")
    monkeypatch.setattr(files.subprocess, "run", fake)
    monkeypatch.setattr(files, "revision", lambda: info["harness"])
    files.run(tmp_path, folder, "bank", ["synthetic"], cap=21)
    assert cost.verify_stage(folder, "bank", info, ["synthetic"], 21) == 17
    with pytest.raises(ValueError):
        cost.verify_stage(folder, "bank", info, ["synthetic"], 22)
    with pytest.raises(ValueError):
        cost.verify_stage(folder, "bank", info, ["changed"], 21)
    with pytest.raises(ValueError):
        files.run(tmp_path, folder, "bank", ["synthetic"], cap=21)


def test_teacher_reference_and_shared_prefix(monkeypatch):
    monkeypatch.setattr(panel, "BASE", 0x1234)
    rows = []
    for i, job in enumerate(panel.designs()):
        rows.append(f"observer {i} {job['cluster'] % 4} 3 38 - -")
        for j in range(4):
            n = (192, 12, 0)[i % 3]
            rows.append(
                f"step {i} {j} Auction {j:016x} {j} 2 {job['bid'] + j} 52 0 {n} 0 Auction 53,52 2 0 0 0 0"
            )
        rows.append(f"end {i} Done Redeal")
    games, views, counts = panel.trajectories("\n".join(rows))
    assert len(games) == counts["redeals"] == 96
    assert len(views) == 72 and views[0]["events"] == [(0, 52, [53, 52])]
    assert panel.slot(views[0]) == 6
    rows[7] = rows[7].replace("53,52", "54,52")
    with pytest.raises(ValueError, match="Changed shared frame"):
        panel.trajectories("\n".join(rows))


def test_incomplete_arm_cost_preserves_exact_spend_and_stops(tmp_path, monkeypatch):
    from experiments.ordered_study.files import digest, put, read

    def faux(stage, folder, kind, commands, cap):
        assert kind == "mechanism" and commands == ["synthetic"] and cap == cost.LIMIT
        (folder / "mechanism.log").write_text("visit cap exceeded by 1")
        raise ValueError("aborted")

    probe = tmp_path / "probe"
    probe.write_bytes(b"synthetic")
    inv = tmp_path / "inventory.json"
    put(inv, {})
    monkeypatch.setattr(cost, "PROBE", digest(probe))
    monkeypatch.setattr(cost, "EXCLUSIONS", digest(inv))
    monkeypatch.setattr(cost, "inputs", lambda: ["synthetic"])
    monkeypatch.setattr(cost, "clean", lambda: "synthetic")
    monkeypatch.setattr(cost, "run", faux)
    info = dict(
        harness="synthetic",
        revision=cost.SOURCE,
        sha=cost.PROBE,
        compiler=cost.COMPILER,
    )
    put(tmp_path / "probe.json", info)
    put(
        tmp_path / "freeze.json",
        dict(
            inventory=cost.EXCLUSIONS, probe=info, inputs=cost.inputs(), cap=cost.LIMIT
        ),
    )
    pin = digest(tmp_path / "freeze.json")
    with pytest.raises(ValueError, match="aborted"):
        cost.execute(tmp_path, pin, False)
    assert read(tmp_path / "incomplete.json")[0]["total"] == cost.LIMIT + 1
    assert (
        not (tmp_path / "complete.json").exists() and not (tmp_path / "bank").exists()
    )
    with pytest.raises(ValueError, match="registration"):
        cost.execute(tmp_path, pin, False)


@pytest.mark.parametrize(
    ("old", "new"), [("b" * 16, "e" * 16), ("c" * 16, "d" * 16), (" 10 8 ", " 10 7 ")]
)
def test_same_nonzero_orientation_requires_identical_trace(old, new):
    rows, v = sample()
    # Different words, identical choices on both non-tied slots.
    rows[3] = rows[3].replace(" 2 3 2 ", " 4 3 2 ")
    rows[5] = rows[5].replace("I 0", "I 2")
    checks.bank(iter(rows), 0, v, 10, 1, {})
    rows[6] = rows[6].replace(old, new)
    with pytest.raises(ValueError, match="identical orientations"):
        checks.bank(iter(rows), 0, v, 10, 1, {})


def test_removed_attempts_in_every_arm_and_declaration_exception():
    rows, v = sample()
    for i in range(4, 8):
        rows[i] = rows[i].replace(" 8 0 ", " 0 0 ")
    with pytest.raises(ValueError, match="Missing ace-limit"):
        checks.bank(iter(rows), 0, v, 10, 1, {})

    def arm(attempts, fallbacks, declared=False):
        fields = rows[4].split()
        fields[9:11] = [str(attempts), str(fallbacks)]
        return checks.arm_work(
            iter([" ".join(fields)]), 0, 0, "A", 0, fields[-1], 1, declared
        )

    arm(0, 0, True)
    with pytest.raises(ValueError, match="declaration"):
        arm(8, 0, True)
    arm(15, 1)
    with pytest.raises(ValueError, match="Missing ace-limit"):
        arm(14, 1)
