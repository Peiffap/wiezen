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
    args = options("live")
    assert (args.card_ms, args.bid_ms, args.simulations) == (1000, 15000, 0)
    assert args.boards == 102
    for flag, v in [("--card-ms", "999"), ("--bid-ms", "14999"), ("--boards", "99")]:
        with pytest.raises(SystemExit):
            options("live", flag, v)
    with pytest.raises(SystemExit):
        options("live", "--reference-clock", "1000", "14000")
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
        "--seed",
        "14",
        "--workers",
        workers,
        "--reference-clock",
        "1250",
        "18750",
    )
    args.boards = 2  # Stubbed scheduler test.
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
        assert reference_clock == (1250, 18750)
        assert not policy_only
        assert reference is None and (card_ms, bid_ms, simulations) == (1000, 15000, 0)
        return "Solo", [75, -25, -25, -25], [0] * 4, [0.1] * 4

    for name in ("early", "late"):
        summary = evaluate.evaluate(args, name, (), None, match, log)
        assert "W/D/L 0/2/0" in summary
    records = [json.loads(line) for line in log.getvalue().splitlines()]
    games = [(g["seed"], g["mask"]) for g in records]
    assert games[:8] == games[8:]
    assert [s for s, _ in games[:8]] == [14] * 4 + [15] * 4
    assert records[-1]["candidate"] == "late"
    assert records[-1]["reference_card_ms"] == 1250
    assert records[-1]["reference_bid_ms"] == 18750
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
    assert "Keep" in status([1] * 69 + [-1] * 33)
    assert "Keep" in status([1] * 82 + [-8] * 20)
    assert "Add" in status([1] * 80 + [-1] * 22)
    assert "Add" in status([1] * 102)
    assert "frozen MCTS" in status([1] * 102, live=False)
    with pytest.raises(SystemExit):
        options("frozen", "--reference-clock", "250", "6250")
    with pytest.raises(SystemExit):
        options("live", "--reference-clock", "0", "0")


def test_screened_match_logs_both_modes_and_work():
    from match_dashboard import render

    args = options("live", "--engine", "paired")
    args.boards = 1  # Stubbed scheduler test.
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
    assert (
        "Rust · two-trick screening vs Rust · full rollouts" in page
        and "16 skipped" in page
    )
    with pytest.raises(SystemExit):
        options("live", "--reference-engine", "paired")
    with pytest.raises(SystemExit):
        options("reference", "--engine", "paired", "--simulations", "5")


def test_adaptive_work_is_separated_from_full_settlements():
    from match_dashboard import render

    args = options("live", "--engine", "adaptive")
    args.boards = 1  # Stubbed scheduler test.
    out = io.StringIO()

    def match(*params):
        assert params[-2:] == (2, 0)
        return ("Redeal", [0] * 4, [0] * 4, [0.0] * 4), [
            {"decisions": 1, "capped": 3, "full": 5}
        ] * 4

    evaluate.evaluate(args, "model", (), None, match, out)
    result = render(list(map(json.loads, out.getvalue().splitlines())), 1)
    assert (
        "Rust · two-trick screening with rechecks" in result
        and "24 capped" in result
        and "40 full evaluations" in result
    )


@pytest.mark.parametrize(
    "engine,mode,index",
    [
        ("incumbent", "incumbent_v1", 3),
        ("contraction", "contract_ranks", 5),
        ("inference", "inference", 6),
        ("uniform", "uniform", 7),
    ],
)
def test_weightless_rust_players_share_one_long_clock_anchor(engine, mode, index):
    from league import LONG_ANCHOR, fit, player
    from match_dashboard import render

    args = evaluate.parse_args(
        ["--engine", engine, "--reference", "live", "--output", "ignored.jsonl"]
    )
    assert not args.candidates and (args.boards, args.card_ms, args.bid_ms) == (
        102,
        1000,
        15000,
    )
    with pytest.raises(SystemExit):
        options("live", "--engine", engine)
    args.boards = 1
    out = io.StringIO()

    def match(*params):
        assert params[:2] == (None, None) and params[-2:] == (index, 0)
        return ("Redeal", [0] * 4, [15] * 4, [1.0] * 4), [
            dict(
                decisions=3,
                eliminated=2,
                capped=1,
                skipped=4,
                plays=3,
                play_us=1500000,
                play_visits=12,
                draws=15,
                grouped_cards=2 if engine == "contraction" else 0,
            )
        ] * 4

    evaluate.evaluate(args, "live", None, None, match, out)
    games = list(map(json.loads, out.getvalue().splitlines()))
    left, right = [player(games[0], side) for side in ("candidate", "reference")]
    assert left == (mode, "", 1000, 15000) and right == LONG_ANCHOR
    partial = render(games[:1], 1)
    assert "Board 1 in progress" in partial and "60 visits" in partial
    assert "per seat" not in partial
    if engine == "incumbent":
        assert "4 cards eliminated" in partial
    elif engine == "contraction":
        assert "consecutive rank grouping" in partial
    else:
        assert engine in partial
    ratings = fit([(None, left, right, [1, -1, 1])], LONG_ANCHOR)
    assert ratings[left][0] > ratings[right][0] == 1500
    page = render(games, 1)
    if engine == "incumbent":
        assert "8 cut mid-play" in page
    elif engine == "contraction":
        assert "16 legal cards reused a representative" in page
    assert (
        "16 cards eliminated" in page
        and "120 visits" in page
        and "5.0 hidden hands per choice" in page
        and "8 tree visits/s" in page
    )


def test_auction_pruning_compares_against_same_card_player():
    from match_dashboard import render

    flags = [
        "--engine",
        "auction",
        "--reference-engine",
        "incumbent",
        "--output",
        "ignored",
        "--reference",
    ]
    with pytest.raises(SystemExit):
        evaluate.parse_args([*flags, "net"])
    args = evaluate.parse_args([*flags, "live"])
    args.boards = 1
    out = io.StringIO()

    def match(*params):
        assert params[:2] == (None, None) and params[-2:] == (4, 3)
        return ("Redeal", [0] * 4, [15] * 4, [1.0] * 4), [
            dict(bids=1, bid_eliminated=2, bid_skipped=10, bid_private_skips=11)
        ] * 4

    evaluate.evaluate(args, "live", None, None, match, out)
    page = render(list(map(json.loads, out.getvalue().splitlines())), 1)
    assert "Rust · early bid and card pruning vs Rust · early card pruning" in page
    assert "16 bids eliminated" in page and "88 private card trials skipped" in page


def test_forecasts_match_seat_and_filter_missing_predictions_and_exchanges():
    from match_dashboard import forecasts, render
    from test_progress import board

    games = list(map(json.loads, board(8)))
    game = games[0]
    game["contract"] = "Miserie"
    assert game["mask"] == 3
    game["trace"] = [
        [0, 72, 27, 1, 2, 0.0],
        [1, 52, 4, 1, 2, None],
        [2, 10, 40, 1, 2, 99.0],
        [2, 82, 40, 1, 2, 99.0],
        [1, 9, 1, 0, 0, None],
        [2, 5, 3, 1, 2, -4.0],
        [3, 4, 2, 1, 2, -8.0],
    ]
    assert list(forecasts(games)) == [
        ("Candidate", "Bid", 1, 2, 0.0, 5.0, 5.0),
        ("Reference", "Card", 2, 2, -6.0, -5.0, 2.0),
    ]
    page = render(games, 1)
    assert "Mean absolute error" in page
    assert 'points<strong><b class="win">+40</b></strong>+5.00 per seat' in page
    assert 'points<strong><b class="loss">-40</b></strong>-5.00 per seat' in page
    assert "Mean absolute error" not in render(games[:3], 1)


def test_troela_opposing_seats_cancel_without_erasing_previous_points():
    from match_dashboard import render
    from test_progress import board

    games = list(map(json.loads, board(8)))
    troela = list(map(json.loads, board(9, 1)))
    for game in troela:
        game.update(contract="Troela", scores=[4, 4, -4, -4])
    page = render(games + troela, 2)
    assert 'Troela <b class="">+0</b><br><small>+4 / -4</small>' in page
    assert '<td><b class="">+0</b></td><td><b class="win">+40</b></td>' in page
    assert "<title>Board 2 · +40</title>" in page
    assert 'points<strong><b class="win">+40</b></strong>+2.50 per seat' in page


def test_inference_and_uniform_have_distinct_rust_routes_and_no_model():
    from league import player
    from match_dashboard import render

    args = evaluate.parse_args(
        [
            "--engine",
            "inference",
            "--reference-engine",
            "uniform",
            "--reference",
            "live",
            "--output",
            "ignored.jsonl",
        ]
    )
    args.boards = 1
    out = io.StringIO()

    def match(*params):
        assert params[:2] == (None, None) and params[-2:] == (6, 7)
        assert params[4:6] == (1000, 15000)
        return ("Redeal", [0] * 4, [0] * 4, [0.0] * 4), [{}] * 4

    evaluate.evaluate(args, "live", None, None, match, out)
    games = list(map(json.loads, out.getvalue().splitlines()))
    assert player(games[0], "candidate")[0] == "inference"
    assert player(games[0], "reference")[0] == "uniform"
    assert "overcalls" in render(games, 1)
