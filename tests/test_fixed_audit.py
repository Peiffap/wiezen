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
