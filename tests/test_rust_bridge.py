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


def test_old_bid_payload_requires_a_rebuild(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", SimpleNamespace(API_VERSION=15))
    with pytest.raises(RuntimeError, match=r"API 15.*API 17.*uv sync"):
        strategy.require_native()


def test_contract_utility_dispatches_to_typed_rust_contract_layer(monkeypatch):
    class FakeRust:
        API_VERSION = strategy._NATIVE_API_VERSION

        def __init__(self):
            self.args = None

        def contract_utility_fast(self, *args):
            self.args = args
            return 123

    fake = FakeRust()
    monkeypatch.setattr(strategy, "require_native", lambda: fake)
    assert strategy.contract_utility("Abondance 10", 10, 10, 10) == 123
    assert fake.args == ("Abondance 10", 10, 10, 10)


def test_native_recommendation_is_one_complete_engine_call(monkeypatch):
    class FakeRust:
        def __init__(self):
            self.args = None

        def evaluate(self, *args):
            self.args = args
            return [
                dict(
                    card=12,
                    expected_score=3.75,
                    expected_value=1.25,
                    positive_probability=0.75,
                )
            ]

    fake = FakeRust()
    monkeypatch.setattr(strategy.require_native(), "evaluate", fake.evaluate)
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
    monkeypatch.setattr(strategy.require_native(), "evaluate", fake.evaluate)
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

    monkeypatch.setattr(strategy, "require_native", FakeRust)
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
        return [
            dict(
                card=12,
                expected_score=14.0,
                expected_value=14.0,
                positive_probability=0.75,
            )
        ]

    monkeypatch.setattr(strategy.require_native(), "evaluate", evaluate)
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
    assert observation.play.exchange == (26, 39, 2)
    assert observation.play.refused == [(13, 1)]
    assert not config.exhaust_candidates
    assert config.fixed_hands is None
    assert rows[0]["expected_score"] == 14
    assert rows[0]["positive_probability"] == 0.75


def test_deep_review_supplies_only_public_history_to_future_actors(
    monkeypatch, review_report
):
    seen = []
    fixed_view = strategy.fixed_view
    masks = []

    def track_masks(*args):
        hands = fixed_view(*args)
        masks.append(hands)
        return hands

    monkeypatch.setattr(strategy, "fixed_view", track_masks)

    def evaluate(observation, config, profile, *, focus):
        prefix = observation.play.played_records
        assert focus == numeric[len(prefix)][1]
        assert prefix == numeric[: len(prefix)]
        assert (
            observation.dealer,
            observation.turned_card,
            observation.declaration,
            observation.play.exchange,
            observation.play.refused,
        ) == (3, 39, None, None, [])
        assert config.seed == len(prefix) // 4
        assert 0 < config.time_budget_ms <= 1000 * strategy.REVIEW_CARD_SECONDS
        assert not config.exhaust_candidates
        if config.fixed_hands is not None:
            assert seen[-1] == (observation, False)
            assert config.fixed_hands is masks[-1]
            for p in range(4):
                assert set(strategy.codec.labels(config.fixed_hands[p])) == {
                    card for seat, card in plays[len(prefix) :] if seat == p
                }
        seen.append((observation, config.fixed_hands is not None))
        return [
            dict(
                card=card,
                expected_score=75.0,
                expected_value=25.0,
                positive_probability=1.0,
            )
            for card in range(52)
            if observation.hand & (1 << card)
        ]

    monkeypatch.setattr(strategy.require_native(), "evaluate", evaluate)
    plays = [(p, suit + r) for r in strategy.RANKS for p, suit in enumerate("HCDS")]
    numeric = [(p, strategy.DECK.index(c)) for p, c in plays]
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


def test_replaced_same_api_binary_requires_restart_for_play_and_scoring(
    tmp_path, monkeypatch
):
    import wiezen_core

    path = tmp_path / "engine.so"
    path.write_bytes(b"old")
    core = SimpleNamespace(
        API_VERSION=strategy._NATIVE_API_VERSION,
        cards=strategy.codec,
        __file__=str(path),
        AUCTION_POLICY="selective_vraag_v2_meegaan_v1",
        RANK_GROUPING="winning_signals_v2",
        PAIRED_REVIEW=1,
        _loaded_stamp=wiezen_core._stamp(path),
        evaluate=lambda: None,
        contract_info=lambda: None,
        legal_cards=lambda: None,
        trick_winner=lambda: None,
        replay_prefix=lambda: None,
        grade_review=lambda: None,
        PublicCursor=type("PublicCursor", (), {"coordinates": lambda: None}),
        payouts_fixed=lambda: None,
        auction_view=lambda: None,
        validate_auction=lambda: None,
        after_withdrawal=lambda: None,
        validate_position=lambda: None,
        possible_cards=lambda: None,
        turned_cards=lambda: None,
        declarations=lambda: None,
        manual_request=lambda: None,
        declaration=lambda: None,
        partner_lead=lambda: None,
        forced_opening=lambda: None,
        score_game_fast=lambda *args: pytest.fail("Used a stale binary"),
        contract_utility_fast=lambda *args: pytest.fail("Used a stale binary"),
    )
    monkeypatch.setattr(wiezen_core, "_wiezen_core", core)
    monkeypatch.setattr(strategy, "_rust_core", core)
    assert strategy.require_native() is core
    with monkeypatch.context() as missing:
        missing.delattr(core, "grade_review")
        with pytest.raises(RuntimeError, match="uv sync"):
            strategy.require_native()
    for policy in ("paired_screen_v2", "selective_vraag_v1", "selective_vraag_v2"):
        core.AUCTION_POLICY = policy
        with pytest.raises(RuntimeError, match="Rebuild.*uv sync"):
            strategy.require_native()
    core.AUCTION_POLICY = "selective_vraag_v2_meegaan_v1"
    replacement = tmp_path / "rebuilt"
    replacement.write_bytes(b"new")
    replacement.replace(path)
    with pytest.raises(RuntimeError, match="Restart the Streamlit server"):
        strategy.require_native()
    with pytest.raises(RuntimeError, match="Restart the Streamlit server"):
        strategy.score_game("Solo", 13, [13, 0, 0, 0], 0)
    path.unlink()
    assert wiezen_core.binary_changed()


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


def test_manual_rules_preserve_hand_order_and_partial_tricks():
    hand = ["H10", "SA", "H2", "D4"]
    lead = [(3, "H3")]
    assert strategy.legal_cards(hand, lead, "S") == ["H10", "H2"]
    assert strategy.legal_cards(hand, [(3, "CK")], "S") == hand
    assert strategy.legal_cards(hand, [], None) == hand
    partial = [*lead, (0, "HQ"), (1, "S2")]
    assert strategy.trick_winner(partial, "S") == 1
    assert strategy.trick_winner(partial, None) == 0
    with pytest.raises(ValueError, match="twice"):
        strategy.trick_winner([*partial, (1, "SA")], "S")
    with pytest.raises(ValueError, match="duplicate"):
        strategy.legal_cards(["SA", "SA"], [], None)


def test_native_prefix_counts_only_complete_tricks_and_checks_history():
    def replay(plays):
        return strategy.require_native().replay_prefix(
            strategy.codec.records(plays), 3, "S", "Vraag alleen", 5, 0, None
        )

    records = [(3, "H3"), (0, "HQ"), (1, "S2"), (2, "HA")]
    assert replay(records + [(1, "C5"), (2, "D4")]) == dict(
        won=[0, 1, 0, 0],
        lead=1,
        actor=3,
        voids=["", "H", "C", ""],
        trump="S",
        trick_start=4,
        settled=False,
    )
    with pytest.raises(ValueError, match="winner's lead"):
        replay([*records, (2, "D4")])
    with pytest.raises(ValueError, match="showing void"):
        replay([*records, (1, "H7")])
    with pytest.raises(ValueError, match="duplicate"):
        replay([*records, (1, "HQ")])


@pytest.mark.parametrize("operation", ["replay_prefix", "contract_info"])
def test_same_version_without_card_rules_requires_rebuild(monkeypatch, operation):
    core = strategy.require_native()
    monkeypatch.delattr(core, operation)
    with pytest.raises(RuntimeError, match="uv sync"):
        strategy.legal_cards(["H2"], [], None)


def test_replay_prefix_checks_python_seats_before_integer_conversion():
    def check(seat):
        trick = [(0, "H2"), (seat, "H3")]
        return strategy._check_position(
            trick, trick, [0] * 4, 2, 0, "S", "Vraag alleen", 5, 0, None
        )

    assert check(1) == ([(0, 0), (1, 1)], {p: set() for p in range(4)})
    for invalid in (True, -1, 257):
        with pytest.raises(ValueError, match="Invalid seat"):
            check(invalid)
        with pytest.raises(ValueError, match="Invalid seat"):
            strategy.trick_winner([(invalid, "H2")], None)


def test_ordered_evidence_requires_the_opt_in_binary(monkeypatch):
    core = strategy.require_native()
    assert core.ORDERED_AUCTION == "ordered_outer_v2"
    monkeypatch.setattr(core, "ORDERED_AUCTION", "ordered_outer_v1")
    with pytest.raises(RuntimeError, match="Rebuild for ordered"):
        strategy.auction_tree_advice(
            strategy.DECK[:13], dealer=3, turned_card="S2", ordered_auction=True
        )


@pytest.mark.parametrize("fixed", [False, True])
def test_ordered_advice_and_focused_review_keep_the_native_menu(fixed):
    hands = {p: strategy.DECK[13 * p : 13 * (p + 1)] for p in range(4)}
    passes = [dict(seat=p, action="Pass") for p in (1, 2, 3)]
    known = strategy._hands(hands) if fixed else None
    bids = strategy.auction_tree_advice(
        hands[0],
        dealer=0,
        turned_card="H2",
        bids=passes,
        seed=712,
        time_budget=0.25,
        ordered_auction=True,
        fixed_hands=known,
        focus="Pass",
    )
    assert any(r["action"] == "Pass" for r in bids)
    assert bids[0]["paired_gap"] == 0
    assert all(0 < r["effective_samples"] <= r["samples"] + 1e-8 for r in bids)
    if fixed:
        assert all(r["effective_samples"] == r["samples"] for r in bids)
    history = [
        dict(seat=0, action="Vraag"),
        dict(seat=1, action="Meegaan", joins=0),
        *passes[1:],
    ]
    cards = strategy.recommend(
        hands[0],
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        "S",
        {},
        contract="Vraag + meegaan",
        partner=1,
        bids=history,
        dealer=3,
        turned_card="S2",
        ordered_auction=True,
        fixed_hands=known,
        time_budget_seconds=0.1,
        seed=713,
        focus="HA",
    )
    assert {r["card"] for r in cards} == set(hands[0])
    assert {r["representative"] for r in cards} == {"H2"}
    assert all(r["paired_gap"] == 0 for r in cards)
    assert sum(r["evaluated_samples"] for r in cards) == cards[0]["samples"]


def test_display_target_and_ownership_agree_across_score_and_play():
    core = strategy.require_native()
    assert strategy.score_game("Vraag", 5, [5, 3, 3, 2], 0)["score_changes"] == [
        6,
        -2,
        -2,
        -2,
    ]
    assert core.replay_prefix([], 1, "H", "Vraag", 5, 0, None)["actor"] == 1
    for target in (9, True, -1, 257):
        with pytest.raises(ValueError):
            strategy.score_game("Abondance 10 (H)", target, [10, 1, 1, 1], 0)
        with pytest.raises(ValueError):
            strategy.contract_utility("Abondance 10 (H)", target, 10, 10)
    with pytest.raises(ValueError, match="target"):
        core.replay_prefix([], 0, "H", "Abondance 10 (H)", 9, 0, None)
    for seat in (True, -1, 257):
        with pytest.raises(ValueError):
            core.after_withdrawal("Miserie", [0, seat], 0)


def test_replay_settlement_respects_all_declarers_and_trick_boundaries():
    core = strategy.require_native()
    cards = strategy.codec.records(
        [
            (0, "HA"),
            (1, "H2"),
            (2, "H3"),
            (3, "H4"),
            (0, "C2"),
            (1, "CA"),
            (2, "C3"),
            (3, "C4"),
        ]
    )

    def replay(n, players):
        return core.replay_prefix(
            cards[:n], 0, None, "Miserie", 0, 0, None, miserie_players=players
        )

    assert replay(4, [0])["settled"]
    assert replay(5, [0])["settled"]
    assert not replay(4, [0, 1])["settled"]
    assert not replay(7, [0, 1])["settled"]
    assert replay(8, [0, 1])["settled"]
