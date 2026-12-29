import json

import pytest

from experiments.ordered_study import files, panels, reviews


def test_seeded_replay_keeps_bid_order_and_fresh_review_streams():
    c = dict(prefix=[52, 53], seed=0xD981 << 48, id="d981000000000000-2")
    assert panels.bank_input(c, 0, 128).split()[:4] == [
        str(c["seed"]),
        "52,53",
        "outer",
        "128",
    ]
    select = [list(reviews.inputs(c, "select", k, 96, ["A", "B"])) for k in (0, 1)]
    assert [[r["arm"] for r in pair] for pair in select] == [["A", "B"], ["B", "A"]]
    for a, b in select:
        assert a["seed"] == b["seed"]
        assert a["text"].split()[:11] == b["text"].split()[:11]
    streams = [pair[0]["seed"] for pair in select]
    streams.extend(
        next(reviews.inputs(c, "review", k, 512, ["A"]))["seed"] for k in (0, 1)
    )
    assert len(set(streams)) == 4


def test_review_order_skips_previous_and_supplemental_views(tmp_path):
    p = tmp_path / "natural-000"
    p.mkdir()
    (p / "accepted").touch()
    cases = [
        dict(id=str(k), cohort="natural", seed=k, turn=2, stages=["later"])
        for k in range(7)
    ]
    files.lines(
        p / "panel.jsonl",
        [*reversed(cases), dict(cases[-1], id="extra", stages=["partner-asker"])],
    )
    taken = tmp_path / "price-000"
    taken.mkdir()
    files.lines(taken / "panel.jsonl", cases[:2])
    assert reviews.select(tmp_path, "natural", 1) == cases[2:6]
    with pytest.raises(FileExistsError):
        files.lines(p / "panel.jsonl", [])


def test_refuse_probe_swap_or_resume_after_pause(tmp_path):
    q = tmp_path / "probe"
    q.write_text("test data")
    (tmp_path / "probe.json").write_text(json.dumps({"sha": "unrelated"}))
    with pytest.raises(ValueError, match="Binary mismatch"):
        files.run(tmp_path, tmp_path, "labels", [])
    (tmp_path / "pause").touch()
    with pytest.raises(ValueError, match="paused"):
        files.run(tmp_path, tmp_path, "labels", [])
