"""Shared validation, record I/O and paired estimates for offline experiments."""

import json
import subprocess
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def lines(path, values):
    with path.open("x") as f:
        for value in values:
            print(
                value if isinstance(value, str) else json.dumps(value, allow_nan=False),
                file=f,
            )


def put(path, data):
    lines(path, [data])


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def revision():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def estimate(pairs):
    """Mean within each deal, then resample paired whole deals."""
    grouped = defaultdict(list)
    for seed, value in pairs:
        grouped[seed].append(value)
    if not grouped:
        return None
    data = np.array([np.mean(v, axis=0) for v in grouped.values()])
    mean = data.mean(axis=0)
    if len(data) == 1:
        return dict(n=1, mean=mean.tolist(), low=None, high=None)
    rng = np.random.default_rng(20270103)
    samples = np.concatenate(
        [
            data[rng.integers(len(data), size=(500, len(data)))].mean(axis=1)
            for _ in range(20)
        ]
    )
    lo, hi = np.quantile(samples, [0.025, 0.975], axis=0)
    return dict(n=len(data), mean=mean.tolist(), low=lo.tolist(), high=hi.tolist())
