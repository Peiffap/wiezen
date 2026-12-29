"""Artificial zero-sum matrices only. No play, real records or outcome labels."""

import json
import sys
from itertools import permutations

import numpy as np
import pytest

from experiments import vraag_incentives as audit


def matrix(deal, *, sender=-3, listener=-1, joint=2, scale=1):
    for repeat in range(2):
        for a, b in permutations(range(4), 2):

            def scores(x, y):
                result = [0] * 4
                result[a], result[b] = x * scale, y * scale
                result[next(s for s in range(4) if s not in (a, b))] = -(x + y) * scale
                return result

            # 10 must be invariant to the assignment of b.
            single = [-sender * scale] * 4
            single[a] = 3 * sender * scale
            yield {
                "deal": deal,
                "repeat": repeat,
                "asker": a,
                "responder": b,
                "00": [1, -1, repeat, -repeat],
                "10": single,
                "01": scores(-listener, listener),
                "11": scores(joint, joint),
            }


@pytest.mark.parametrize(
    ("sender", "listener", "joint", "pattern"),
    [
        (-3, -3, 2, "prisoners_dilemma"),
        (-1, -1, 2, "coordination"),
        (-3, -1, 2, "neither_established"),  # Only the listener wants to depart.
        (-1, -1, 1, "neither_established"),  # Indifferent after adoption.
        (1, 1, 2, "neither_established"),  # Both can switch profitably alone.
        (-3, -3, -1, "neither_established"),  # Mutual adoption hurts.
    ],
)
def test_role_incentives(sender, listener, joint, pattern):
    rows = [
        r
        for i, d in enumerate(["x", "y"], 1)
        for r in matrix(d, sender=sender, listener=listener, joint=joint, scale=i)
    ]
    result = audit.summarize(["x", "y"], reversed(rows))
    assert result["interval_pattern"] == pattern
    assert (result["deals"], result["games"]) == (2, 192)
    assert result["cells"]["11"]["other_two"] == -3 * joint
    effects = result["effects"]
    expected = [
        3 * sender,
        listener,
        joint + listener,
        joint + sender,
        joint,
        joint,
        joint + sender - listener,
    ]
    for name, value in zip(audit.CONTRASTS, expected, strict=True):
        assert effects[name]["mean"] == value * 1.5
        assert effects[name]["leave_one_out"] == sorted((value, 2 * value))


def test_keep_zero_effect_deals_and_distinct_repeats():
    rows = [*matrix("one", sender=-1), *matrix("two", scale=0)]
    for row in rows:
        if row["repeat"] or row["deal"] == "two":
            for key in audit.CELLS:
                row[key] = row["00"]
    result = audit.summarize(["one", "two"], rows)
    assert result["interval_pattern"] == "neither_established"
    assert result["effects"]["asker_vs_ordinary"] == dict(
        mean=-0.75,
        interval=[-1.5, 0],
        leave_one_out=[-1.5, 0],
        worst=-1.5,
        p05=pytest.approx(-1.425),
        losses=1,
        ties=1,
        gains=0,
    )
    assert result["effects"]["responder_interaction"]["mean"] == 0.5


def test_common_resamples_and_distinct_interval_families(monkeypatch):
    x = np.arange(100_000)

    def fixed(effects):
        assert effects.shape == (2, 7)
        return np.repeat(x[:, None], 7, axis=1)

    monkeypatch.setattr(audit, "_bootstrap", fixed)
    result = audit.summarize(["x", "y"], [*matrix("x"), *matrix("y")])
    for key, stats in result["effects"].items():
        p = 0.025 if key == "responder_interaction" else 0.05 / 12
        assert stats["interval"] == pytest.approx([p * 99_999, (1 - p) * 99_999])


@pytest.mark.parametrize(
    "damage",
    [
        {"deal": "unknown"},
        {"asker": True},
        {"responder": 0},
        {"repeat": -1},
        {"repeat": 2},
        {"asker": 4},
        {"future": 1},
        {"11": [1, 2, -3]},
        {"11": [1, 1, -1, 0]},
        {"01": [False, 0, 0, 0]},
        {"10": [1.0, 0, 0, -1]},
        {"00": [0, 0, 0, 0]},
        {"10": [-9, 3, 2, 4]},
    ],
)
def test_reject_invalid_or_inconsistent_cells(damage):
    rows = [*matrix("x"), *matrix("y")]
    rows[0].update(damage)
    with pytest.raises(ValueError):
        audit.summarize(["x", "y"], rows)


def test_require_preassigned_complete_deals():
    rows = [*matrix("x"), *matrix("y")]
    for deals, bad in [
        (["x", "y", "z"], rows),
        (["x", "y", "x"], rows),
        (["x", "y"], rows[:-1]),
        (["x", "y"], rows + [rows[0]]),
        (["x", "x"], rows),
        (["x"], list(matrix("x"))),
    ]:
        with pytest.raises(ValueError):
            audit.summarize(deals, bad)


def test_cli(tmp_path, monkeypatch, capsys):
    ids, data = tmp_path / "ids", tmp_path / "terminal"
    ids.write_text('["x","y"]')
    data.write_text("".join(json.dumps(r) + "\n" for r in [*matrix("x"), *matrix("y")]))
    monkeypatch.setattr(sys, "argv", ["audit", str(ids), str(data)])
    audit.main()
    assert json.loads(capsys.readouterr().out)["deals"] == 2
    data.write_text('{"deal":"x","deal":"y"}\n')
    with pytest.raises(ValueError, match="Duplicate JSON"):
        audit.main()
