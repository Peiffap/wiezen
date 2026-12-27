"""Balanced seating, reporting and paired ratings without a timed run."""

import itertools
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

import rules
import strategy
from experiments import duplicate, ratings, tournament_four_player
from experiments.tournament_four_player import _metrics


def test_all_rotations_play_identical_hands_and_opponents_balance(monkeypatch):
    def play(index, seed, configs, *, single_deal):
        assert single_deal
        return dict(
            agent_by_seat=[(p - index) % 4 for p in range(4)],
            card_time=[duplicate.CONFIGS.index(c) for c in configs],
        )

    monkeypatch.setattr(duplicate, "play_game", play)
    monkeypatch.setattr(duplicate.strategy, "require_native", lambda: None)
    games = [duplicate.rotation((i, 7)) for i in range(24)]
    assert {tuple(g["agent_by_seat"]) for g in games} == set(
        itertools.permutations(range(4))
    )
    for offset in range(0, 24, 4):
        for seat in range(4):
            assert {
                g["agent_by_seat"][seat] for g in games[offset : offset + 4]
            } == set(range(4))
    assert all(g["card_time"] == list(range(4)) for g in games)


def test_metrics_distinguish_deals_from_evaluations():
    data = _metrics(
        [dict(attempts=220, samples=220), dict(attempts=220, samples=120)], 0.1, 0.1
    )
    assert data["draws"] == 220
    assert data["evaluations"] == 340


@pytest.mark.parametrize("baseline", ["rust_previous", "rust"])
def test_duplicate_cli_dispatches_the_recorded_lineup(
    tmp_path, monkeypatch, baseline, capsys
):
    output = tmp_path / "match.jsonl"
    argv = ["duplicate", "--boards", "1", "--output", str(output)]
    if baseline != "rust":
        argv.extend(["--baseline", baseline, "--bid-multiplier", "1.5"])
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setenv("RAYON_NUM_THREADS", "1")
    monkeypatch.setattr(duplicate, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(strategy, "require_native", lambda: None)

    def play(index, seed, configs, *, single_deal):
        return dict(
            game=index + 1,
            shuffle_block=0,
            agent_by_seat=[(p - index) % 4 for p in range(4)],
            configs=configs,
            contract="Redeal",
            dealer=3,
            turned_card="S2",
            original_hands=[[s + r for r in rules.RANKS] for s in "HCDS"],
            played_records=[],
            bids=[
                dict(
                    seat=p,
                    action="Pass",
                    alternatives=[
                        dict(
                            action="Pass",
                            samples=2,
                            expected_score=0,
                            effective_samples=2,
                        )
                    ],
                    analysis=dict(
                        draws=2,
                        evaluations=4,
                        seconds=0.1,
                        options=2,
                        expected_score=0,
                        positive_probability=0,
                        tree_visits=17,
                    ),
                )
                for p in range(4)
            ],
            card_searches=[],
            score_changes=[0] * 4,
        )

    monkeypatch.setattr(duplicate, "play_game", play)
    duplicate.run()
    header, *games = map(json.loads, output.read_text().splitlines())
    assert len(games) == 4
    assert "Passing and alternatives" in output.with_suffix(".report.md").read_text()
    assert "mean_tree_visits" in output.with_suffix(".steps.csv").read_text()
    final = output.with_suffix(".live.html").read_text()
    console = capsys.readouterr().out
    report = output.with_suffix(".report.md").read_text()
    assert header["comparison"]
    for note in header["comparison"].values():
        assert note in final and note in console and note in report
    assert "4 of 4 games" in final and 'http-equiv="refresh"' not in final
    assert [c["engine"] for c in header["players"]] == [
        baseline,
        baseline,
        "rust",
        "rust",
    ]
    assert [c["budget"] for c in header["players"]] == [0.1, 0.25, 0.1, 0.25]
    multiplier = 25 if baseline == "rust" else 1.5
    if baseline == "rust":
        assert header["baseline"] == "current"
        assert [ratings.behavior.policy(p) for p in header["players"]] == [
            (True, False)
        ] * 2 + [(True, True)] * 2
    assert header["bid_multiplier"] == multiplier
    assert [c["bid_budget"] for c in header["players"]] == pytest.approx(
        [c["budget"] * multiplier for c in header["players"]]
    )
    assert all(g["configs"] == header["players"] for g in games)
    assert header["skip_single_card"] == ["rust"]
    assert len({p["name"] for p in header["players"]}) == 4


def test_previous_policy_switches_by_agent_and_restores(monkeypatch):
    configs = duplicate.lineup("rust_previous")
    native = strategy._rust_core
    monkeypatch.setattr(strategy, "_previous_policy", False)
    monkeypatch.setattr(strategy, "require_native", lambda: native)

    def auction(hand, *, bids, time_budget, **kwargs):
        seat = (1 + len(bids)) % 4
        assert strategy._rust_core is native
        assert strategy._previous_policy == (seat < 2)
        assert time_budget == configs[seat]["bid_budget"]
        return [
            dict(
                action="Pass" if bids else "Solo", samples=2, contract_probability=None
            )
        ]

    def play(hand, played, records, trick, tricks, seat, *args, **kwargs):
        assert strategy._previous_policy == (seat < 2)
        assert kwargs["time_budget_seconds"] == configs[seat]["budget"]
        legal = strategy.legal_cards(hand, trick, None)
        assert seat < 2 or len(legal) > 1
        return [dict(card=min(legal), samples=1)]

    monkeypatch.setattr(strategy, "auction_tree_advice", auction)
    monkeypatch.setattr(strategy, "recommend", play)
    game = tournament_four_player.play_game(0, 7, configs, single_deal=True)
    ratings.validate_game(game)
    steps, _ = ratings.collect([[game]])
    counts = [len(steps["All plays", p]) for p in range(4)]
    completed = sum(game["tricks"])
    assert 0 < completed < 13
    assert counts[:2] == [completed, completed]
    assert all(0 < n <= completed for n in counts[2:])
    assert strategy._rust_core is native and not strategy._previous_policy
    game["card_searches"][0] = None
    with pytest.raises(ValueError, match="non-forced"):
        ratings.validate_game(game)

    def fail(*args, **kwargs):
        assert strategy._previous_policy
        raise RuntimeError("Unavailable")

    monkeypatch.setattr(strategy, "auction_tree_advice", fail)
    with pytest.raises(RuntimeError, match="Unavailable"):
        tournament_four_player.play_game(0, 7, configs)
    assert strategy._rust_core is native and not strategy._previous_policy


def test_ratings_tie_order_and_shuffle_resampling():
    assert ratings.elo([[0] * 4] * 8) == [1500] * 4
    boards = [[9, 1, 1, -11], [4, 2, 2, -8], [0, 0, 0, 0]]
    result = ratings.elo(boards)
    assert result[0] > result[1] == result[2] > result[3]
    assert sum(result) == pytest.approx(6000)
    assert ratings.elo(boards[::-1]) == result
    assert ratings.interval([1] * 4, 100) == (1, 1, 1)


def test_duplicate_report_checks_complete_rotation_and_scores(tmp_path):
    games = [
        dict(
            shuffle_block=0,
            original_hands=[[s + r for r in rules.RANKS] for s in "HCDS"],
            dealer=3,
            turned_card="S2",
            agent_by_seat=[(p - i) % 4 for p in range(4)],
            contract="Solo",
            trump=None,
            partner=None,
            declarer=0,
            target=13,
            exchange=None,
            miserie_players=None,
            played_records=[
                [p, s + r] for r in rules.RANKS for p, s in enumerate("HCDS")
            ],
            card_searches=[dict(draws=125, evaluations=245, seconds=0.1, options=2)]
            * 52,
            score_changes=[75, -25, -25, -25],
            tricks=[13, 0, 0, 0],
            bids=[
                dict(
                    seat=p,
                    action="Pass" if p else "Solo",
                    analysis=dict(
                        draws=25,
                        options=2,
                        evaluations=50,
                        seconds=0.1,
                        expected_score=0,
                        positive_probability=0.5,
                    ),
                )
                for p in range(4)
            ],
        )
        for i in range(4)
    ]
    path = tmp_path / "tournament.jsonl"
    # Historical result files can still name retired agents.
    players = [
        dict(name=f"{engine}_{ms}ms", engine=engine, budget=ms / 1000)
        for engine in ("python", "rust")
        for ms in (100, 250)
    ]
    meta = dict(boards=1, players=players, seed=10, workers=1, rayon_threads=1)

    def read():
        path.write_text("\n".join(map(json.dumps, [meta, *games])))
        return ratings.load_boards(path)

    report = ratings.report(*read())
    assert "Trick 13 | 125.0 | 125.0" in report
    assert "Trick 1 | 245.0 | 245.0" in report
    assert "25.0% | 1500.0" in report
    assert "All plays | 52 | 125.0 | 245.0 | 2,450.0" in report
    assert "Both replicas pooled" not in report
    same = dict(meta, players=duplicate.lineup("rust"))
    assert "Points per deal +0.00 [+0.00, +0.00]" in ratings.report(same, read()[1])
    csv_path = tmp_path / "steps.csv"
    ratings.export_steps(csv_path, *read())
    assert "Card,52,13,4,python_100ms,1,100.0,125.0,245.0,2.0" in csv_path.read_text()
    games[0]["score_changes"] = [0] * 4
    with pytest.raises(ValueError, match="Incorrect result"):
        read()
    games[0]["agent_by_seat"] = games[1]["agent_by_seat"]
    with pytest.raises(ValueError, match="missed a hand"):
        read()
    games.pop()
    with pytest.raises(ValueError, match="Incomplete tournament"):
        read()


def test_conditional_forecasts_use_each_declarers_own_goal():
    game = dict(
        contract="Piccolo",
        target=1,
        miserie_players=[0, 2],
        bids=[
            dict(seat=s, action="Piccolo", analysis=dict(contract_probability=prob))
            for s, prob in [(0, 0.7), (2, 0.9)]
        ],
        tricks=[1, 5, 0, 7],
        score_changes=[20, 0, -20, 0],
    )
    assert (
        ratings.contract_forecasts([[game]])[-1]
        == "| Piccolo | 2 | 80.0% | 1 | 50.0% | — | +0.00 |"
    )


@pytest.mark.parametrize(
    "name,action,seat,target,points",
    [
        ("Vraag + meegaan", "Meegaan", 0, 8, 3),
        ("Troel", "Pass", 1, 8, 6),
        ("Troela", "Pass", 1, 9, 4),
        ("Abondance 9", "Abondance 9", 1, 9, -15),
        ("Solo slim", "Solo slim", 1, 13, -90),
    ],
)
def test_forecast_selection_for_partnerships_and_solo(
    name, action, seat, target, points
):
    pair = action in ("Meegaan", "Pass")
    bids = [
        dict(
            seat=1 - seat,
            action="Vraag" if action == "Meegaan" else "Pass",
            analysis=dict(contract_probability=0.99, contract_expected_score=77),
        ),
        dict(
            seat=seat,
            action=action,
            analysis=dict(
                expected_score=9, contract_probability=0.65, contract_expected_score=2
            ),
        ),
    ]
    game = dict(
        contract=name,
        bids=bids,
        declarer=1,
        partner=0 if pair else None,
        target=target,
        tricks=[4, 5, 4, 0],
        score_changes=strategy.score_game(
            name, target, [4, 5, 4, 0], 1, 0 if pair else None
        )["score_changes"],
    )
    expected = "1 | 100.0%" if pair else "0 | 0.0%"
    assert (
        ratings.contract_forecasts([[game]])[-1]
        == f"| {name} | 1 | 65.0% | {expected} | +2.00 | {points:+.2f} |"
    )


def test_vraag_final_decisions_partial_coverage_and_redeals():
    def vraag(action, **forecast):
        bid = dict(
            seat=0,
            action="Vraag",
            analysis=dict(contract_probability=0.95, expected_score=20),
            unjoined=dict(
                action=action,
                analysis=forecast,
                alternatives=[
                    dict(
                        action="Vraag alleen",
                        contract_probability=0.2,
                        contract_expected_score=-5,
                    )
                ],
            ),
        )
        return dict(
            contract=action,
            bids=[bid],
            declarer=0,
            target=5,
            tricks=[5, 3, 2, 3],
            score_changes=[6, -2, -2, -2],
        )

    boards = [
        [
            vraag("Vraag alleen", contract_probability=0.7, contract_expected_score=4),
            vraag("Vraag alleen", expected_score=99),
            vraag("Redeal"),
            dict(contract="Redeal", bids=[dict(action="Pass")]),
        ]
    ]
    assert (
        ratings.contract_forecasts(boards)[-1]
        == "| Vraag alleen | 2 | 70.0% (1/2) | 2 | 100.0% | +4.00 (1/2) | +6.00 |"
    )
    funnel = "\n".join(ratings.vraag_funnel(boards))
    assert "3 reached the solo decision (2 accepted, 1 declined)" in funnel
    assert "1 all-pass and 1 declined Vraag" in funnel
    assert "20.0%" in funnel and "-5.00" in funnel


def test_unjoined_search_budget_and_alternatives(monkeypatch):
    config = duplicate.CONFIGS[0]
    alternatives = [
        dict(
            action="Vraag alleen",
            samples=13,
            stands_probability=1.0,
            contract_probability=0.7,
            contract_expected_score=3,
            contract_samples=13,
        ),
        dict(action="Redeal", samples=0),
    ]

    def analyse(*args, **kwargs):
        assert kwargs["time_budget"] == 2.5 and kwargs["phase"] == "ask_alone"
        return alternatives

    monkeypatch.setattr(strategy, "auction_tree_advice", analyse)
    bid, elapsed, _ = tournament_four_player._auction_decision(
        config, [], 3, "H2", [], range(4), 0, 11, phase="ask_alone"
    )
    assert bid["alternatives"] == alternatives
    assert (
        bid["analysis"]["seconds"] == elapsed
        and bid["analysis"]["budget_seconds"] == 2.5
    )
    for key in (
        "contract_expected_score",
        "contract_probability",
        "stands_probability",
        "contract_samples",
    ):
        assert bid["analysis"][key] == alternatives[0][key]
    game = dict(
        agent_by_seat=list(range(4)),
        played_records=[],
        card_searches=[],
        score_changes=[0] * 4,
        bids=[
            dict(
                seat=0,
                analysis=dict(seconds=0.34, budget_seconds=0.3),
                unjoined=dict(analysis=dict(seconds=0.2, budget_seconds=0.3)),
            )
        ],
    )
    steps, _ = ratings.collect([[game]])
    assert (
        ratings.timing_report(dict(players=[config]), steps)[-1]
        == "| rust_100ms_A | All bids | 2 | 300.0 | 270.00 | 1 | 40.00 |"
    )


def test_replay_tracks_each_declarer_on_recorded_hands():
    # Every seat plays one suit. Seat zero wins every trick during play.
    records = [[p, suit + r] for r in rules.RANKS for p, suit in enumerate("HCDS")]
    game = dict(
        contract="Miserie",
        declarer=0,
        miserie_players=[0, 1],
        target=0,
        dealer=3,
        tricks=[13, 0, 0, 0],
        played_records=records,
        original_hands=[[c for s, c in records if s == p] for p in range(4)],
    )
    if ratings.strategy._rust_core is None:
        pytest.skip("Needs Rust for replay")
    count, start, finish, changes = ratings.replay_changes(game)
    assert (count, start, finish) == (2, 1, 1)
    assert sum(changes.values()) == finish - start


def test_live_results_count_private_positions_and_rotate_scores():
    game = dict(
        game=13,
        contract="Vraag + meegaan",
        declarer=0,
        partner=3,
        tricks=[4, 3, 2, 4],
        agent_by_seat=[2, 3, 1, 0],
        score_changes=[2, -2, -2, 2],
        bids=[
            dict(
                seat=0,
                analysis=dict(tree_visits=30),
                unjoined=dict(analysis=dict(tree_visits=12)),
            )
        ],
        played_records=[(0, "D2"), (1, "D3")],
        card_searches=[None, dict(tree_visits=3456)],
    )
    row = duplicate.live.summary(game)
    assert row[:5] == (13, "Vraag + meegaan · P3+P1 8 tricks", [2, -2, 2, -2], 42, 3456)
    assert row[5][2] == (42, 0, 2, 0)
    assert row[5][3] == (0, 3456, 0, 1)
    page = duplicate.live.render(
        dict(boards=6, seed=10, players=duplicate.CONFIGS), [row]
    )
    assert 'http-equiv="refresh"' in page and "3,456" in page
    assert "earlier wins and later losses" in page
    assert "first legal card in engine order" in page
    assert "Actual and simulated players use the same ranking" in page
    older = dict(boards=6, seed=10, players=duplicate.CONFIGS, schema_version=5)
    assert "last card in engine order" in duplicate.live.render(older, [row])


def test_match_notes_distinguish_older_comparisons_and_preserve_recorded_text():
    notes = ratings.behavior.match_notes
    meta = dict(players=duplicate.lineup("rust_a"))
    assert "Adds opponent bid evidence" in notes(meta)["B · P3 and P4"]
    assert "A/A control" in notes(dict(players=duplicate.lineup("rust")))
    assert notes(dict(players=[dict(engine="python")] * 4)) == {}
    meta["comparison"] = {"A": "Description saved when the tournament ran."}
    assert notes(meta) == meta["comparison"]


def test_out_of_order_completion_keeps_duplicate_groups(tmp_path, monkeypatch):
    games = [
        dict(
            game=i + 1,
            shuffle_block=i // 4,
            agent_by_seat=[(p + i) % 4 for p in range(4)],
            dealer=3,
            turned_card="H2",
            original_hands=[],
        )
        for i in [3, 0, 2, 5, 4, 6, 7, 1]
    ]
    monkeypatch.setattr(ratings, "validate_game", lambda g: None)

    def load():
        path = tmp_path / "run.jsonl"
        path.write_text(
            "\n".join(map(json.dumps, [dict(schema_version=3, boards=2), *games]))
        )
        return ratings.load_boards(path)[1]

    assert [[g["game"] for g in b] for b in load()] == [[1, 2, 3, 4], [5, 6, 7, 8]]
    games[0]["game"] = 1
    with pytest.raises(ValueError, match="repeated"):
        load()


def test_comparison_stops_at_diverging_public_histories():
    def game(seats, card):
        return dict(
            contract="Piccolo",
            agent_by_seat=seats,
            exchange=None,
            refused=[],
            bids=[dict(seat=1, action="Piccolo", analysis=dict(options=2))],
            played_records=[(1, card), (2, "H4")],
            card_searches=[dict(options=2)] * 2,
        )

    pairs = ratings.behavior.differences(
        [[game([0, 1, 2, 3], "H2"), game([1, 2, 3, 0], "H3")]]
    )
    assert pairs[1, 2] == dict(Bid=1, Card=1, **{"Bid changed": 0, "Card changed": 1})
    assert (2, 3) not in pairs


def test_pass_and_negative_bid_values_are_separate():
    game = dict(
        agent_by_seat=[0, 1, 2, 3],
        contract="Redeal",
        score_changes=[0] * 4,
        bids=[
            dict(
                action="Vraag",
                seat=0,
                analysis=dict(options=2, expected_score=-0.2),
                alternatives=[dict(action="Pass", expected_score=-1)],
            ),
            dict(action="Pass", seat=1, analysis=dict(options=2, expected_score=0.3)),
        ],
    )
    lines = ratings.behavior.report(["A", "B", "C", "D"], [[game]])
    assert "| Vraag | 1 | +0.30 | +0.00 |" in lines
    assert "| Vraag | 1 | 1 | 1 | -1.00 | -0.20 | +0.00 |" in lines


@pytest.mark.parametrize("stage", ["card", "bid"])
def test_empty_search_retries_identical_decision_once(stage):
    attempts = []

    def decide(*args, **kwargs):
        attempts.append((args, kwargs))
        if len(attempts) == 1:
            raise ValueError(f"{stage} budget expired before a complete comparison")
        return [dict(samples=7)]

    kwargs = {"time_budget" if stage == "bid" else "time_budget_seconds": 0.25}
    rows, stats = tournament_four_player._timed_search(
        decide, ["HA"], seed=33, **kwargs
    )
    assert rows == [dict(samples=7)]
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert stats["failed_attempt_seconds"] >= 0 and stats["budget_seconds"] == 0.25
    assert stats["draws"] == 7


@pytest.mark.parametrize(
    "message,n",
    [("bad hand", 1), ("bid budget expired before a complete comparison", 2)],
)
def test_retry_cannot_hide_bad_input_or_a_second_timeout(message, n):
    calls = []

    def fail(**kwargs):
        calls.append(kwargs)
        raise ValueError(message)

    with pytest.raises(ValueError, match=message):
        tournament_four_player._timed_search(fail, time_budget=2.5)
    assert len(calls) == n


def test_failed_rotation_is_not_silently_replayed(monkeypatch):
    calls = []

    def fail(job, configs):
        calls.append(job)
        if job == (1, 33):
            raise ValueError("card budget expired before a complete comparison")
        return {"game": job[0] + 1}

    monkeypatch.setattr(duplicate, "rotation", fail)
    with (
        ThreadPoolExecutor(2) as pool,
        pytest.raises(RuntimeError, match="Failed games"),
    ):
        list(
            duplicate.completed_games(
                pool, dict(boards=1, seed=33, players=duplicate.CONFIGS)
            )
        )
    assert len(calls) == 4


def test_matched_estimates_keep_screened_options_and_separate_search_clocks():
    def game(number, order, options):
        return dict(
            game=number,
            shuffle_block=0,
            agent_by_seat=order,
            contract="Redeal",
            score_changes=[0] * 4,
            bids=[
                dict(
                    seat=0,
                    action=options[0][0],
                    analysis=dict(options=len(options)),
                    alternatives=[
                        dict(
                            action=name,
                            expected_score=ev,
                            confirmed=confirmed,
                            initial_score=ev,
                            samples=6,
                            effective_samples=6,
                        )
                        for name, ev, confirmed in options
                    ],
                )
            ],
        )

    a = game(1, [0, 1, 2, 3], [("Piccolo", 4, None), ("Pass", 1, None)])
    b = game(2, [2, 3, 0, 1], [("Pass", 2, True), ("Piccolo", -2, False)])
    players = duplicate.lineup("rust_a")
    rows = list(ratings.behavior.comparisons([[a, b]], players))
    assert [r["option"] for r in rows] == ["Piccolo", "Pass"]
    assert rows[0]["changed"] and rows[0]["ev_a"] == 4 and rows[0]["ev_b"] == -2
    assert rows[0]["confirmed_b"] is False
    assert (
        "| 100 ms | 1 | +1.00 | +2.00 | +4.00 | -2.00 | +1.00 | +2.00 | +0.00 | +0.00 |"
        in ratings.behavior.comparison_report([[a, b]], players)
    )
    b["agent_by_seat"] = [3, 2, 0, 1]
    assert not list(ratings.behavior.comparisons([[a, b]], players))


def test_matched_bid_calibration_uses_the_played_side_and_same_strain():
    def game(number, order, action, score):
        alternatives = [
            dict(
                action="Pass",
                expected_score=0,
                samples=10,
                effective_samples=10,
                initial_score=0,
                confirmed=True,
            ),
            dict(
                action="Abondance 9",
                trump="S",
                expected_score=score,
                contract_probability=(score + 15) / 30,
                contract_expected_score=score,
                contract_samples=10,
                samples=10,
                effective_samples=10,
                confirmed=score > 0,
                initial_score=score,
            ),
        ]
        if action != "Pass":
            alternatives.reverse()
        return dict(
            game=number,
            shuffle_block=0,
            agent_by_seat=order,
            contract=action if action != "Pass" else "Redeal",
            score_changes=[-15, 5, 5, 5] if action != "Pass" else [0] * 4,
            trump="S",
            declarer=0,
            exchange=None,
            played_records=[],
            card_searches=[],
            bids=[
                dict(
                    seat=0,
                    action=action,
                    trump=alternatives[0].get("trump"),
                    analysis=dict(options=2),
                    alternatives=alternatives,
                )
            ],
        )

    a = game(1, [0, 1, 2, 3], "Abondance 9", 3)
    b = game(3, [2, 3, 0, 1], "Pass", -9)
    players = duplicate.lineup()
    text = "| A | Abondance 9 | 1/1 | 60.0% | 20.0% | 0.0% | +3.00 | -9.00 | -15.00 |"
    assert text in ratings.behavior.comparison_report([[a, b]], players)
    a["trump"] = "D"
    assert text not in ratings.behavior.comparison_report([[a, b]], players)
    a["trump"] = "S"
    b["bids"][0]["alternatives"][1]["contract_probability"] = None
    assert text not in ratings.behavior.comparison_report([[a, b]], players)
