import random
from types import SimpleNamespace

import pytest

import strategy


@pytest.mark.parametrize("core", [None, SimpleNamespace(API_VERSION=6)])
def test_simulation_never_falls_back_to_python(monkeypatch, core):
    monkeypatch.setattr(strategy, "_rust_core", core)
    hands = {p: strategy.DECK[13 * p : 13 * (p + 1)] for p in range(4)}
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.rollout(hands, 0, "H", declarer=0, partner=2)
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.auction_tree_advice(hands[0], dealer=3, turned_card="S2")
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.recommend(hands[0], [], [], [], [0] * 4, 0, 0, "H", {})
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.analyse_recorded_game({})


def test_rollout_dispatches_one_whole_deal_to_rust(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def rollout_fast(self, *args):
            self.args = args
            return [4, 3, 3, 3]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "require_native", lambda: fake)
    hands = {p: strategy.DECK[13 * p : 13 * (p + 1)] for p in range(4)}
    result = strategy.rollout(
        hands,
        1,
        "S",
        random.Random(1),
        declarer=0,
        partner=2,
        contract="Vraag + meegaan",
    )
    assert result == [4, 3, 3, 3]
    assert fake.args is not None
    assert fake.args[0].keys() == {0, 1, 2, 3}
    assert fake.args[1:] == (1, "S", 0, 2, "Vraag + meegaan", None)


def test_contract_utility_dispatches_to_typed_rust_contract_layer(monkeypatch):
    class FakeRust:
        API_VERSION = 10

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

        def recommend_fast(self, *args):
            self.args = args
            return [("HA", 1.25, 0.75, 12, 10.5, 0.1, 14, False)]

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
        settlement_tiebreak=True,
        time_budget_seconds=0.1,
    )
    assert rows[0]["card"] == "HA"
    assert rows[0]["expected_value"] == 1.25
    assert rows[0]["expected_score"] == 3.75
    assert rows[0]["positive_probability"] == 0.75
    assert fake.args is not None
    assert fake.args[15] == [(0, "Abondance 9", "H")]
    assert 0 < fake.args[18] <= 100
    assert fake.args[-3:] == (False, True, True)


def test_native_auction_search_is_one_complete_engine_call(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def auction_outcomes_fast(self, *args):
            self.args = args
            return [
                (
                    ("Vraag", "H", 1.5, 0.7, 5.2, 20),
                    0.8,
                    0.75,
                    2.0,
                    16,
                    (None, 20, None, 20.0),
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
        settlement_tiebreak=True,
    )
    assert rows[0]["action"] == "Vraag"
    assert rows[0]["expected_score"] == 1.5
    assert rows[0]["stands_probability"] == 0.8
    assert rows[0]["contract_probability"] == 0.75
    assert rows[0]["contract_expected_score"] == 2.0
    assert rows[0]["contract_samples"] == 16
    assert fake.args is not None
    assert 0 < fake.args[6] <= 100
    assert fake.args[-3:] == (False, True, True)


def test_native_score_wrapper_preserves_zero_sum_contract():
    class FakeRust:
        API_VERSION = 10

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

    def recommend_fast(*args):
        calls.append(args)
        return [("HA", 14.0, 0.75, 12, 10.5, 0.1, 14, False)]

    monkeypatch.setattr(
        strategy,
        "require_native",
        lambda: SimpleNamespace(recommend_fast=recommend_fast),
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
    assert calls[0][19:] == (
        None,
        None,
        [3, 1],
        None,
        ("D2", "S2", 2),
        [("C2", 1)],
        False,
        False,
        True,
        False,
    )
    assert rows[0]["expected_score"] == 14
    assert rows[0]["positive_probability"] == 0.75


def test_native_hindsight_batches_all_candidates_in_one_deal(monkeypatch):
    calls = []

    def evaluate_candidates_fast(*args):
        calls.append(args)
        return [[[5, 2, 4, 2], [4, 3, 4, 2]]]

    monkeypatch.setattr(
        strategy,
        "require_native",
        lambda: SimpleNamespace(
            evaluate_candidates_fast=evaluate_candidates_fast,
        ),
    )
    hands = {p: strategy.DECK[p * 13 : p * 13 + 2] for p in range(4)}
    rows = strategy._hindsight_ranking(
        hands, ["H2", "H3"], [], [4, 2, 3, 2], 0, "D", 0, None, "Vraag alleen", 5, ()
    )
    assert len(calls) == 1
    assert calls[0][:3] == ([hands], ["H2", "H3"], 0)
    assert [(r["utility"], r["score"]) for r in rows] == [(2, 6), (-4, -12)]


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
    with pytest.raises(RuntimeError):
        strategy.require_native()


def test_deep_review_supplies_only_public_history_to_future_actors(monkeypatch):
    core = strategy._rust_core
    if core is None:
        pytest.skip("Needs native review")
    seen = []

    def observe(*args):
        prefix, dealer, turned, declaration, exchange, refused, seed = args[-1]
        assert prefix == plays[: len(prefix)]
        assert (dealer, turned, declaration, exchange, refused) == (
            3,
            "S2",
            None,
            None,
            [],
        )
        assert seed == 100 + len(prefix)
        seen.append(len(prefix))
        return core.evaluate_candidates_fast(*args)

    monkeypatch.setattr(strategy, "recommend", lambda *a, **k: [])
    monkeypatch.setattr(
        strategy,
        "require_native",
        lambda: SimpleNamespace(
            evaluate_candidates_fast=observe,
        ),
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
    assert seen == list(range(0, 52, 4))
    assert all(row["chosen_hindsight_score"] == 75 for row in rows)


def test_private_dealer_exchange_uses_only_dealer_hand():
    core = strategy._rust_core
    if core is None:
        pytest.skip("Needs native dealer simulation")
    hand = list(strategy.DECK[:13])
    for seed in range(10):
        request = core.exchange_request_fast(hand, 0, "HQ", [0, 2], seed)
        assert request is None or request in set(strategy.DECK) - set(hand)
        assert request == core.exchange_request_fast(hand[::-1], 0, "HQ", [0, 2], seed)
    with pytest.raises(ValueError):
        core.exchange_request_fast(hand, 0, "HQ", [1], 1)
    with pytest.raises(ValueError):
        core.exchange_request_fast(hand, 0, "S2", [0], 1)


def test_validation_consumes_decision_time(monkeypatch):
    monkeypatch.setattr(strategy.time, "perf_counter", lambda: 10.125)
    assert strategy._remaining_ms(10, 0.25) == 125
