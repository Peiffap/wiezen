import random

import strategy


def test_python_rollout_fallback_conserves_thirteen_tricks(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
    rng = random.Random(812)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {seat: set(deck[seat * 13:(seat + 1) * 13]) for seat in range(4)}
    won = strategy.rollout(hands, 0, "H", rng, declarer=0, partner=2,
                           contract="Vraag + meegaan")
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
    hands = {seat: {f"{suit}{rank}" for suit, rank in zip("HCDS", ("A", "K", "Q", "J"))}
             for seat in range(4)}
    result = strategy.rollout(hands, 1, "S", random.Random(1), declarer=0,
                              partner=2, contract="Vraag + meegaan")
    assert result == [4, 3, 3, 3]
    assert fake.args is not None
    assert fake.args[0].keys() == {0, 1, 2, 3}
    assert fake.args[1:] == (1, "S", 0, 2, "Vraag + meegaan")


def test_recommend_uses_batched_rust_sampler_and_evaluator(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.sample_calls = 0
            self.eval_calls = 0
            self.first_candidate = None

        def sample_deals_fast(self, known, played, records, voids, count, seed):
            self.sample_calls += 1
            return [{0: sorted(known[0]), 1: [], 2: [], 3: []} for _ in range(count)]

        def evaluate_candidates_fast(self, deals, candidates, seat, trick, tricks_won,
                                     leader, trump, declarer, partner, contract, target):
            self.eval_calls += 1
            self.first_candidate = self.first_candidate or candidates[0]
            # Every candidate gets a valid 13-trick outcome. The first card is
            # deliberately best so ordering and the coarse-grained bridge are tested.
            return [[([13, 0, 0, 0] if i == 0 else [0, 13, 0, 0])
                     for i, _ in enumerate(candidates)] for _ in deals]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "_rust_core", fake)
    hand = {f"H{rank}" for rank in strategy.RANKS}
    rows = strategy.recommend(
        hand, set(), [], [], [0, 0, 0, 0], 0, 0, "H", {p: set() for p in range(4)},
        contract="Vraag + meegaan", target=8, declarer=0, partner=2,
        samples=1, seed=3, time_budget_seconds=0.001,
    )
    assert rows
    assert fake.sample_calls >= 1
    assert fake.eval_calls == fake.sample_calls
    assert rows[0]["card"] == fake.first_candidate


def test_contract_utility_dispatches_to_typed_rust_contract_layer(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def contract_utility_fast(self, *args):
            self.args = args
            return 123

    fake = FakeRust()
    monkeypatch.setattr(strategy, "_rust_core", fake)
    assert strategy.contract_utility("Abondance 10", 8, 10, 0) == 123
    assert fake.args == ("Abondance", 10, 10, 0)


def test_auction_tree_batches_terminal_rollouts_through_rust(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.batch_calls = 0

        def sample_deals_fast(self, known, played, records, voids, count, seed):
            hand = set(known[0])
            rest = [c for c in strategy.DECK if c not in hand]
            return [{0: sorted(hand), 1: rest[:13], 2: rest[13:26], 3: rest[26:39]}]

        def rollouts_for_deal_fast(self, deal, leaders, trumps, declarers, partners, contracts):
            self.batch_calls += 1
            assert len(leaders) == len(trumps) == len(declarers) == len(partners) == len(contracts)
            assert set(deal) == {0, 1, 2, 3}
            return [[13, 0, 0, 0] for _ in leaders]

    fake = FakeRust()
    monkeypatch.setattr(strategy, "_rust_core", fake)
    rows = strategy.auction_tree_advice(
        {f"H{rank}" for rank in strategy.RANKS}, dealer=3,
        turned_card="D2", time_budget=0.1, batch_size=1, seed=13,
    )
    assert rows
    assert fake.batch_calls > 0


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
        hand, set(), [], [], [0, 0, 0, 0], 0, 0, "H", {p: set() for p in range(4)},
        contract="Vraag alleen", target=5, declarer=0, samples=1,
        seed=7, time_budget_seconds=0.1,
    )
    assert rows[0]["card"] == "HA"
    assert rows[0]["expected_value"] == 1.25
    assert fake.args is not None
    assert fake.args[-1] == 100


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
    rows = strategy.auction_tree_advice(hand, dealer=3, turned_card="D2",
                                        time_budget=0.1, seed=9)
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
