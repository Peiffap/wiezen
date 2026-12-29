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
    jobs = [r["text"] for r in panel.designs(panel.PILOT)]
    assert len(jobs) == 48
    assert (
        hashlib.sha256(("\n".join(jobs) + "\n").encode()).hexdigest()
        == "79e7e2cec651eeab7151aa1b9336481f532dd23cd190f3d6f36e1e4ce6fab42f"
    )
    assert [s.split("@")[1] for s in jobs[::3]] == ["5", "6", "4", "7"] * 4
    assert history.record(panel.reservation(panel.PILOT), set()) == dict(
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
    assert len(games) == 576 and len(views) == 144
    assert all(
        c["stages"] == ["first", "void"] and c["events"] == [(0, 52)] for c in views
    )
    assert coverage["hands"]["strong-2"]["first"] == [0, 0, 24]
    assert coverage["hands"]["common-3"]["first"] == [24, 0, 0]
    assert coverage["hands"]["common-2"]["first"] == [0, 0, 24]
    coverage = coverage["trajectories"]
    assert coverage["strong-2"]["overlap"] == 48
    assert coverage["public-3"]["redeals"] == 48 and coverage["public-3"]["void"] == 0
    inputs = list(panel.requests(views, 0))
    assert len(inputs) == 288 and len(list(panel.requests(views, 2))) == 72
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
        world=0,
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
    monkeypatch.setattr(history, "PROBE", digest(probe))
    info = dict(harness="abc", sha=digest(probe), revision=history.SOURCE)
    files.put(root / "probe.json", info)
    files.put(root / "inventory.json", {})
    files.put(
        root / "freeze.json",
        dict(
            probe=info,
            inputs=cost.teacher_jobs(),
            design=panel.STUDY._asdict(),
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


def test_assessment_frames_distinct_redraws_and_independent_offsets():
    jobs = cost.teacher_jobs()
    assert len(jobs) == 576 and cost.LIMIT == 36_000_000_000
    assert (
        hashlib.sha256(("\n".join(jobs) + "\n").encode()).hexdigest()
        == "389d8ca6fe2f66ef9f0a7645cd5f05b50ba51797725509d0140c23c08d6d2236"
    )
    for i in range(96):
        for w in range(2):
            f = 2 * i + w
            rows = jobs[3 * f : 3 * f + 3]
            token = f"{(0xDD50 << 48) + i}@{(5, 6, 4, 7)[i % 4]}@{(0xDD51 << 48) + f}"
            assert rows == [
                f"{token} {(0xDD52 << 48) + 256 * f} {n} 4 {a} 12 256 {(0xDD53 << 48) + 256 * f}"
                for n, a in ((192, "A"), (12, "A"), (12, "UniformLegal"))
            ]
            c = dict(fixture(), cluster=i, world=w)
            assert panel.slot(c) == 12 * f
            assert panel.seeds(panel.slot(c), 0) == (
                (0xDD54 << 48) + 12 * f,
                (0xDD56 << 48) + 12 * f,
            )
            assert len(panel.repetitions(i)) == (5 if i % 16 < 4 else 2)


def test_assessment_reservation_digest():
    h = hashlib.sha256()
    for count, seed in enumerate(panel.reservation(), start=1):
        h.update(seed.to_bytes(8, "big"))
    assert count == 3903456
    assert (
        h.hexdigest()
        == "1afbc7dcc89bdc11b1da7598c3330d7dcdc314b425eb360c61bce367a8d9f577"
    )


def test_frame_identity_observer_across_redraws_and_all_actors_within_redraw():
    wire = "\n".join(teacher_rows())
    for i in (1, 3, 7):
        broken = wire.replace(f"step {i} 0 Auction a ", f"step {i} 0 Auction altered ")
        with pytest.raises(ValueError, match="shared prefix"):
            panel.trajectories(broken)
    # New hidden hands can change another actor's view across redraws.
    changed = wire
    for i in (9, 10, 11):
        changed = changed.replace(
            f"step {i} 0 Auction a ", f"step {i} 0 Auction other "
        )
    panel.trajectories(changed)


def test_empty_single_double_and_common_count_on_same_redraw():
    games = [dict(r, stages=[]) for r in panel.designs()]
    for g in games:
        if g["cluster"] == 0 and g["world"] == (g["generator"] == "strong"):
            g["stages"] = ["first"]
        if g["cluster"] == 4:
            g["stages"] = ["first"]
        if g["cluster"] == 8 and g["world"] == 1:
            g["stages"] = ["first"]
    out = panel.support(games)
    assert out["strong-1"]["first"] == [21, 2, 1]
    assert out["common-1"]["first"] == [22, 1, 1]
    assert out["common-4"]["first"] == [24, 0, 0]


def test_frame_identity_catches_changed_actor_at_shared_prefix():
    wire = "\n".join(teacher_rows())
    with pytest.raises(ValueError, match="shared prefix"):
        panel.trajectories(wire.replace("step 7 1 Play b 1", "step 7 1 Play b 2"))


def test_pilot_requests_are_all_mandatory_without_reading_predictions(
    tmp_path, monkeypatch
):
    earlier = tmp_path / "old.in"
    earlier.write_text("prior case")
    requests = []
    entries = []
    for n in range(6):
        name = str(n)
        path = tmp_path / name / "bank.in"
        path.parent.mkdir()
        path.write_text(str(n))
        requests.append(path)
        entries.append(dict(kind="bank", name=name, hashes={"bank.in": digest(path)}))
    files.lines(tmp_path / "ledger.jsonl", entries)
    files.put(
        tmp_path / "inventory.json",
        dict(files=[digest(earlier)], reserved=history.PILOT_KEYS),
    )
    files.put(
        tmp_path / "freeze.json",
        dict(
            probe=dict(sha=history.PROBE, revision=history.SOURCE),
            inputs=[r["text"] for r in panel.designs(panel.PILOT)],
        ),
    )
    files.put(
        tmp_path / "complete.json",
        dict(
            ledger=digest(tmp_path / "ledger.jsonl"),
            freeze=digest(tmp_path / "freeze.json"),
        ),
    )
    for name in ("inventory", "freeze", "complete"):
        monkeypatch.setattr(
            history, "PILOT_" + name.upper(), digest(tmp_path / f"{name}.json")
        )
    assert history.pilot_inputs(tmp_path, [earlier]) == requests
    with pytest.raises(ValueError, match="exclusions"):
        history.pilot_inputs(tmp_path, [])
    requests[-1].write_text("changed")
    with pytest.raises(ValueError, match="Changed pilot input"):
        history.pilot_inputs(tmp_path, [earlier])
