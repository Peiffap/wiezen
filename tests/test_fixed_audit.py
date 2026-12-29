import json
import os

import numpy as np
import pytest

from experiments.fixed_audit import phase, validate
from experiments.quiet_pair import check_load, health

POWER = """Note: No thermal warning level has been recorded
Note: No performance warning level has been recorded
CPU_Scheduler_Limit = 100
CPU_Speed_Limit = 100"""


def test_guard_excludes_only_own_workers():
    jobs = f"{os.getpid()} 2 3 python -m experiments.quiet_pair\n1 1 1.0 launchd\n100 45 100 python -m experiments.fixed_pair"
    assert health(POWER, jobs, 45) == dict(max_cpu=1, sum_cpu=1)
    with pytest.raises(ValueError, match="Competing"):
        health(POWER, jobs, None)
    with pytest.raises(ValueError, match="Competing"):
        health(POWER, jobs + "\n50 56 1.0 python practice_review.py", 45)
    for warning in (
        POWER.replace("100", "79"),
        POWER.replace("No thermal", "Active thermal"),
    ):
        with pytest.raises(ValueError):
            health(warning, jobs, 45)


@pytest.mark.parametrize("cpu", ["nan", "inf", "-inf", "-0.1"])
def test_invalid_process_load_cannot_hide_in_aggregate(cpu):
    with pytest.raises(ValueError, match="Invalid process CPU"):
        health(POWER, f"1 1 4 launchd\n2 1 {cpu} other", None)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"max_cpu": 1},
        {"sum_cpu": 1},
        {"max_cpu": False, "sum_cpu": 0},
        {"max_cpu": 1, "sum_cpu": "5"},
        {"max_cpu": -1, "sum_cpu": 1},
        {"max_cpu": 2, "sum_cpu": 1},
        {"max_cpu": 25, "sum_cpu": 25},
        {"max_cpu": 0, "sum_cpu": 60},
        {"max_cpu": float("nan"), "sum_cpu": 2},
        {"max_cpu": 1, "sum_cpu": float("inf")},
    ],
)
def test_load_log_checks_every_sample(tmp_path, bad):
    path = tmp_path / "load.jsonl"
    good = '{"max_cpu":24.99,"sum_cpu":59.99}\n'
    path.write_text(good * 4 + json.dumps(bad) + "\n" + good)
    with pytest.raises(ValueError, match="load sample"):
        check_load(tmp_path)


def test_load_log_requires_cooldown_launch_and_exit(tmp_path):
    path = tmp_path / "load.jsonl"
    with pytest.raises(FileNotFoundError):
        check_load(tmp_path)
    good = '{"max_cpu":0,"sum_cpu":0}\n'
    for n in range(5):
        path.write_text(good * n)
        with pytest.raises(ValueError, match="Incomplete"):
            check_load(tmp_path)
    path.write_text(good * 4 + '{"max_cpu":24.99,"sum_cpu":59.99}\n')
    check_load(tmp_path)


def test_fixed_audit_rechecks_load_even_when_digest_matches(tmp_path):
    from experiments import fixed_audit
    from rl.measurement import digest

    pair = tmp_path / "pair"
    pair.mkdir()
    (pair / "pairs.jsonl").write_text("")
    (pair / "settings.json").write_text("{}")
    (tmp_path / "load.jsonl").write_text('{"max_cpu":25,"sum_cpu":31}\n' * 5)
    (tmp_path / "verified.json").write_text(
        json.dumps(
            dict(
                builds={},
                pairs=digest(pair / "pairs.jsonl"),
                settings=digest(pair / "settings.json"),
                load=digest(tmp_path / "load.jsonl"),
            )
        )
    )
    with pytest.raises(ValueError, match="contested"):
        fixed_audit.analyze(None, tmp_path)


def test_warmups_require_parity_but_do_not_affect_estimate():
    cases = [
        dict(id=i, phase="bid", prefix=[], source=s, scenario="opening", legal=[52, 53])
        for i, s in enumerate(("ordinary", "constructed"))
    ]
    rows = []
    for k in range(22):
        for i in range(2):
            a = dict(
                elapsed_ms=10.0,
                wall_ms=11.0,
                choice=52,
                draws=32,
                value=1.0,
                positive=0.8,
                visits=200,
                full=64,
                eliminated=0,
                grouped=0,
                confirmations=0,
                actions=[],
            )
            b = dict(a, elapsed_ms=100 if k < 2 else 8)
            rows.append(
                dict(
                    id=i,
                    phase="bid",
                    repeat=k,
                    order=("AB", "BA")[(i + k) % 2],
                    stream=(50 << 56) + i,
                    changed=[],
                    A=a,
                    B=b,
                )
            )
    validate(rows, cases)
    report = phase(rows, cases, np.random.default_rng(42))
    assert report["pct"] == 25 and report["wall"] == 0 and report["pairs"] == 40
    assert report["timing"] == report["case_mix"] == [25, 25]
    for key in "AB":
        rows[0][key]["choice"] = 53
    with pytest.raises(ValueError, match="Non-time"):
        validate(rows, cases)
    with pytest.raises(ValueError, match="Incomplete"):
        validate(rows[:-1], cases)


def test_interrupted_prefix_never_yields_speed(monkeypatch, tmp_path):
    from experiments import fixed_audit, fixed_build

    path = tmp_path / "pair"
    path.mkdir()
    (path / "pairs.jsonl").write_text("{}\n")
    c = dict(id=1, phase="bid", legal=[52, 53])
    a = dict(
        elapsed_ms=10,
        wall_ms=10.2,
        draws=32,
        choice=52,
        positive=0.5,
        value=2,
        visits=20,
        full=64,
        eliminated=0,
        grouped=0,
        confirmations=0,
    )
    r = dict(
        id=1,
        phase="bid",
        order="AB",
        stream=(50 << 56) + 1,
        repeat=0,
        changed=[],
        A=a,
        B=dict(a),
    )
    monkeypatch.setattr(fixed_build, "pins", lambda root, study: [])
    monkeypatch.setattr(fixed_audit, "inspect", lambda *_: ([c], [r]))
    result = fixed_audit.parity_only(None, tmp_path)
    assert result["timing"] == "withheld" and "phases" not in result
    assert result["pairs"] == 1
    r["B"]["visits"] += 1
    with pytest.raises(ValueError, match="Non-time"):
        fixed_audit.parity_only(None, tmp_path)
    with pytest.raises(FileNotFoundError):
        fixed_audit.analyze(None, tmp_path)


@pytest.mark.parametrize(
    "command",
    [
        "/a/.venv/bin/python -m practice_review /tmp/session.db",
        "/Users/Example User/release/.venv/bin/python3.15 -m practice_review /tmp/test file.db",
        "/Library/Frameworks/Python.framework/Versions/3.15/Resources/Python.app/Contents/MacOS/Python -B -m practice_review /tmp/session.db",
        "/Library/Application Support/Python.framework/Versions/3.15/bin/python3 /tmp/my table/practice_review.py",
        "/Users/Sample User/.venv/bin/python -m experiments.fixed_pair",
        "/Users/Sample User/.cargo/bin/cargo test",
    ],
)
def test_low_cpu_worker_still_blocks(command):
    jobs = f"1 1 0.1 launchd\n51 56 1.0 {command}"
    with pytest.raises(ValueError, match="Competing"):
        health(POWER, jobs, 45)
    assert health(POWER, jobs, 56)["max_cpu"] == 0.1


def test_idle_table_is_separate_from_review_worker():
    jobs = "51 45 0.1 /Applications/My Python/bin/python -m streamlit run app.py"
    assert health(POWER, jobs, None)["sum_cpu"] == 0.1


def test_tree_study_requires_ordered_revisions_and_separate_harness(
    tmp_path, monkeypatch
):
    from experiments import fixed_audit, fixed_build

    revs = fixed_build.STUDIES["31"]
    assert fixed_build.HARNESS_REV not in revs

    def write_manifests(sources):
        for arm, source in zip("AB", sources, strict=True):
            (tmp_path / f"{arm}.json").write_text(
                json.dumps(
                    dict(source=source, path=arm, sha=arm, dirty=False, settings={})
                )
            )

    write_manifests(revs)
    builds = fixed_build.pins(tmp_path, "31")
    assert [b[0] for b in builds] == list(revs)
    with pytest.raises(ValueError, match="Unmatched"):
        fixed_build.pins(tmp_path)
    write_manifests(reversed(revs))
    with pytest.raises(ValueError, match="Unmatched"):
        fixed_build.pins(tmp_path, "31")

    pair = tmp_path / "pair"
    pair.mkdir()
    (pair / "pairs.jsonl").touch()
    ids = list(range(128))
    monkeypatch.setattr(fixed_audit, "panel", lambda _: ids)
    monkeypatch.setattr(
        fixed_audit, "read", lambda _: [dict(seed=i, split="dev") for i in ids]
    )
    hashes = dict(zip(revs, "AB", strict=True))
    meta = {
        arm: dict(
            checkout=fixed_build.HARNESS_REV,
            dirty=False,
            auction="clockwise_reopen_v1",
            api=14,
            declared_revision=rev,
            native=arm,
            rayon="1",
            python="3.15.3",
        )
        for rev, arm in hashes.items()
    }

    def inspect():
        (pair / "settings.json").write_text(
            json.dumps(
                dict(
                    cases=ids,
                    library=fixed_audit.LIBRARY,
                    draws=32,
                    repeats=22,
                    policy="rust_a",
                    builds=meta,
                )
            )
        )
        return fixed_audit.inspect(tmp_path, tmp_path, hashes, "31")

    assert len(inspect()[0]) == 128
    meta["A"]["checkout"] = revs[0]
    with pytest.raises(ValueError, match="Build mismatch"):
        inspect()
    meta["A"]["checkout"] = fixed_build.HARNESS_REV
    meta["A"], meta["B"] = meta["B"], meta["A"]
    with pytest.raises(ValueError, match="Build mismatch"):
        inspect()


def test_tree_bands_and_leave_one_out():
    from experiments.fixed_audit import play_bands

    cases = []
    for remaining, n, ordinary in [(21, 54, 24), (20, 11, 8), (10, 7, 4)]:
        for i in range(n):
            cases.append(
                dict(
                    id=len(cases),
                    phase="play",
                    played=52 - remaining,
                    source="ordinary" if i < ordinary else "constructed",
                    legal=[0, 1],
                )
            )
    rows = []
    for k in range(22):
        for i in range(72):
            a = dict(
                elapsed_ms=10,
                wall_ms=10,
                visits=50,
                full=32,
                choice=0,
                value=1,
                positive=1,
                draws=32,
                eliminated=0,
                confirmations=0,
                grouped=0,
            )
            b = dict(a, elapsed_ms=1000 if k < 2 else 16 if i == 71 else 8)
            rows.append(
                dict(
                    id=i,
                    phase="play",
                    order=("AB", "BA")[(i + k) % 2],
                    stream=(50 << 56) + i,
                    repeat=k,
                    changed=[],
                    A=a,
                    B=b,
                )
            )
    validate(rows, cases)
    rng = np.random.default_rng(42)
    bands = play_bands(rows, cases, rng)
    assert {k: v["cases"] for k, v in bands.items()} == {
        "21-52": 54,
        "11-20": 11,
        "1-10": 7,
        "1-20": 18,
    }
    assert bands["1-20"]["pairs"] == 360
    assert bands["1-10"]["per_case"][71] == dict(delta_ms=6, leave_one_out_pct=25)
    with pytest.raises(ValueError, match="Unexpected play band"):
        play_bands(rows, cases[1:], rng)
    with pytest.raises(ValueError, match="Incomplete"):
        validate([r for r in rows if r["id"] != 71], cases)
    rows[-1]["B"]["visits"] += 1
    with pytest.raises(ValueError, match="Non-time"):
        validate(rows, cases)


def test_pair_progress_reads_only_appended_bytes(tmp_path, monkeypatch):
    from io import FileIO

    from experiments.quiet_pair import PairCount

    path = tmp_path / "pairs.jsonl"
    count = PairCount(path)
    assert count.update() == 0
    opened = type(path).open
    reads = []

    class Reader(FileIO):
        def read(self, size):
            data = super().read(size)
            reads.append(len(data))
            return data

    def track(p, *args, **kwargs):
        if p == path and args == ("rb",):
            return Reader(path, "rb")
        return opened(p, *args, **kwargs)

    monkeypatch.setattr(type(path), "open", track)
    with path.open("wb") as writer:
        for chunk, expected in (
            (b"", 0),
            (b"x" * 70000 + b"\npartial", 1),
            (b"", 1),
            (b"\nnext\n", 3),
        ):
            writer.write(chunk)
            writer.flush()
            assert count.update() == expected
            assert sum(reads) == writer.tell()
    path.write_bytes(b"short\n")
    assert count.update() == 1
    other = tmp_path / "replacement"
    other.write_bytes(b"first\nsecond\n")
    other.replace(path)
    assert count.update() == 2
    path.unlink()
    assert count.update() == 0
