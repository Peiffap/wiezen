"""Private-position sampling, score units, evidence, and resumable output."""

import json
from collections import Counter

import pytest

from experiments import positions as bench

native = bench.native
compiled = pytest.mark.skipif(
    not hasattr(native, "position_search"), reason="requires the position benchmark"
)


def test_quota_and_split_are_reproducible():
    schedule = list(bench.schedule())
    assert schedule == list(bench.schedule())
    assert Counter(s for s, _ in schedule) == dict(
        dev=2000, holdout=1000, diagnostic=48
    )
    assert (
        Counter(k for _, k in schedule) == bench.BIDS | bench.CARDS | bench.DIAGNOSTICS
    )
    assert sum(k in bench.BIDS for _, k in schedule) == 1000
    assert set(k for _, k in schedule[:25]) == set(bench.BIDS | bench.CARDS)


def test_recover_only_incomplete_tail_and_reject_duplicates(tmp_path):
    path = tmp_path / "log"
    path.write_bytes(b'{"id":1}\n{"id":')
    assert bench.history(path) == {1: {"id": 1}}
    assert path.read_bytes() == b'{"id":1}\n'
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(ValueError, match="Duplicate"):
        bench.history(path)


def test_confirmation_samples_are_independent_of_players():
    row = dict(id=4, value=2, actions=[[53, 2, 8], [52, 1, 8]], gap_se=[0.0, 0.6])
    assert bench.needs_confirmation(row)
    assert not bench.needs_confirmation(dict(row, gap_se=[0, 0.3]))
    assert bench.needs_confirmation(dict(row, id=10, gap_se=[0, 0.3]))
    assert not bench.needs_confirmation(dict(row, id=10, actions=[]))


@compiled
@pytest.mark.parametrize(
    "scenario",
    [
        "opening",
        "alone",
        "reopened",
        "multi",
        "late",
        "swapped",
        "open",
        "forced_open",
        "exchange",
    ],
)
def test_review_all_actions_in_legal_order_and_validate_observation(scenario):
    for seed in range(1000):
        v = native.position_case(seed, scenario)
        if v:
            break
    assert v
    case = dict(seed=seed, id=19, **dict(zip(bench.FIELDS, v, strict=True)))
    result = bench.search(case, "review", "review", 3)
    assert result["choice"] in case["legal"]
    if scenario in ("exchange", "forced_open"):
        assert not result["actions"] and result["ms"] == 0
        return
    assert result["draws"] == 3 and result["full"] >= 3
    # A late hand can finish entirely by forced replies without a tree.
    if scenario == "opening":
        assert result["visits"] > 0
    assert [a for a, _, _ in result["actions"]] == case["legal"]
    best = case["legal"].index(result["choice"])
    assert result["gap_se"][best] == 0
    assert all(0 <= p <= 1 for p in result["positive_actions"])
    assert result["positive"] == result["positive_actions"][best]
    assert result["value"] == max(x[1] for x in result["actions"])
    if scenario == "alone":
        assert result["actions"][1] == (81, 0.0, 3)
        assert result["positive_actions"][1] == 0
    with pytest.raises(ValueError, match="changed position"):
        native.position_search(seed, v[0], "bad", "review", 100, 1234, 3)


@compiled
def test_driver_resumes_and_detects_changed_inputs(tmp_path, monkeypatch):
    folder = tmp_path / "sample"
    monkeypatch.setattr(
        bench, "schedule", lambda: iter([("dev", "opening"), ("holdout", "late")])
    )
    bench.main(["generate", str(folder)])
    args = ["run", str(folder), "--name", "test", "--fixed", "3"]
    bench.main(args)
    out = folder / "runs/test/results.jsonl"
    original = out.read_text()
    assert len(original.splitlines()) == 1
    assert json.loads(original)["draws"] == 3
    bench.main(args)
    assert out.read_text() == original
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main([*args, "--engine", "contract_ranks"])
    (folder / "cases.jsonl").write_text("")
    with pytest.raises(ValueError, match="library"):
        bench.main(args)


@compiled
def test_extend_keeps_completed_rows_and_rejects_changed_settings(
    tmp_path, monkeypatch
):
    folder = tmp_path / "longer"
    monkeypatch.setattr(
        bench,
        "schedule",
        lambda: iter([("dev", "opening"), ("dev", "late"), ("holdout", "open")]),
    )
    bench.main(["generate", str(folder)])
    args = ["run", str(folder), "--name", "sample", "--workers", "1", "--fixed", "3"]
    bench.main([*args, "--limit", "1"])
    path = folder / "runs/sample/results.jsonl"
    before = path.read_bytes()
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main([*args, "--extend", "--engine", "contract_ranks"])
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main(args)
    bench.main([*args, "--extend"])
    assert path.read_bytes().startswith(before)
    assert list(bench.history(path)) == [0, 1]
    with pytest.raises(ValueError, match="Incompatible"):
        bench.main([*args, "--extend", "--limit", "1"])


@compiled
@pytest.mark.parametrize("engine", ["stratified", "stratified_ranks"])
@pytest.mark.parametrize(
    "scenario", ["opening", "alone", "swapped", "late", "troel", "open"]
)
def test_stratified_search_is_repeatable_and_keeps_actions_legal(engine, scenario):
    for seed in range(1000):
        v = native.position_case(seed, scenario)
        if v:
            break
    assert v

    def run():
        row = native.position_search(seed, v[0], v[-1], engine, 15000, 99211, 16)
        row.pop("elapsed_ms")
        return row

    first = run()
    assert first == run()
    assert first["choice"] in v[2]
    assert 0 < first["draws"] <= 16
    assert 0 <= first["positive"] <= 1
    if scenario == "opening":
        assert first["confirmations"] == 8
