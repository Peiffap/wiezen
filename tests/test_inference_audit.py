"""Small duplicate examples without archived games or an installed wheel."""

import json

import pytest

from experiments.inference_audit import (
    analyse,
    card_stage,
    compare_pair,
    load,
    neutral_control,
)


def troel(mask=3, reply=8, scores=(6, 6, -6, -6)):
    trace = [[p, 52, 8, 1, 1, 0] for p in range(4)]
    trace += [
        [0, 12, 1, 0, 0, None],
        [1, reply, 2, 1, 1, 0],
        [2, 2, 1, 0, 0, None],
        [3, 5, 1, 0, 0, None],
    ]
    return dict(
        seed=42,
        mask=mask,
        contract="Troel",
        scores=list(scores),
        visits=[1, 2, 1, 1],
        trace=trace,
    )


def test_complementary_pairs_cancel_unchanged_scores_and_track_first_difference():
    a = troel()
    b = troel(12)
    assert compare_pair(a, b) == ("identical", 8, 0)
    b = troel(12, 9, (-4, -4, 4, 4))
    assert compare_pair(a, b) == ("play", 5, 20)
    assert compare_pair(b, a) == ("play", 5, 20)
    assert card_stage(a, 5) == "after mandatory lead"
    assert card_stage(a, 6) == "later play"
    b["trace"][2][1] = 73
    assert compare_pair(a, b) == ("auction", 2, 20)


def test_pair_and_probe_reject_inconsistent_data():
    with pytest.raises(ValueError, match="opposite masks"):
        compare_pair(troel(), troel(6))
    with pytest.raises(ValueError, match="terminal"):
        compare_pair(troel(), troel(12, scores=(4, 4, -4, -4)))
    with pytest.raises(ValueError, match="differs"):
        analyse([[troel()]], "end 42 0 0 0 0 Troel")
    with pytest.raises(ValueError, match="Incomplete"):
        analyse([[troel()]], "end 42 6 6 -6 -6 Troel")


def test_only_pinned_inputs_are_accepted(tmp_path):
    (tmp_path / "build.json").write_text(
        json.dumps(dict(revision="wrong", sha256="wrong"))
    )
    path = tmp_path / "games.jsonl"
    path.write_text("")
    with pytest.raises(ValueError, match="preserved"):
        load(tmp_path)
    with pytest.raises(ValueError, match="binary"):
        neutral_control(path)
