from types import SimpleNamespace

import pytest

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
        strategy.analyse_recorded_game({})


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


def test_native_score_wrapper_preserves_zero_sum_contract():
    class FakeRust:
        API_VERSION = strategy._NATIVE_API_VERSION

        def score_game_fast(self, *args):
            assert args == ("Vraag alleen", 5, [5, 3, 3, 2], 0, None, None)
            return 2, [6, -2, -2, -2]

    old = strategy._rust_core
    strategy._rust_core = FakeRust()
    try:
        result = strategy.score_game("Vraag alleen", 5, [5, 3, 3, 2], 0)
        assert result["score_changes"] == [6, -2, -2, -2]
        assert sum(result["score_changes"]) == 0
    finally:
        strategy._rust_core = old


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


def test_deep_review_supplies_only_public_history_to_future_actors(monkeypatch):
    seen = []

    def evaluate(observation, config, profile):
        prefix = observation.play.played_records
        assert prefix == plays[: len(prefix)]
        assert (
            observation.dealer,
            observation.turned_card,
            observation.declaration,
            observation.play.exchange,
            observation.play.refused,
        ) == (3, "S2", None, None, [])
        assert config.seed == 100 + len(prefix)
        assert 0 < config.time_budget_ms <= 1000 * strategy.REVIEW_CARD_SECONDS
        assert config.exhaust_candidates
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
        strategy, "require_native", lambda: SimpleNamespace(evaluate=evaluate)
    )
    plays = [(p, suit + r) for r in strategy.RANKS for p, suit in enumerate("HCDS")]
    rows = strategy.analyse_recorded_game(
        dict(
            hand=strategy.DECK[:13],
            dealer=3,
            turned_card="S2",
            contract="Solo",
            declarer=0,
            played_records=plays,
        ),
        seed=100,
    )
    assert [len(obs.play.played_records) for obs, fixed in seen if fixed] == list(
        range(0, 52, 4)
    )
    assert all(row["chosen_hindsight_score"] == 75 for row in rows)


def test_validation_consumes_decision_time(monkeypatch):
    monkeypatch.setattr(strategy.time, "perf_counter", lambda: 10.125)
    assert strategy._remaining_ms(10, 0.25) == 125
