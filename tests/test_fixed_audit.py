import os

import numpy as np
import pytest

from experiments.fixed_audit import phase, validate
from experiments.quiet_pair import health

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
    monkeypatch.setattr(fixed_build, "pins", lambda root: [])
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
