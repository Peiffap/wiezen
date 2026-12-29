"""Verify the historical allocation study's results in every uninstrumented round."""

import hashlib
import json
import math
import struct

import numpy as np

from experiments.fixed_audit import phase
from experiments.reply_memory import MATCH

POLICIES = {"A": "rust_a", "B": "bounded_replies"}
ROUNDS = 12  # -1 is traced, 0 and 1 warm up, then ten measured rounds.
DRAWS = 96
# Ordered projection of the 56 pairs from the independently checked #152 capture.
REFERENCE = "f5fd527e345421bba38b705f6ca1cf48acea497e202a2b4eb6b12e37bbcf76ae"
DETAILS = {
    "allocation",
    "comparisons",
    "bid_trace",
    "gap_se",
    "effective",
    "positive_actions",
}


def signature(pairs):
    projection = [
        [pair[a][k] for k in (*MATCH, "visits")] for pair in pairs for a in POLICIES
    ]
    return hashlib.sha256(json.dumps(projection).encode()).hexdigest()


def bits(value):
    return struct.unpack(">Q", struct.pack(">d", value))[0]


def check_result(case, data, trace):
    legal = case["legal"]
    if (
        data["choice"] not in legal
        or data["draws"] != DRAWS
        or data["grouped"] != 0
        or not math.isfinite(data["value"])
        or not 0 <= data["positive"] <= 1
        or not all(
            math.isfinite(data[k]) and data[k] > 0 for k in ("elapsed_ms", "wall_ms")
        )
    ):
        raise ValueError(f"Bad result for {case['id']}")
    if trace:
        # The unjoined refusal is an exact alternative. Only acceptance is searched.
        expected = legal if case["phase"] == "bid" else legal[:1]
        if (
            data["allocation"] != "paired"
            or [a[0] for a in data["actions"]] != legal
            or [r["action"] for r in data["bid_trace"]] != expected
            or sum(r["screen_n"] + r["confirm_n"] for r in data["bid_trace"])
            != data["full"]
            or any(
                len(data[k]) != len(legal)
                for k in ("comparisons", "positive_actions", "gap_se")
            )
        ):
            raise ValueError("Invalid trace")
    elif data["actions"] or DETAILS.intersection(data):
        raise ValueError("Unexpected tracing in plain call")
    return dict(
        id=case["id"],
        phase=case["phase"],
        observation=case["observation"],
        choice=data["choice"],
        value_bits=bits(data["value"]),
        positive_bits=bits(data["positive"]),
        initial=data["draws"] - data["confirmations"],
        confirmations=data["confirmations"],
        full=data["full"],
        eliminated=data["eliminated"],
        visits=data["visits"],
    )


def validate_round(rows, cases, k):
    if len(rows) != len(cases):
        raise ValueError("Incomplete round")
    pairs = []
    for i, (r, c) in enumerate(zip(rows, cases, strict=True)):
        a, b = r["A"], r["B"]
        if (
            (r["id"], r["phase"], r["stream"], r["order"], r["repeat"])
            != (c["id"], c["phase"], c["stream"], ("AB", "BA")[(i + k) % 2], k)
            or b["visits"] > a["visits"]
            or r["changed"] != (["visits"] if b["visits"] != a["visits"] else [])
            or a.keys() != b.keys()
            or any(
                a[key] != b[key]
                for key in a
                if key not in ("elapsed_ms", "wall_ms", "visits")
            )
        ):
            raise ValueError(f"Order or parity failure in round {k}, case {c['id']}")
        pairs.append({arm: check_result(c, r[arm], k == -1) for arm in POLICIES})
    if signature(pairs) != REFERENCE:
        raise ValueError(f"Round {k} differs from the allocation study")


def analyze(rows, cases):
    n = len(cases)
    if len(rows) != (ROUNDS + 1) * n:
        raise ValueError("Incomplete comparison")
    for k in range(-1, ROUNDS):
        validate_round(rows[(k + 1) * n : (k + 2) * n], cases, k)
    result = {}
    for name in ("bid", "alone", "all"):
        subset = [c for c in cases if name == "all" or c["phase"] == name]
        summary = phase(
            rows, subset, np.random.default_rng(20261230), by_source=True, per_case=True
        )
        a, b = summary["seconds"]
        summary["elapsed_reduction_pct"] = 100 * (1 - b / a)
        result[name] = summary
    return dict(verified_pairs=len(rows), reference=REFERENCE, phases=result)
