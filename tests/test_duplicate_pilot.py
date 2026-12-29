"""Artificial integer sequences, transcripts and durations. No game or RNG calls."""

from dataclasses import replace
from io import StringIO

import pytest
from test_duplicate_wire import LOG, example

from experiments import duplicate_pilot as p

DEALS = [(i, 100 + i) for i in range(24)]
SUCCESS = f"test {p.EXPORT} ... ok\ntest result: ok. 1 passed; 0 failed;\n"


def export():
    for board, seed in DEALS:
        yield f"root {board} {seed} {200 + board}\n"
        for j in range(128):
            first = 1000 + (board * 128 + j) * 226

            def col(a, b):
                return ",".join(map(str, range(first + a, first + b)))

            yield f"key {board} {j} {first} {first + 1}\n"
            yield f"sweeps {board} {j} {first},{col(2, 33)} {col(33, 65)} {col(65, 97)}\n"
            yield f"events {board} {j} {first + 97} {col(98, 226)}\n"


@pytest.fixture(scope="module")
def plan():
    return p.register(
        DEALS, export(), SUCCESS, returncode=0, prior={999}, inventory_sha256="b" * 64
    )


def test_tiers_and_orders(plan):
    assert len(plan.slots_sha256) == 64 and len(plan.requests) == 48
    first = [r[2:4] == p.LOW for r in plan.requests[::2]]
    assert all(sum(first[i::6]) == 2 for i in range(6))
    assert all(sum(first[i : i + 6]) == 3 for i in range(0, 24, 6))
    for a, b in zip(plan.requests[::2], plan.requests[1::2], strict=True):
        assert a[:2] == b[:2] and a[4:] == b[4:] and {a[2:4], b[2:4]} == {p.LOW, p.HIGH}


@pytest.mark.parametrize(
    "old,new",
    [
        ("root 0 100 200", "root 1 100 200"),
        ("root 0 100 200", "root 0 100 999"),
        ("1000 1001", "1000 100"),
        ("1000 1001", "1000 999"),
        ("1000,1002", "1000,999"),
        ("1000,1002", "1003,1002"),
        ("1000,1002", "1000"),
        ("events 0 0", "events 0 1"),
        ("1224,1225", "1224,999"),
        ("1224,1225", "1224,1001"),
    ],
)
def test_export_corruption(old, new):
    from itertools import islice

    snippet = "".join(islice(export(), 4))
    assert old in snippet

    def damaged():
        yield from StringIO(snippet.replace(old, new))
        pytest.fail("Corrupt ordinal accepted")

    with pytest.raises(ValueError):
        p.register(
            DEALS,
            damaged(),
            SUCCESS,
            returncode=0,
            prior={999},
            inventory_sha256="b" * 64,
        )


def receipts(plan, reverse=False):
    for i, req in enumerate(plan.requests):
        cap = p.VISITS - 40 * i
        log = LOG.replace("40 0", f"40 {cap - 40}")
        text = example(request=req)
        for k, key in enumerate(plan.keys[i // 2][:3]):
            text = text.replace(f" {77 + k} 01", f" {key} 01")
        if reverse:
            text = text.replace("3 -1 -1 -1", "-3 1 1 1").replace(
                "-1 1 1 -1", "1 -1 -1 1"
            )
        start = i * p.SECOND
        yield p.Receipt(
            req,
            cap,
            StringIO(text),
            log,
            0,
            start,
            start + 20,
            start + 500,
            start + 1000,
        )


def read(plan, rows, end=48 * p.SECOND, load=2):
    quiet = dict(healthy=True, max_cpu=1, sum_cpu=load)
    return p.audit(
        plan,
        rows,
        approved=plan.pin(),
        end=end,
        readings=[(i * p.SECOND, quiet) for i in range(49)],
    )


def test_blinded_cost_and_complete_endpoint(plan):
    result = read(plan, receipts(plan))
    assert result == read(plan, receipts(plan, True))
    assert result["visits"] == 1920 and result["tier_visits"] == [960, 960]
    assert sum(group["visits"] for group in result["work"].values()) == 1920
    assert result["work"]["16/4 0 ordered_outer_v2 exchange"]["visits"] == 48
    assert sum(result["host_ns"].values()) == 48 * p.SECOND
    assert result["projected_visits"]["mean"] == 1260 * 40
    assert result["projected_visits"]["direct_boards"] == 1260
    assert not result["precision"]["paired_passes"]


def test_reject_incomplete_or_reordered(plan):
    with pytest.raises(ValueError):
        read(plan, list(receipts(plan))[:-1])
    for key in ("request", "cap", "launch"):
        rows = list(receipts(plan))
        rows[1] = replace(rows[1], **{key: getattr(rows[0], key)})
        with pytest.raises(ValueError):
            read(plan, rows)


def test_unregistered_call_and_cross_file_prefix_drift(plan):
    for old, bad in (
        ("1000 01", "1002 01"),
        ("0123456789abcdef", "1123456789abcdef"),
        ("2 7 - -", "1 7 - -"),
    ):
        rows = list(receipts(plan))
        for i in [0, 1] if old == "1000 01" else [1]:
            text = rows[i].stream.getvalue()
            assert old in text
            rows[i] = replace(rows[i], stream=StringIO(text.replace(old, bad)))
        with pytest.raises(ValueError):
            read(plan, rows)


def test_guards_and_failed_debit(plan):
    with pytest.raises(ValueError, match="ceiling"):
        read(plan, receipts(plan), end=p.HOST + 1)
    with pytest.raises(ValueError, match="quiet"):
        read(plan, receipts(plan), load=60)
    with pytest.raises(ValueError, match="coverage"):
        read(plan, receipts(plan), end=49 * p.SECOND)


@pytest.mark.parametrize(
    "data,message",
    [
        (
            "step 0 0 0 auction 1 4 52 7 0 0\nstopped 0 0 1 2 3 5 12 0 failed\n",
            "52 visits including 5",
        ),
        (
            "stopped 0 0 0 2 3 7999999961 7999999961 1 overrun\n",
            "8000000001 visits.*excess 1",
        ),
        ("stopped 0 0 0 2 3 7999999961 7999999961 0 overrun\n", "accounting mismatch"),
        ("", "at least 40 visits, final debit unknown"),
    ],
)
def test_failure_costs(plan, data, message):
    rows = list(receipts(plan))
    rows[1] = replace(rows[1], stream=StringIO(data), returncode=101, log="")
    with pytest.raises(ValueError, match=message):
        read(plan, rows)


def test_frozen_inventory_and_slots(plan):
    for change in (dict(inventory_sha256="0" * 64), dict(slots_sha256="1" * 64)):
        with pytest.raises(ValueError, match="Changed plan"):
            p.audit(
                replace(plan, **change), [], approved=plan.pin(), end=1, readings=[]
            )
    with pytest.raises(ValueError, match="inventory"):
        p.register(
            DEALS, [], SUCCESS, returncode=0, prior=set(), inventory_sha256="b" * 64
        )


def test_joint_progress_is_provisional_and_blind(tmp_path, plan):
    current = p.Progress(tmp_path / "child" / "out", [plan.requests[1]], p.VISITS - 40)
    current.games, current.used = 2, 20
    p.progress(
        tmp_path, plan, complete=1, used=40, elapsed_ns=p.SECOND, current=current
    )
    text = (tmp_path / "index.html").read_text()
    assert "6 / 192" in text and "60 tree visits" in text and "0 / 24 pairs" in text
    assert "1.0 / 2400" in text and "Verified" not in text
    with pytest.raises(ValueError, match="active request"):
        p.progress(
            tmp_path, plan, complete=2, used=80, elapsed_ns=p.SECOND, current=current
        )
    p.progress(tmp_path, plan, complete=48, used=1920, elapsed_ns=48 * p.SECOND)
    assert "Pending audit" in (tmp_path / "index.html").read_text()


def test_invalid_export_receipt():
    for log, rc in (
        (SUCCESS, 1),
        (SUCCESS + SUCCESS, 0),
        (SUCCESS.replace("... ok", "... ignored"), 0),
        (SUCCESS + "charged 0 0", 0),
    ):
        with pytest.raises(ValueError, match="Unverified"):
            p.register(
                DEALS, [], log, returncode=rc, prior={999}, inventory_sha256="b" * 64
            )


def test_late_guard_sample_and_health_failure():
    ok = dict(healthy=True, max_cpu=1, sum_cpu=1)
    for end, last in (
        (3 * p.SECOND + 1, ok),
        (p.SECOND, dict(ok, healthy=False)),
        (2 * p.SECOND, dict(ok, max_cpu=25, sum_cpu=25)),
    ):
        with pytest.raises(ValueError, match="quiet"):
            p._guard([(0, ok), (end, last)], end)
