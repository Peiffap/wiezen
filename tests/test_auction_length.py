"""Synthetic wire checks only. These tests never invoke a probe."""

import hashlib
import math
from pathlib import Path

import pytest

from experiments.mechanism import length_checks as checks
from experiments.mechanism import length_cost as cost
from experiments.mechanism import length_history as history
from experiments.mechanism import length_panel as panel
from experiments.ordered_study import files
from rl.measurement import digest


def test_frozen_design():
    jobs = cost.teacher_jobs()
    assert len(jobs) == 48
    assert (
        hashlib.sha256(("\n".join(jobs) + "\n").encode()).hexdigest()
        == "79e7e2cec651eeab7151aa1b9336481f532dd23cd190f3d6f36e1e4ce6fab42f"
    )
    assert [s.split("@")[1] for s in jobs[::3]] == ["5", "6", "4", "7"] * 4
    assert history.record(panel.reservation(), set()) == dict(
        count=325296,
        sha256="e7a08eb3646d3218deecfae8bb6826afab2f2f4a9cf4558495da0a3d0e1ef6aa",
    )
    assert [i for i in range(16) if 4 in panel.repetitions(i)] == list(range(4))
    pairs = [panel.seeds(191, r) for r in range(5)]
    assert len({p[1] for p in pairs}) == 5
    assert pairs[1][0] != pairs[0][0] == pairs[2][0] == pairs[3][0] == pairs[4][0]


@pytest.mark.parametrize("mask", [0, panel.ALIAS, history.V2])
def test_exclude_earlier_keys_and_skipped_positions(mask):
    seed = panel.event_key(panel.seeds(0, 0)[1], 255)
    with pytest.raises(ValueError, match="overlap"):
        history.record(panel.reservation(), set(), {seed ^ mask})
    with pytest.raises(ValueError, match="Duplicate"):
        history.record([seed, seed], set())


def test_prior_lead_keys_include_stopped_requests():
    seen = set()
    for args, digest_prefix in [
        ((0xDD00, 16, 128, 4, 12), "5214e286"),
        ((0xDD20, 16, 64, 1, 1), "5922d02c"),
        ((0xDD30, 144, 64, 1, 1), "2ff87240"),
    ]:
        assert history.record(history.old_leads(*args), seen)["sha256"].startswith(
            digest_prefix
        )
    assert len(seen) == 599379


def teacher_rows():
    for i, job in enumerate(panel.designs()):
        obs = job["cluster"] % 4
        yield f"observer {i} {obs} 3 19 - -"
        yield f"step {i} 0 Auction a 0 1 - 52 0 0 0 Auction 52 1 0 0 0 0"
        if obs == 1:
            yield f"step {i} 1 Play b 1 2 {job['play']} 6 80 12 0 C 6,7 2 1 0 0 0"
            yield f"end {i} Done C"
        else:
            yield f"end {i} Done Redeal"


def test_support_including_missing_stages_and_shared_prefix():
    wire = "\n".join(teacher_rows())
    games, views, coverage = panel.trajectories(wire)
    assert len(games) == 48 and len(views) == 12
    assert all(
        c["stages"] == ["first", "void"] and c["events"] == [(0, 52)] for c in views
    )
    assert coverage["strong-2"]["overlap"] == 4
    assert coverage["public-3"]["redeals"] == 4 and coverage["public-3"]["void"] == 0
    inputs = list(panel.requests(views, 0))
    assert len(inputs) == 24 and len(list(panel.requests(views, 2))) == 6
    assert inputs[0].split()[:-1] == inputs[1].split()[:-1]
    assert [line.split()[-1] for line in inputs[:2]] == ["0.5", "1"]
    for corrupted in (
        wire.replace("observer 0 0", "observer 0 1"),
        wire.replace("52 0 0 0 Auction", "52 5 0 0 Auction"),
        wire.rsplit("\n", 1)[0],
    ):
        with pytest.raises(ValueError):
            panel.trajectories(corrupted)


def fixture(m=2):
    return dict(
        observation="a",
        actor=0,
        phase="bid",
        prefix=[52] * (m + 1),
        events=[(j, 52) for j in range(m + 1)],
        menus=[[52, 53] for _ in range(m + 1)],
        stages=["later"],
        cluster=0,
        generator="strong",
    )


def rows(m, power):
    price = panel.seeds(0, 0)[1]
    yield f"case {int(power)} Auction a"
    logs = []
    for i, probability in enumerate((0.4, 0.8)):
        yield f"key {i} 0 -"
        yield f"event {i} 0 0 52 own 0000000000000000 0 0 0 52 53"
        factor = math.log(probability)
        for j in range(1, m + 1):
            yield f"key {i} {j} {panel.event_key(price, j)}"
            yield f"event {i} {j} {j} 52 include 0000000000000001 {factor} 4 7 52:0:{probability} 53:2:{1 - probability}"
        logs.append(m * factor / max(1, m) ** power)
        yield f"world {i} {i:016x} 0 {logs[-1]} {m * 4} {3 if m else 0} {m * 4} {m * 7}"
    yield "support 0 2 2"
    for arm in "AUB":
        shift = max(logs) if arm == "B" else 0
        low = math.exp(logs[0] - shift) if arm == "B" else 1
        total = low + 1
        sq = low**2 + 1
        yield f"mass {arm} {shift} {total} {sq} {1 / total} {total**2 / sq} 2 0"
        yield f"owner {arm} 0 0 {1 / total} {low / total} 0"
        for seat in (1, 2, 3):
            for name, n in (("T", 14), ("H", 38)):
                bins = " ".join(f"{j}:{int(j == 0)}" for j in range(n))
                yield f"forecast {arm} {seat} {name} {bins}"


def audit(m=2, change=lambda lines: lines):
    wire = [list(line.split() for line in rows(m, p)) for p in (0.5, 1)]
    for block in wire:
        change(block)
    return checks.pair(fixture(m), *wire, panel.seeds(0, 0)[1], count=2)


@pytest.mark.parametrize("m", [0, 1, 2])
def test_skips_absolute_indices_and_nonconstant_weights(m):
    n, work = audit(m)
    assert n == m
    assert work == dict(
        A_worlds=8 * m,
        A_visits=6 if m else 0,
        B_worlds=8 * m,
        B_visits=14 * m,
        visits=(6 if m else 0) + 14 * m,
    )


@pytest.mark.parametrize(
    "row,field,value",
    [
        ("key", 3, "0"),
        ("event", 3, "3"),
        ("event", 8, "0"),
        ("event", 10, "52:nan:0.4"),
        ("world", 8, "15"),
        ("world", 5, "-1"),
        ("world", 5, "7"),
        ("world", 5, "0"),
        ("owner", 2, "52"),
        ("forecast", 4, "0:0"),
    ],
)
def test_shared_corruption_cannot_pass_by_pair_equality(row, field, value):
    def edit(lines):
        for r in lines:
            if r[0] == row and (row not in ("key", "event") or r[2] == "1"):
                r[field] = value

    with pytest.raises(ValueError):
        audit(change=edit)


def test_paired_work_bills_both_calls_and_refuses_partial_pair(monkeypatch):
    def pair_two(c, left, right, seed):
        return original(c, left, right, seed, 2)

    original = checks.pair
    monkeypatch.setattr(checks, "pair", pair_two)
    lines = list(rows(2, 0.5)) + list(rows(2, 1))
    costs, detail = checks.paired_work([fixture()], 0, lines, {})
    assert sum(x["visits"] for x in costs) == 68 and detail["pairs"] == 1
    assert detail["B_worlds"] == 32
    with pytest.raises(ValueError, match="Partial"):
        checks.paired_work([fixture()], 0, rows(2, 0.5), {})
    with pytest.raises(ValueError, match="paired controls"):
        checks.paired_work(
            [fixture()],
            0,
            [
                s.replace("52:0:0.4", "52:1:0.4") if i == 4 else s
                for i, s in enumerate(lines)
            ],
            {},
        )
    with pytest.raises(ValueError, match="Wrong combined"):
        checks.paired_work(
            [fixture()],
            0,
            list(rows(2, 0.5)) + [s.replace("case 0", "case 1") for s in rows(2, 0.5)],
            {},
        )


OK = "charged 12 8\ntest result: ok. 1 passed; 0 failed; 0 ignored"


def test_success_failure_and_post_run_rejection():
    assert cost.charge(OK, 20) == 12
    for log in (
        "",
        OK + "\ncharged 12 8",
        OK.replace("12", "1"),
        OK.replace("1 passed", "11 passed"),
    ):
        with pytest.raises(ValueError):
            cost.charge(log, 20)
    assert (
        cost.interrupted("visit cap exceeded by 7", 20)["total_cost"] == cost.LIMIT + 7
    )
    assert cost.interrupted(OK, 20)["total_cost"] == cost.LIMIT - 8
    assert (
        cost.interrupted("failed after 8 visits", 20)["total_cost"] == cost.LIMIT - 12
    )
    assert cost.interrupted("interrupted", 20)["total_cost"] is None
    assert cost.interrupted("", 0)["total_cost"] == cost.LIMIT


def test_synthetic_ledger_no_native_process(tmp_path, monkeypatch):
    root = tmp_path / "study"
    root.mkdir()
    probe = root / "probe"
    probe.write_text("test-only stub")
    info = dict(harness="abc", sha=digest(probe))
    files.put(root / "probe.json", info)
    files.put(root / "inventory.json", {})
    files.put(
        root / "freeze.json",
        dict(
            probe=info,
            inputs=cost.teacher_jobs(),
            cap=cost.LIMIT,
            inventory=digest(root / "inventory.json"),
        ),
    )
    pin = digest(root / "freeze.json")
    monkeypatch.setattr(cost, "clean", lambda: "abc")
    monkeypatch.setattr(files, "revision", lambda: "abc")
    monkeypatch.setenv("WIEZEN_EVENT_KEYS", "1")
    monkeypatch.setenv("WIEZEN_PRICE_CUT", "3")
    budgets = []

    def fake(cmd, env, stdout, **kwargs):
        kind = "bank" if "WIEZEN_ORDERED_INPUT" in env else "mechanism"
        assert ("WIEZEN_EVENT_KEYS" in env) == (kind == "bank")
        assert "WIEZEN_PRICE_CUT" not in env and "WIEZEN_PRICES_OUTPUT" not in env
        assert cmd[2] == files.CAPPED_DRIVERS[kind]
        balance = int(env["WIEZEN_VISIT_CAP"])
        budgets.append(balance)
        Path(
            env[
                "WIEZEN_ORDERED_OUTPUT" if kind == "bank" else "WIEZEN_MECHANISM_OUTPUT"
            ]
        ).write_text("stub")
        print(OK.replace("12 8", f"12 {balance - 12}"), file=stdout)

    monkeypatch.setattr(files.subprocess, "run", fake)

    def verify(audit):
        book = cost.Ledger(root, pin, audit)
        for name in ("mechanism", "bank"):
            book.stage(name, name, ["stub"], lambda f: ([dict(visits=12)], {}))
        return book.finish()

    assert verify(False) == verify(True)
    assert budgets == [cost.LIMIT, cost.LIMIT - 12]
    with pytest.raises(ValueError, match="Completed"):
        verify(False)
    (root / "bank/bank.out").write_text("different")
    with pytest.raises(ValueError, match="Changed stage"):
        verify(True)


def test_extra_pricing_streams_require_original_proposals_and_u():
    block = [line.split() for line in rows(2, 0.5)]
    saved = {}
    checks.check_repeat(saved, fixture(), 0, block)
    checks.check_repeat(saved, fixture(), 2, block)
    for name in ("world", "owner"):
        corrupted = [line.copy() for line in block]
        next(r for r in corrupted if r[0] == name and (name == "world" or r[1] == "U"))[
            2
        ] = "changed"
        checks.check_repeat(saved, fixture(), 1, corrupted)
        with pytest.raises(ValueError, match="first-bank"):
            checks.check_repeat(saved, fixture(), 3, corrupted)


def test_fixed_bypass_must_be_unpriced_and_have_no_predictions():
    wire = """case 2 Auction a
key 0 0 -
event 0 0 0 52 fixed 0000000000000000 0 0 0 52
key 0 1 -
event 0 1 1 52 fixed 0000000000000000 0 0 0 52
world 0 0000000000000000 0 0 0 0 0 0
support 2 1 1
mass A 0 1 1 1 1 1 0
mass U 0 1 1 1 1 1 0
mass B 0 1 1 1 1 1 0"""
    block = [r.split() for r in wire.splitlines()]
    checks.fixed_control(block, 2)
    with pytest.raises(ValueError):
        checks.fixed_control(block + [["forecast"]], 2)
    block[3][-1] = "7"
    with pytest.raises(ValueError):
        checks.fixed_control(block, 2)


@pytest.mark.parametrize("event", ["own", "include"])
@pytest.mark.parametrize("change", ["reorder", "replace", "remove"])
def test_identical_wrong_menus_in_both_exponents(event, change):
    def edit(lines):
        for r in lines:
            if r[0] == "event" and r[5] == event:
                if change == "reorder":
                    r[10:] = reversed(r[10:])
                elif change == "replace":
                    r[11] = r[11].replace("53", "999", 1)
                else:
                    r.pop()

    with pytest.raises(ValueError, match="Changed teacher menu"):
        audit(change=edit)


def test_reference_may_price_at_zero_visits_but_must_draw():
    def edit(lines):
        for row in lines:
            if row[0] == "world":
                row[6] = "0"

    assert audit(change=edit)[1]["A_visits"] == 0


@pytest.mark.parametrize("column,value", [(3, "-1"), (5, "4"), (6, "1")])
def test_empty_reference_history_neutral_in_both_banks(column, value):
    def edit(lines):
        for row in lines:
            if row[0] == "world":
                row[column] = value

    with pytest.raises(ValueError, match="Reference work"):
        audit(m=0, change=edit)
