"""Scheduler, accounting and CLI tests with a stubbed match and no model imports."""

import io
import json
import math
import sys
from collections import Counter
from statistics import fmean
from types import SimpleNamespace

import evaluate
import pytest


def test_each_copy_sees_every_hand_and_all_six_layouts_balance():
    counts = Counter()
    for board in range(6):
        games = list(evaluate.rotations(board))
        assert len(games) == 4
        assert all(sorted(seats) == list(range(4)) for seats in games)
        assert all(sorted(copy) == list(range(4)) for copy in zip(*games, strict=True))
        masks = {sum(1 << p for p in seats[:2]) for seats in games}
        assert len(masks) == 4
        counts.update(masks)
    assert counts == {mask: 4 for mask in (3, 5, 6, 9, 10, 12)}


def test_board_statistics_and_sweeps():
    assert evaluate.elo_delta([0]) == 0
    assert evaluate.elo_delta([20, 0, -1]) == 0
    assert evaluate.elo_delta([1, 0]) == pytest.approx(400 * math.log10(2))
    assert evaluate.elo_delta([-2, -3]) == pytest.approx(-evaluate.elo_delta([1, 2]))
    assert evaluate.interval([2], fmean) is None
    assert evaluate.interval([1, 2], evaluate.elo_delta) is None
    assert evaluate.interval([-2, 2], fmean) == (-2, 2)
    summary = evaluate.summarize("candidate", [(16, -16), (0, 0)])
    assert "points/seat +1.00 vs -1.00" in summary
    assert "gap +2.00" in summary and "W/D/L 1/1/0" in summary


def options(*args):
    return evaluate.parse_args(
        ["net.safetensors", "--output", "ignored.jsonl", "--reference", *args]
    )


def test_budgets():
    args = options("live", "--card-ms", "12")
    assert (args.card_ms, args.bid_ms, args.simulations) == (12, 300, 0)
    assert options("live", "--bid-ms", "123").bid_ms == 123
    args = options("fixed.safetensors", "--simulations", "8")
    assert (args.card_ms, args.bid_ms, args.simulations) == (0, 0, 8)
    with pytest.raises(SystemExit):
        options("live", "--simulations", "4")
    with pytest.raises(SystemExit):
        options("initial", "--card-ms", "5", "--simulations", "4")
    with pytest.raises(SystemExit):
        options("live", "--boards", "0")


@pytest.mark.parametrize("workers", ["1", "2"])
def test_candidate_games_share_deal_and_record_raw_results(workers):
    args = options(
        "live",
        "--boards",
        "2",
        "--seed",
        "14",
        "--workers",
        workers,
        "--reference-clock",
        "250",
        "6250",
    )
    log = io.StringIO()

    def match(
        weights,
        reference,
        seed,
        mask,
        card_ms,
        bid_ms,
        simulations,
        policy_only,
        reference_clock,
    ):
        assert reference_clock == (250, 6250)
        assert not policy_only
        assert reference is None and (card_ms, bid_ms, simulations) == (10, 250, 0)
        return "Solo", [75, -25, -25, -25], [0] * 4, [0.1] * 4

    for name in ("early", "late"):
        summary = evaluate.evaluate(args, name, (), None, match, log)
        assert "W/D/L 0/2/0" in summary
    records = [json.loads(line) for line in log.getvalue().splitlines()]
    games = [(g["seed"], g["mask"]) for g in records]
    assert games[:8] == games[8:]
    assert [s for s, _ in games[:8]] == [14] * 4 + [15] * 4
    assert records[-1]["candidate"] == "late"
    assert records[-1]["reference_card_ms"] == 250
    assert records[-1]["reference_bid_ms"] == 6250
    assert records[-1]["scores"] == [75, -25, -25, -25]


def test_fixed_reference_loaded_once_and_log_never_overwritten(tmp_path, monkeypatch):
    models = []

    def load(path):
        models.append(path.name)
        return SimpleNamespace(export=lambda: path.name)

    def match(
        candidate,
        reference,
        seed,
        mask,
        card_ms,
        bid_ms,
        simulations,
        policy_only,
        reference_clock,
    ):
        assert policy_only
        assert candidate in ("early", "late") and reference == "0016384.safetensors"
        assert (card_ms, bid_ms, simulations) == (0, 0, 4)
        return "Redeal", [0] * 4, [4] * 4, [0.01] * 4

    monkeypatch.setitem(sys.modules, "model", SimpleNamespace(load=load))
    monkeypatch.setitem(
        sys.modules,
        "wiezen_core",
        SimpleNamespace(
            _wiezen_core=SimpleNamespace(rl_match=match, RL_SEARCH="observer_puct_v1")
        ),
    )
    monkeypatch.delenv("RAYON_NUM_THREADS", raising=False)
    source = tmp_path / "reference"
    source.mkdir()
    (source / "0002048.safetensors").touch()
    (source / "0016384.safetensors").touch()
    log = tmp_path / "games.jsonl"
    args = [
        "--output",
        str(log),
        "--boards",
        "1",
        "--reference",
        str(source),
        "--simulations",
        "4",
        "--policy-only",
        "early",
        "late",
    ]
    evaluate.main(args)
    assert models == ["0016384.safetensors", "early", "late"]
    content = log.read_text()
    assert len(content.splitlines()) == 8
    for row in map(json.loads, content.splitlines()):
        assert row["reference"] == str(source / "0016384.safetensors")
        assert row["candidate_mode"] == "policy_only"
        assert row["reference_mode"] == "observer_puct_v1"
    with pytest.raises(FileExistsError):
        evaluate.main(args)
    assert log.read_text() == content


def test_benchmark_gate_requires_board_coverage_and_real_points():
    status = evaluate.challenge_status
    assert "More data" in status([1] * 54)
    assert "More data" in status([1] * 20 + [0] * 40)
    assert "More data" in status([1] * 61)
    assert "Keep" in status([1] * 41 + [-1] * 19)
    assert "Keep" in status([1] * 49 + [-8] * 11)
    assert "Add" in status([1] * 45 + [-1] * 15)
    assert "Add" in status([1] * 60)
    assert "frozen MCTS" in status([1] * 60, live=False)
    with pytest.raises(SystemExit):
        options("frozen", "--reference-clock", "250", "6250")
    with pytest.raises(SystemExit):
        options("live", "--reference-clock", "0", "0")


def test_screened_match_logs_both_modes_and_work():
    from match_dashboard import render

    args = options("live", "--engine", "paired", "--boards", "1")
    out = io.StringIO()

    def match(*params):
        assert params[-2:] == (True, False)
        return ("Redeal", [0] * 4, [12] * 4, [1.0] * 4), [
            {"decisions": 1, "skipped": 2}
        ] * 4

    evaluate.evaluate(args, "model", (), None, match, out)
    games = list(map(json.loads, out.getvalue().splitlines()))
    assert all(g["candidate_mode"] == "paired_v1" for g in games)
    page = render(games, 1)
    assert "Rust paired v1 vs Rust A" in page and "16 skipped" in page
    with pytest.raises(SystemExit):
        options("live", "--reference-engine", "paired")
    with pytest.raises(SystemExit):
        options("reference", "--engine", "paired", "--simulations", "5")


def test_adaptive_work_is_separated_from_full_settlements():
    from match_dashboard import render

    args = options("live", "--engine", "adaptive", "--boards", "1")
    out = io.StringIO()

    def match(*params):
        assert params[-2:] == (2, 0)
        return ("Redeal", [0] * 4, [0] * 4, [0.0] * 4), [
            {"decisions": 1, "capped": 3, "full": 5}
        ] * 4

    evaluate.evaluate(args, "model", (), None, match, out)
    result = render(list(map(json.loads, out.getvalue().splitlines())), 1)
    assert (
        "Rust adaptive v2" in result
        and "24 capped" in result
        and "40 full evaluations" in result
    )
