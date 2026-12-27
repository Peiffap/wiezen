import random

import strategy


def test_python_rollout_fallback_conserves_thirteen_tricks(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
    rng = random.Random(812)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {seat: set(deck[seat * 13 : (seat + 1) * 13]) for seat in range(4)}
    won = strategy.rollout(
        hands, 0, "H", rng, declarer=0, partner=2, contract="Vraag + meegaan"
    )
    assert sum(won) == 13
    assert len(won) == 4


def test_rollout_dispatches_one_whole_deal_to_rust(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def rollout_fast(self, *args):
            self.args = args
            return [4, 3, 3, 3]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "_rust_core", fake)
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
    assert fake.args[1:] == (1, "S", 0, 2, "Vraag + meegaan")


def test_contract_utility_dispatches_to_typed_rust_contract_layer(monkeypatch):
    class FakeRust:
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
    monkeypatch.setattr(strategy, "_rust_core", fake)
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
        time_budget_seconds=0.1,
    )
    assert rows[0]["card"] == "HA"
    assert rows[0]["expected_value"] == 1.25
    assert fake.args is not None
    assert fake.args[15] == [(0, "Abondance 9", "H")]
    assert fake.args[18] == 100


def test_native_auction_search_is_one_complete_engine_call(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def auction_tree_advice_fast(self, *args):
            self.args = args
            return [("Vraag", "H", 1.5, 0.7, 5.2, 20)]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "_rust_core", fake)
    hand = {f"H{rank}" for rank in strategy.RANKS}
    rows = strategy.auction_tree_advice(
        hand, dealer=3, turned_card="D2", time_budget=0.1, seed=9
    )
    assert rows[0]["action"] == "Vraag"
    assert rows[0]["expected_score"] == 1.5
    assert fake.args is not None
    assert fake.args[6] == 100


def test_native_score_wrapper_preserves_zero_sum_contract():
    class FakeRust:
        def score_game_fast(self, *args):
            assert args == ("Vraag alleen", 5, [5, 3, 3, 2], 0, None)
            return 2, [6, -2, -2, -2]

    old = strategy._rust_core
    strategy._rust_core = FakeRust()
    try:
        result = strategy.score_game("Vraag alleen", 5, [5, 3, 3, 2], 0)
        assert result["score_changes"] == [6, -2, -2, -2]
        assert sum(result["score_changes"]) == 0
    finally:
        strategy._rust_core = old
