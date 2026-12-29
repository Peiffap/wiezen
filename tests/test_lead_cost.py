"""Synthetic file and work checks. No native jobs or label queries."""

import hashlib
import subprocess

import pytest

from experiments.mechanism import lead_checks as checks
from experiments.mechanism import lead_cost as study
from experiments.mechanism import lead_streams as streams
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest


def test_stream_endpoints_and_branch_pairing():
    assert streams.teacher_jobs()[0] == f"{0xDD30 << 48} {0xDD31 << 48} 192 0 256"
    assert (
        streams.teacher_jobs()[-1]
        == f"{(0xDD30 << 48) + 143} {(0xDD31 << 48) + 143 * 256} 192 0 256"
    )
    assert streams.bank_keys(143, 1) == (
        (0xDD35 << 48) + 143,
        (0xDD37 << 48) + 143,
        (0xDD39 << 48) + 143 * 64,
    )
    jobs = list(
        checks.jobs(checks.pairs([dict(cluster=143, actions=[79], end="Play")], [PAIR]))
    )
    assert [j[0] for j in jobs] == [
        f"deal-143-{r}-{a}" for r in range(2) for a in ("teacher", "uniform")
    ]
    assert jobs[0][2] == jobs[1][2] != jobs[2][2] == jobs[3][2]
    assert jobs[0][3].split()[1] == "79,30"
    assert jobs[1][3].split()[1] == "79,29"


def test_exact_assessment_keys():
    inputs = streams.teacher_jobs()
    assert len(inputs) == 144
    assert (
        hashlib.sha256(("\n".join(inputs) + "\n").encode()).hexdigest()
        == "796cb3c2f57bd5cd7376e78dc778ba76d1f9e7efbf257e878272299799f93581"
    )
    assert study.LIMIT == 18_000_000_000
    assert streams.reserve({0, 1}) == dict(
        count=170353,
        sha256="2ff87240402d52327eb8c8440882581fab1acb34db58217439c7a158713df741",
    )


@pytest.mark.parametrize(
    "old",
    [
        0xDD3F << 48,
        (0xDD33 << 48) ^ streams.ALIAS,
        (0xDD30 << 48) ^ streams.V2,
        ((0xDD34 << 48) + 63 * streams.GOLDEN) & streams.MASK,
        streams.pricing_key(0xDD36 << 48, 9),
        (0xDD38 << 48) ^ streams.STREAM,
    ],
)
def test_direct_and_derived_exclusions(old):
    with pytest.raises(ValueError, match="collision"):
        streams.reserve({old})


def test_large_keys_never_pass_through_float(tmp_path):
    p = tmp_path / "bank.in"
    p.write_text("0xdd20000000000000 15924728282382073857 18446744073709551616")
    assert streams.historical_keys(p) == {0xDD20 << 48, 15924728282382073857}


PAIR = "pair 0 1111111111111111 0 Test 0 13 30 aaaaaaaaaaaaaaaa 29 bbbbbbbbbbbbbbbb 1 12 23 7"


def fake_bank(view, keys, forced=False):
    obs = view["observation"]
    k = keys[2]
    rows = [f"case 0 Play {obs}"]
    for i in range(64):
        rows.extend(
            [
                f"event {i} 0 0 79 include 2222222222222222 0 4 5 79:1:1",
                f"world {i} {i:016x} 0 0 0 0 4 5",
            ]
        )
    rows.append("support 1 64 64")

    def append(arm):
        rows.extend(
            [f"mass {arm} 0 64 64 0.015625 64 64 0", f"owner {arm} 2 0.5 0 0.5 0"]
        )
        for seat in (0, 2, 3):
            for name, n in (("T", 14), ("H", 38)):
                bins = " ".join(f"{i}:{int(i == 3)}" for i in range(n))
                rows.append(f"forecast {arm} {seat} {name} {bins}")

    for arm in "AUB":
        append(arm)
    for i in range(64):
        suffix = (
            "1 1 1 - 0 0 0 1 1" if forced else "13 1 12 0 1 1 9 0.038461538461538464 0"
        )
        rows.append(f"vote {i} 3333333333333333 {suffix}")
    rows.append(f"lead 0 {view['prefix'][-1]} {int(forced)} {int(not forced)}")
    for arm in "SR":
        append(arm)
    calls = 0 if forced else 64
    visits = 0 if forced else 576
    pricing = checks.digest_keys([streams.pricing_key(keys[1], 0)] * 64)
    call_hash = checks.digest_keys(range(k, k + calls))
    rows.append(
        f"cost {320 + visits} 320 {visits} 0 256 {calls} {calls} {calls} 7777777777777777 {pricing:016x} {call_hash:016x} {0 if forced else 64}"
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
    assert result["visits"] == 320 + (0 if forced else 576)
    assert result["fallback"] == (not forced)
    assert result["calls"] == (0 if forced else 64)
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


def test_all_misses_corrupted_together_and_voluntary_single_group():
    view = dict(legal=13, forced=0)
    rows = [
        r.split()
        for r in fake_bank(
            dict(observation="a" * 16, prefix=[79, 30]), streams.bank_keys(0, 0)
        )
        if r.startswith("vote ")
    ]
    assert len(rows) == 64
    for row in rows:
        row[-2] = "0.01"
    with pytest.raises(ValueError, match="lead mixture"):
        checks.votes(rows, view, 0)
    single = [
        [*r[:4], "13", "1", "1", "0", "0", "0", str(1 / 13), str(1 / 13)] for r in rows
    ]
    assert checks.votes(single, view, 0)[:3] == (0, 0, [])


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
    # Half of the proposals have support, S has a 1:14 ratio and R has 32 zeros.
    for i, row in enumerate(rows):
        if row.startswith("vote ") and int(row.split()[1]) >= 32:
            rows[i] = " ".join(row.split()[:6]) + " 1 1 1 9 0.5384615384615384 1"
        if row.startswith("lead "):
            rows[i] = "lead 0 30 0 0"
        if row.startswith("mass S "):
            rows[i] = (
                f"mass S -0.6190392084062235 {32 * 15 / 14} {32 * 197 / 196} {14 / 480} {32 * 225 / 197} 64 0"
            )
        if row.startswith("mass R "):
            rows[i] = "mass R 0 32 32 0.03125 32 64 32"
    rows[-1] = rows[-1].rsplit(" ", 1)[0] + " 32"
    assert checks.check_bank(view, keys, rows)["zeros"] == 32
    for arm in "SR":
        bad = [
            " ".join(["mass", arm, "-2", *row.split()[3:]])
            if row.startswith("mass " + arm + " ")
            else row
            for row in rows
        ]
        with pytest.raises(ValueError, match="moments"):
            checks.check_bank(view, keys, bad)
    bad = [
        row.replace("0.5384615384615384", "0.5384615384615385")
        if row.startswith("vote 59 ")
        else row
        for row in rows
    ]
    with pytest.raises(ValueError, match="repeated factors"):
        checks.check_bank(view, keys, bad)
    for wrong in ("0.5384615384615384 0.9", "0.01 1", "1 1"):
        bad = [row.replace("0.5384615384615384 1", wrong) for row in rows]
        with pytest.raises(ValueError, match="physical support|lead mixture"):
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
            spent = 720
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
            spent = 896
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
    assert summary["coverage"]["voluntary"] == 1
    assert summary["remaining"] + summary["visits"] == 18_000_000_000
    assert "sufficient" not in summary["coverage"]
    assert summary["coverage"]["exits"] == {"Done": 143, "Play": 1}
    assert summary["visits"] == 720 + 23 + 4 * 896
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
    assert record["completed_cost"] == 720 + 23 + 3 * 896
    assert not (tmp_path / "complete.json").exists()
    with pytest.raises(ValueError, match="Incomplete"):
        study.execute(tmp_path, pin)


@pytest.mark.parametrize("voluntary,different", [(6, 4), (5, 5), (8, 3), (0, 0)])
def test_coverage_requires_both_repeats_and_distinct_deals(voluntary, different):
    entries = [
        dict(kind="teacher", detail=dict(exits=dict(Play=10, Done=134))),
        dict(
            kind="lead_pair",
            detail=dict(forced=10 - voluntary, coincident=10 - different),
        ),
    ]
    entries.extend(dict(kind="lead_bank", name="test") for _ in range(40))
    result = study.coverage(entries)
    assert (result["voluntary"], result["different"]) == (voluntary, different)
    with pytest.raises(ValueError, match="coverage"):
        study.coverage(entries[:-1])


def test_teacher_and_proposal_have_different_efforts():
    with pytest.raises(ValueError, match="Wrong opening pair"):
        checks.pairs(
            [dict(cluster=0, end="Play", actions=[79])],
            [PAIR.replace("1 12 23 7", "1 1 23 7")],
        )
    v = dict(
        actor=1,
        leader=0,
        prefix=[79, 30],
        phase="play",
        observation="aaaaaaaaaaaaaaaa",
        legal=13,
        forced=0,
    )
    keys = streams.bank_keys(0, 0)
    rows = fake_bank(v, keys)
    for wrong in ("0 1 12 9", "0 4 48 9", "2 1 1 9"):
        with pytest.raises(ValueError):
            checks.check_bank(
                v,
                keys,
                [
                    s.replace("12 0 1 1 9", "12 " + wrong)
                    if s.startswith("vote 3 ")
                    else s
                    for s in rows
                ],
            )


def test_unused_old_proposal_still_reserved():
    archived = streams.archived_keys()
    # The second repeat of the final deal was never reached.
    final_key = (0xDD09 << 48) + 16 * 512 - 1
    assert {final_key, final_key ^ streams.STREAM} <= archived
    last = (0xDD29 << 48) + 16 * 64 - 1
    assert {
        last,
        last ^ streams.STREAM,
        streams.pricing_key((0xDD27 << 48) + 15, 255),
    } <= archived
    assert not archived.intersection(streams.reserved_keys())


def test_no_play_is_reported():
    result = study.coverage([dict(kind="teacher", detail=dict(exits=dict(Done=144)))])
    assert (result["voluntary"], result["different"]) == (0, 0)


def test_pilot_requests_include_the_final_uniform_repeat(tmp_path, monkeypatch):
    prior = []
    for i in range(54):
        folder = tmp_path / str(i)
        folder.mkdir()
        request = folder / "test.in"
        request.write_text(f"{i}\n")
        prior.append(
            dict(name=str(i), kind="test", hashes={"test.in": digest(request)})
        )
    for name, value, attribute in [
        ("ledger.jsonl", prior, "PILOT_LOG"),
        ("complete.json", [{}], "PILOT_DONE"),
        ("freeze.json", [{}], "PILOT_FREEZE"),
        ("inventory.json", [dict(files=["prior"])], "PILOT_FILES"),
    ]:
        path = tmp_path / name
        lines(path, value)
        monkeypatch.setattr(streams, attribute, digest(path))
    hashes, paths = streams.pilot_inputs(tmp_path)
    assert hashes == ["prior"] and len(paths) == 54 and paths[-1] == request
    request.write_text("changed")
    with pytest.raises(ValueError, match="Changed dd20 request"):
        streams.pilot_inputs(tmp_path)


def test_stopped_inputs_include_the_failed_bank(tmp_path, monkeypatch):
    prior = []
    for i in range(4):
        folder = tmp_path / str(i)
        folder.mkdir()
        request = folder / "test.in"
        request.write_text(f"{i}\n")
        prior.append(
            dict(name=str(i), kind="test", hashes={"test.in": digest(request)})
        )
    stop = tmp_path / "final"
    stop.mkdir()
    last = stop / "lead_bank.in"
    last.write_text("4\n")
    monkeypatch.setattr(streams, "OLD_LAST_INPUT", digest(last))
    for name, value, attribute in [
        ("ledger.jsonl", prior, "OLD_LOG"),
        ("incomplete.json", [dict(stage="final")], "OLD_STOP"),
        ("freeze.json", [{}], "OLD_FREEZE"),
        ("inventory.json", [dict(files=["prior"])], "OLD_FILES"),
    ]:
        path = tmp_path / name
        lines(path, value)
        monkeypatch.setattr(streams, attribute, digest(path))
    hashes, paths = streams.archived_inputs(tmp_path)
    assert hashes == ["prior"] and len(paths) == 5 and paths[-1] == last
    last.write_text("changed")
    with pytest.raises(ValueError, match="failed dd00"):
        streams.archived_inputs(tmp_path)


def test_reader_may_only_audit_a_pinned_generation(tmp_path, monkeypatch):
    pin = fixture(tmp_path, monkeypatch)
    summary = study.execute(tmp_path, pin)
    monkeypatch.setattr(study, "clean", lambda: "reader")
    monkeypatch.setattr(study, "run", lambda *_a, **_k: pytest.fail("launched"))
    with pytest.raises(ValueError, match="Only audits"):
        study.execute(tmp_path, pin, generator="fixture")
    with pytest.raises(ValueError, match="Study identity"):
        study.execute(tmp_path, pin, audit=True, generator="other")
    assert study.execute(tmp_path, pin, audit=True, generator="fixture") == summary
