"""Synthetic file and work checks. No native jobs or label queries."""

import subprocess

import pytest

from experiments.mechanism import lead_checks as checks
from experiments.mechanism import lead_cost as study
from experiments.mechanism import lead_streams as streams
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest


def test_stream_endpoints_and_branch_pairing():
    assert streams.teacher_jobs()[0] == f"{0xDD00 << 48} {0xDD01 << 48} 192 0 256"
    assert (
        streams.teacher_jobs()[-1]
        == f"{(0xDD00 << 48) + 15} {(0xDD01 << 48) + 15 * 256} 192 0 256"
    )
    assert streams.bank_keys(15, 1) == (
        (0xDD05 << 48) + 15,
        (0xDD07 << 48) + 15,
        (0xDD09 << 48) + 15 * 512,
    )
    jobs = list(
        checks.jobs(checks.pairs([dict(cluster=15, actions=[79], end="Play")], [PAIR]))
    )
    assert [j[0] for j in jobs] == [
        f"deal-15-{r}-{a}" for r in range(2) for a in ("teacher", "uniform")
    ]
    assert jobs[0][2] == jobs[1][2] != jobs[2][2] == jobs[3][2]
    assert jobs[0][3].split()[1] == "79,30"
    assert jobs[1][3].split()[1] == "79,29"
    assert "lead_truth" not in study.CAPPED_DRIVERS


def test_exact_pilot_keys():
    assert streams.reserve({0, 1}) == dict(
        count=410097,
        sha256="5214e28658d5065de9ceec8aac063c060bbcc1af714d9fe10e2bb3cd3a6469b2",
    )


@pytest.mark.parametrize(
    "old",
    [
        0xDD1F << 48,
        (0xDD03 << 48) ^ streams.ALIAS,
        (0xDD00 << 48) ^ streams.V2,
        ((0xDD04 << 48) + 127 * streams.GOLDEN) & streams.MASK,
        streams.pricing_key(0xDD06 << 48, 9),
        (0xDD08 << 48) ^ streams.STREAM,
    ],
)
def test_direct_and_derived_exclusions(old):
    with pytest.raises(ValueError, match="collision"):
        streams.reserve({old})


def test_large_keys_never_pass_through_float(tmp_path):
    p = tmp_path / "bank.in"
    p.write_text("0xdd00000000000000 15924728282382073857 18446744073709551616")
    assert streams.historical_keys(p) == {0xDD00 << 48, 15924728282382073857}


PAIR = "pair 0 1111111111111111 0 Test 0 13 30 aaaaaaaaaaaaaaaa 29 bbbbbbbbbbbbbbbb 1 12 23 7"


def fake_bank(view, keys, forced=False):
    obs = view["observation"]
    k = keys[2]
    rows = [f"case 0 Play {obs}"]
    for i in range(128):
        rows.extend(
            [
                f"event {i} 0 0 79 include 2222222222222222 0 4 5 79:1:1",
                f"world {i} {i:016x} 0 0 0 0 4 5",
            ]
        )
    rows.append("support 1 128 128")

    def append(arm):
        rows.extend(
            [f"mass {arm} 0 128 128 0.0078125 128 128 0", f"owner {arm} 2 0.5 0 0.5 0"]
        )
        for seat in (0, 2, 3):
            for name, n in (("T", 14), ("H", 38)):
                bins = " ".join(f"{i}:{int(i == 3)}" for i in range(n))
                rows.append(f"forecast {arm} {seat} {name} {bins}")

    for arm in "AUB":
        append(arm)
    for i in range(128):
        suffix = (
            "1 1 1 - 0 0 0 1 1" if forced else "13 1 12 0 4 48 9 0.015384615384615385 0"
        )
        rows.append(f"vote {i} 3333333333333333 {suffix}")
    rows.append(f"lead 0 {view['prefix'][-1]} {int(forced)} {int(not forced)}")
    for arm in "SR":
        append(arm)
    calls = 0 if forced else 512
    visits = 0 if forced else 1152
    pricing = checks.digest_keys([streams.pricing_key(keys[1], 0)] * 128)
    call_hash = checks.digest_keys(range(k, k + calls))
    rows.append(
        f"cost {640 + visits} 640 {visits} 0 512 {calls} {calls * 12} {calls} 7777777777777777 {pricing:016x} {call_hash:016x} {0 if forced else 128}"
    )
    return rows


@pytest.mark.parametrize("forced", [True, False])
def test_counted_controls(forced):
    view = dict(
        actor=1,
        leader=0,
        prefix=[79, 30],
        phase="play",
        observation="aaaaaaaaaaaaaaaa",
        legal=1 if forced else 13,
        forced=int(forced),
    )
    keys = streams.bank_keys(2, 0)
    rows = fake_bank(view, keys, forced)
    result = checks.check_bank(view, keys, rows)
    assert result["visits"] == 640 + (0 if forced else 1152)
    assert result["fallback"] == (not forced)
    assert result["calls"] == (0 if forced else 512)
    for first, changed in (
        ("cost ", "cost 0 "),
        ("owner S 2 0.5 0 0.5", "owner S 2 0.4 0 0.6"),
        ("owner R 2 0.5 0 0.5", "owner R 2 0.4 0 0.6"),
        ("vote 1 ", "vote 0 "),
        ("lead 0 30", "lead 0 29"),
        (" 0 4 5 79:", " 0 4 4 79:"),
    ):
        bad = [r.replace(first, changed) for r in rows]
        with pytest.raises(ValueError):
            checks.check_bank(view, keys, bad)
    for j in (-2, -3):
        cost = rows[-1].split()
        cost[j] = "8888888888888888"
        with pytest.raises(ValueError, match="digest"):
            checks.check_bank(view, keys, [*rows[:-1], " ".join(cost)])


def test_mixed_support_both_weight_summaries():
    view = dict(
        actor=1,
        leader=0,
        prefix=[79, 30],
        phase="play",
        observation="aaaaaaaaaaaaaaaa",
        legal=13,
        forced=0,
    )
    keys = streams.bank_keys(2, 0)
    rows = fake_bank(view, keys)
    # Half of the proposals have support, S has a 1:14 ratio and R has 64 zeros.
    for i, row in enumerate(rows):
        if row.startswith("vote ") and int(row.split()[1]) >= 64:
            rows[i] = " ".join(row.split()[:6]) + " 1 4 48 9 0.2153846153846154 0.25"
        if row.startswith("lead "):
            rows[i] = "lead 0 30 0 0"
        if row.startswith("mass S "):
            rows[i] = (
                f"mass S -1.5353299402803784 {64 * 15 / 14} {64 * 197 / 196} {14 / 960} {64 * 225 / 197} 128 0"
            )
        if row.startswith("mass R "):
            rows[i] = "mass R -1.3862943611198906 64 64 0.015625 64 128 64"
    rows[-1] = rows[-1].rsplit(" ", 1)[0] + " 64"
    assert checks.check_bank(view, keys, rows)["zeros"] == 64
    for arm in "SR":
        bad = [
            row.replace("mass " + arm + " -1.", "mass " + arm + " -2.") for row in rows
        ]
        with pytest.raises(ValueError, match="moments"):
            checks.check_bank(view, keys, bad)
    bad = [
        row.replace("0.2153846153846154", "0.216")
        if row.startswith("vote 99 ")
        else row
        for row in rows
    ]
    with pytest.raises(ValueError, match="moments"):
        checks.check_bank(view, keys, bad)


def fixture(tmp_path, monkeypatch, fail=None):
    info = dict(sha="", harness="fixture")
    p = tmp_path / "probe"
    p.write_text("fixture")
    info["sha"] = digest(p)
    put(tmp_path / "probe.json", info)
    put(tmp_path / "inventory.json", {})
    put(
        tmp_path / "freeze.json",
        dict(
            probe=info,
            inventory=digest(tmp_path / "inventory.json"),
            cap=study.LIMIT,
            inputs=streams.teacher_jobs(),
        ),
    )
    monkeypatch.setattr(study, "clean", lambda: "fixture")

    def native(root, folder, kind, commands, *, cap):
        assert kind in ("teacher", "lead_pair", "lead_bank")
        src = folder / (kind + ".in")
        lines(src, commands)
        log = folder / (kind + ".log")
        if folder.name == fail:
            log.write_text("visit cap exceeded by 39")
            raise subprocess.CalledProcessError(101, "synthetic")
        if kind == "teacher":
            data = []
            for i, job in enumerate(commands):
                start = job.split()[1]
                end = "Play" if i == 0 else "Done"
                data.extend(
                    [
                        f"step {i} 0 Auction 1111111111111111 0 2 {start} 79 5 192 0 Auction 52,79 2",
                        f"end {i} {end}",
                    ]
                )
            spent = 80
        elif kind == "lead_pair":
            spent = 23
            data = [PAIR]
        else:
            _, ids, *keys = commands[0].split()
            card = int(ids.split(",")[-1])
            data = fake_bank(
                dict(observation=("a" if card == 30 else "b") * 16, prefix=[79, card]),
                list(map(int, keys)),
            )
            spent = 1792
        out = folder / (kind + ".out")
        lines(out, data)
        log.write_text(f"charged {spent} {cap - spent}\n1 passed;")
        put(folder / (kind + ".done"), dict(output=digest(out), prices=None))
        put(
            folder / (kind + ".manifest"),
            dict(
                cap=cap,
                revision="fixture",
                source=digest(src),
                binary=info,
                meter=None,
                cmd=[
                    str(p),
                    "--exact",
                    study.CAPPED_DRIVERS[kind],
                    "--ignored",
                    "--test-threads=1",
                    "--show-output",
                ],
            ),
        )

    monkeypatch.setattr(study, "run", native)
    return digest(tmp_path / "freeze.json")


def test_audit_keeps_all_exits_and_debits_every_bank(tmp_path, monkeypatch):
    pin = fixture(tmp_path, monkeypatch)
    summary = study.execute(tmp_path, pin)
    assert summary["coverage"]["exits"] == {"Done": 15, "Play": 1}
    assert summary["visits"] == 80 + 23 + 4 * 1792
    assert summary["pairs"] == 2 and summary["complete_deals"] == 1
    monkeypatch.setattr(
        study, "run", lambda *_a, **_k: pytest.fail("launched during audit")
    )
    assert study.execute(tmp_path, pin, True) == summary
    with pytest.raises(ValueError, match="Completed"):
        study.execute(tmp_path, pin)
    folder = tmp_path / "deal-00-1-uniform"
    (folder / "lead_bank.log").write_text("charged 1 2\n1 passed;")
    with pytest.raises(ValueError, match="balance"):
        study.execute(tmp_path, pin, True)


def test_partial_pair_stops_without_refill(tmp_path, monkeypatch):
    pin = fixture(tmp_path, monkeypatch, "deal-00-1-uniform")
    with pytest.raises(subprocess.CalledProcessError):
        study.execute(tmp_path, pin)
    (record,) = read(tmp_path / "incomplete.json")
    assert (
        record["stage"] == "deal-00-1-uniform"
        and record["unmatched"] == "deal-00-1-teacher"
    )
    assert (
        record["pairs"] == 1 and record["complete_deals"] == 0 and record["banks"] == 3
    )
    assert record["total_cost"] == study.LIMIT + 39
    assert record["completed_cost"] == 80 + 23 + 3 * 1792
    assert not (tmp_path / "complete.json").exists()
    with pytest.raises(ValueError, match="Incomplete"):
        study.execute(tmp_path, pin)
