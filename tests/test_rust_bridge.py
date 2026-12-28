from types import SimpleNamespace

import pytest

import practice_review
import strategy


@pytest.mark.parametrize("core", [None, SimpleNamespace(API_VERSION=11)])
def test_simulation_never_falls_back_to_python(monkeypatch, core):
    monkeypatch.setattr(strategy, "_rust_core", core)
    hands = {p: strategy.DECK[13 * p : 13 * (p + 1)] for p in range(4)}
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.auction_tree_advice(hands[0], dealer=3, turned_card="S2")
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.recommend(hands[0], [], [], [], [0] * 4, 0, 0, "H", {})
    with pytest.raises(RuntimeError, match="uv sync"):
        practice_review.request_review(practice_review.HISTORY, "deal", 1, 1)


def test_contract_utility_dispatches_to_typed_rust_contract_layer(monkeypatch):
    class FakeRust:
        API_VERSION = strategy._NATIVE_API_VERSION

        def __init__(self):
            self.args = None

        def contract_utility_fast(self, *args):
            self.args = args
            return 123

    fake = FakeRust()
    monkeypatch.setattr(strategy, "_rust_core", fake)
    assert strategy.contract_utility("Abondance 10", 10, 10, 10) == 123
    assert fake.args == ("Abondance", 10, 10, 10)


def test_native_recommendation_is_one_complete_engine_call(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def evaluate(self, *args):
            self.args = args
            return [dict(card="HA", expected_score=3.75, positive_probability=0.75)]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "require_native", lambda: fake)
    hand = {f"H{rank}" for rank in strategy.RANKS}
    rows = strategy.recommend(
        hand,
        set(),
        [],
        [],
        [0, 0, 0, 0],
        0,
        0,
        "H",
        {p: set() for p in range(4)},
        contract="Abondance 9",
        target=9,
        declarer=0,
        bids=[{"seat": 0, "action": "Abondance 9", "trump": "H"}],
        samples=1,
        seed=7,
        contract_ranks=True,
        time_budget_seconds=0.1,
    )
    assert rows[0]["card"] == "HA"
    assert rows[0]["expected_value"] == 1.25
    assert rows[0]["expected_score"] == 3.75
    assert rows[0]["positive_probability"] == 0.75
    assert fake.args is not None
    observation, config, profile = fake.args
    assert observation.bids == [(0, "Abondance 9", None, "H")]
    assert observation.play.played_records == []
    assert 0 < config.time_budget_ms <= 100
    assert config.contract_ranks and config.fixed_hands is None
    assert profile is None


def test_native_auction_search_is_one_complete_engine_call(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def evaluate(self, *args):
            self.args = args
            return [
                dict(
                    action="Vraag",
                    trump="H",
                    expected_score=1.5,
                    positive_probability=0.7,
                    samples=20,
                    stands_probability=0.8,
                    contract_probability=0.75,
                    contract_expected_score=2.0,
                    contract_samples=16,
                    confirmed=None,
                )
            ]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "require_native", lambda: fake)
    hand = {f"H{rank}" for rank in strategy.RANKS}
    rows = strategy.auction_tree_advice(
        hand,
        dealer=3,
        turned_card="D2",
        time_budget=0.1,
        seed=9,
        contract_ranks=True,
    )
    assert rows[0]["action"] == "Vraag"
    assert rows[0]["expected_score"] == 1.5
    assert rows[0]["stands_probability"] == 0.8
    assert rows[0]["contract_probability"] == 0.75
    assert rows[0]["contract_expected_score"] == 2.0
    assert rows[0]["contract_samples"] == 16
    assert fake.args is not None
    observation, config, _ = fake.args
    assert observation.play is None
    assert observation.dealer == 3
    assert 0 < config.time_budget_ms <= 100
    assert config.contract_ranks and config.fixed_hands is None


def test_native_score_wrapper_preserves_zero_sum_contract(monkeypatch):
    class FakeRust:
        API_VERSION = strategy._NATIVE_API_VERSION

        def score_game_fast(self, *args):
            assert args == ("Vraag alleen", 5, [5, 3, 3, 2], 0, None, None)
            return 2, [6, -2, -2, -2]

    monkeypatch.setattr(strategy, "_rust_core", FakeRust())
    monkeypatch.setattr(
        strategy,
        "payouts_fixed",
        lambda *_: pytest.fail("Repeated Rust settlement check"),
    )
    result = strategy.score_game("Vraag alleen", 5, [5, 3, 3, 2], 0)
    assert result["score_changes"] == [6, -2, -2, -2]
    assert sum(result["score_changes"]) == 0


@pytest.mark.parametrize(
    "core", [None, SimpleNamespace(API_VERSION=4), SimpleNamespace(API_VERSION=5)]
)
def test_production_simulation_requires_the_current_engine(monkeypatch, core):
    monkeypatch.setattr(strategy, "_rust_core", core)
    with pytest.raises(
        RuntimeError, match="uv sync --locked --reinstall-package wiezen-assistant"
    ):
        strategy.require_native()


def test_multi_declarer_exchange_crosses_the_native_boundary(monkeypatch):
    calls = []

    def evaluate(*args):
        calls.append(args)
        return [dict(card="HA", expected_score=14.0, positive_probability=0.75)]

    monkeypatch.setattr(
        strategy,
        "require_native",
        lambda: SimpleNamespace(evaluate=evaluate),
    )
    rows = strategy.recommend(
        strategy.DECK[:13],
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        None,
        {},
        contract="Miserie",
        declarer=3,
        miserie_players=[3, 1],
        dealer=3,
        turned_card="D2",
        exchange=["D2", "S2", 2],
        refused=[["C2", 1]],
    )
    assert len(calls) == 1
    observation, config, _ = calls[0]
    assert observation.play.miserie_players == [3, 1]
    assert observation.play.exchange == ("D2", "S2", 2)
    assert observation.play.refused == [("C2", 1)]
    assert not config.exhaust_candidates
    assert config.fixed_hands is None
    assert rows[0]["expected_score"] == 14
    assert rows[0]["positive_probability"] == 0.75


def test_stale_extension_preserves_manual_scoring_but_blocks_simulation(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", SimpleNamespace(API_VERSION=4))
    assert strategy.score_game("Vraag alleen", 5, [5, 3, 3, 2], 0)["score_changes"] == [
        6,
        -2,
        -2,
        -2,
    ]
    assert strategy.score_game("Piccolo", 1, [1, 0, 6, 6], 0, miserie_players=[0, 1])[
        "score_changes"
    ] == [20, -20, 0, 0]
    with pytest.raises(
        RuntimeError, match="loaded Rust API 4.*restart the Streamlit server"
    ):
        strategy.require_native()


def test_deep_review_supplies_only_public_history_to_future_actors(
    monkeypatch, review_report
):
    seen = []

    def evaluate(observation, config, profile, *, focus):
        prefix = observation.play.played_records
        assert focus == plays[len(prefix)][1]
        assert prefix == plays[: len(prefix)]
        assert (
            observation.dealer,
            observation.turned_card,
            observation.declaration,
            observation.play.exchange,
            observation.play.refused,
        ) == (3, "S2", None, None, [])
        assert config.seed == len(prefix) // 4
        assert 0 < config.time_budget_ms <= 1000 * strategy.REVIEW_CARD_SECONDS
        assert not config.exhaust_candidates
        if config.fixed_hands is not None:
            assert seen[-1] == (observation, False)
            for p in range(4):
                assert set(config.fixed_hands[p]) == {
                    card for seat, card in plays[len(prefix) :] if seat == p
                }
        seen.append((observation, config.fixed_hands is not None))
        return [
            dict(card=card, expected_score=75.0, positive_probability=1.0)
            for card in observation.hand
        ]

    monkeypatch.setattr(
        strategy,
        "require_native",
        lambda: SimpleNamespace(evaluate=evaluate, PAIRED_REVIEW=1),
    )
    plays = [(p, suit + r) for r in strategy.RANKS for p, suit in enumerate("HCDS")]
    rows = review_report(
        dict(
            hand=strategy.DECK[:13],
            dealer=3,
            turned_card="S2",
            contract="Solo",
            declarer=0,
            played_records=plays,
            trump=None,
            score_changes=[75, -25, -25, -25],
        ),
        seconds=strategy.REVIEW_CARD_SECONDS,
    )["posthoc_analysis"]
    assert [len(obs.play.played_records) for obs, fixed in seen if fixed] == list(
        range(0, 52, 4)
    )
    assert all(row["chosen_hindsight_score"] == 75 for row in rows)


def test_validation_consumes_decision_time(monkeypatch):
    monkeypatch.setattr(strategy.time, "perf_counter", lambda: 10.125)
    assert strategy._remaining_ms(10, 0.25) == 125


def test_replaced_same_api_binary_requires_restart_and_keeps_standings(
    tmp_path, monkeypatch
):
    import wiezen_core

    path = tmp_path / "engine.so"
    path.write_bytes(b"old")
    core = SimpleNamespace(
        API_VERSION=strategy._NATIVE_API_VERSION,
        __file__=str(path),
        AUCTION_POLICY="paired_screen_v2",
        PAIRED_REVIEW=1,
        _loaded_stamp=wiezen_core._stamp(path),
        evaluate=lambda: None,
        score_game_fast=lambda *args: pytest.fail("Used a stale binary"),
        contract_utility_fast=lambda *args: pytest.fail("Used a stale binary"),
    )
    monkeypatch.setattr(wiezen_core, "_wiezen_core", core)
    monkeypatch.setattr(strategy, "_rust_core", core)
    assert strategy.require_native() is core
    core.AUCTION_POLICY = "paired_screen_v1"
    with pytest.raises(RuntimeError, match="Rebuild.*uv sync"):
        strategy.require_native()
    core.AUCTION_POLICY = "paired_screen_v2"
    replacement = tmp_path / "rebuilt"
    replacement.write_bytes(b"new")
    replacement.replace(path)
    with pytest.raises(RuntimeError, match="Restart the Streamlit server"):
        strategy.require_native()
    assert strategy.score_game("Solo", 13, [13, 0, 0, 0], 0)["score_changes"] == [
        75,
        -25,
        -25,
        -25,
    ]
    path.unlink()
    assert wiezen_core.binary_changed()


def test_broken_binary_preserves_manual_scoring_and_surfaces_loader_error(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    # Exercise a fresh import without touching the actual extension or module cache.
    (tmp_path / "wiezen_core.py").write_text('raise ImportError("bad local ABI")')
    root = Path(strategy.__file__).parent
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"""
import sys
sys.path.insert(1, {str(root)!r})
import strategy
assert strategy.contract_utility("Piccolo", 1, 1, 1) == 5
try:
    strategy.require_native()
except RuntimeError as error:
    assert "bad local ABI" in str(error) and isinstance(error.__cause__, ImportError)
else:
    raise AssertionError("Simulation allowed with a broken extension")
""",
        ],
        cwd=tmp_path,
        check=True,
    )


def test_partial_api_cannot_disable_manual_scoring(monkeypatch):
    monkeypatch.setattr(
        strategy,
        "_rust_core",
        SimpleNamespace(API_VERSION=strategy._NATIVE_API_VERSION),
    )
    assert strategy.score_game("Solo", 13, [0, 1, 0, 0], 0)["score_changes"] == [
        -75,
        25,
        25,
        25,
    ]
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.require_native()


def test_review_differences_require_support_and_keep_hindsight_separate():
    best = dict(card="H3", representative="H3", expected_score=10)
    other = dict(card="H5", expected_score=1, contender=False)
    for extra in ({}, {"paired_gap": None}, {"paired_gap": 4, "paired_samples": 0}):
        row = strategy._review_decision(1, "H5", [best, {**other, **extra}], [])
        assert row["score_gap"] == 9 and not row["paired"] and row["unresolved"]
    chosen = dict(other, paired_gap=4, paired_samples=12)
    row = strategy._review_decision(1, "H5", [best, chosen], [best, other])
    assert row["score_gap"] == 4 and row["paired"] and row["unresolved"]
    assert row["hindsight_gap"] == 9 and not row["hindsight_paired"]
    exact = dict(other, paired_gap=9, exact=True, paired_se=0)
    assert not strategy.review_comparison(exact, best)["unresolved"]
    alias = dict(other, representative="H3")
    result = strategy._review_decision(1, "H5", [best, alias], [])
    assert result["best_card"] == "H5" and result["score_gap"] == 0
    assert result["paired"] and not result["unresolved"]
