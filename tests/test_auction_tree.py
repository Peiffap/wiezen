import random

import pytest

import rules
import strategy
from deal_sampling import deal_sampler
from wiezen_core import _wiezen_core


def _hand():
    return {f"H{rank}" for rank in strategy.RANKS}


def test_ordinary_deals_limit_aces_in_original_hands():
    sample = deal_sampler({}, ["HA"], [(1, "HA")], {}, declarations_complete=True)
    rng = random.Random(7)
    for _ in range(50):
        deal = sample(rng)
        deal[1].add("HA")
        assert all(len(hand & rules.ACES) <= 2 for hand in deal.values())


def test_ordinary_auction_rejects_three_aces(monkeypatch):
    hand = (_hand() - {"H2", "H3"}) | {"CA", "DA"}
    monkeypatch.setattr(strategy, "_rust_core", None)
    with pytest.raises(ValueError):
        strategy.auction_tree_advice(hand, dealer=3, turned_card="D2", time_budget=0.05)
    if _wiezen_core:
        with pytest.raises(ValueError):
            _wiezen_core.auction_tree_advice_fast(
                sorted(hand), 3, "D2", [], "auction", [0, 1, 2, 3], 50, 7, False
            )


@pytest.fixture(params=[False, True])
def engine(request, monkeypatch):
    if request.param and _wiezen_core is None:
        pytest.skip("Native extension not installed")
    monkeypatch.setattr(strategy, "_rust_core", _wiezen_core if request.param else None)


@pytest.mark.parametrize("name", ["Miserie", "Piccolo", "Miserie op tafel"])
def test_joint_bid_limits_and_matching(engine, name):
    bids = [dict(seat=p, action=name) for p in (1, 2, 3)]

    def actions():
        return {
            r["action"]
            for r in strategy.auction_tree_advice(
                _hand(), dealer=0, turned_card="H2", bids=bids, time_budget=0.05
            )
        }

    assert actions() == set(rules.legal_actions(bids, "H2"))
    assert name not in actions()
    bids[0]["action"] = "Pass"
    assert name in actions()
    assert {"Vraag", "Meegaan", "Abondance 9"}.isdisjoint(actions())


def test_auction_tree_returns_ranked_initial_actions_with_shared_samples():
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", time_budget=0.08, seed=7
    )
    assert rows
    assert rows[0]["expected_score"] >= rows[-1]["expected_score"]
    assert {row["action"] for row in rows} >= {"Pass", "Vraag", "Solo"}
    # Pruned actions keep their measured sample counts.
    assert all(row["samples"] > 0 for row in rows)
    assert len({(row["action"], row["trump"]) for row in rows}) == len(rows)


def test_asker_can_counter_after_one_circuit(engine):
    bids = [
        dict(seat=0, action="Vraag"),
        dict(seat=1, action="Pass"),
        dict(seat=2, action="Abondance 9", trump="S"),
        dict(seat=3, action="Pass"),
    ]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", bids=bids, time_budget=0.05
    )
    assert {(r["action"], r["trump"]) for r in rows} == {
        (action, suit)
        for action in rules.legal_actions(bids, "D2")
        for suit in rules.bid_suits(action, bids, "D2")
    }
    assert {r["trump"] for r in rows if r["action"] == "Abondance 9"} == {"D"}
    assert {r["trump"] for r in rows if r["action"] == "Solo"} == {None, *rules.SUITS}


@pytest.mark.parametrize("native", [False, True])
def test_passing_respects_overcall(monkeypatch, native):
    if native and _wiezen_core is None:
        pytest.skip("Native extension not installed")
    monkeypatch.setattr(strategy, "_rust_core", _wiezen_core if native else None)
    bids = [
        dict(seat=1, action="Pass"),
        dict(seat=2, action="Solo", trump="H"),
        dict(seat=3, action="Pass"),
    ]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=0, turned_card="H2", bids=bids, time_budget=0.05
    )
    assert {row["action"] for row in rows} == {"Pass", "Solo slim"}
    # Seat zero has every trump. Seat two's Solo must fail.
    assert next(r for r in rows if r["action"] == "Pass")[
        "expected_score"
    ] == pytest.approx(25)


@pytest.mark.parametrize(
    "actions",
    [
        [(1, "Pass", None, None)],
        [(2, "Piccolo", None, None), (3, "Abondance 9", None, "D")],
        [(2, "Abondance 9", None, "S"), (3, "Abondance 9", None, "C")],
        [(2, "Abondance 9", None, "D"), (3, "Abondance 9", None, "D")],
        [
            (2, "Pass", None, None),
            (3, "Miserie", None, None),
            (0, "Pass", None, None),
            (1, "Solo", None, "S"),
            (2, "Solo slim", None, "D"),
        ],
        [(2, "Vraag", None, None), (3, "Vraag", None, None)],
        [(2, "Vraag", None, None), (3, "Meegaan", 1, None)],
        [(2, "Solo", None, "H"), (3, "Piccolo", None, None)],
        [(2, "Abondance 9", None, None), (3, "Pass", None, None)],
        [(2, "Vraag", None, None), (3, "Pass", None, "H")],
    ],
)
def test_reject_invalid_auction_history(actions):
    bids = [dict(seat=s, action=a, joins=j, trump=t) for s, a, j, t in actions]
    with pytest.raises(ValueError):
        rules.validate_auction(1, "D2", bids, "auction", [2, 3, 0, 1])
    if _wiezen_core is not None:
        with pytest.raises(ValueError):
            _wiezen_core.auction_tree_advice_fast(
                sorted(_hand()), 1, "D2", actions, "auction", [2, 3, 0, 1], 50, 8, False
            )


@pytest.mark.parametrize("contract", ["Troel", "Troela"])
def test_auction_declaration_constrains_deals(engine, contract):
    hand = {
        "HA",
        "CA",
        "DA",
        *["D" + r for r in rules.RANKS[:9]],
        "SA" if contract == "Troela" else "S2",
    }
    kwargs = dict(
        dealer=3,
        turned_card="C2",
        time_budget=0.05,
        troel_overcall=True,
        base_contract=contract,
        base_declarer=0,
    )
    rows = strategy.auction_tree_advice(hand, **kwargs)
    assert {r["action"] for r in rows} == {
        "Pass",
        "Miserie op tafel",
        "Solo",
        "Solo slim",
    }
    assert all(r["samples"] > 0 for r in rows)
    with pytest.raises(ValueError):
        strategy.auction_tree_advice(hand, base_partner=2, **kwargs)
    if _wiezen_core is not None:
        with pytest.raises(ValueError):
            _wiezen_core.auction_tree_advice_fast(
                sorted(hand),
                3,
                "C2",
                [],
                "auction",
                [0, 1, 2, 3],
                50,
                8,
                True,
                contract,
                0,
                2,
            )


def test_anonymous_declaration_samples_more_than_one_possible_partner():
    hand = (_hand() - {"H2", "H3"}) | {"CA", "DA"}
    draw = deal_sampler({0: hand, 3: {"C2"}}, [], [], {}, "Troel", 0, None)
    rng = random.Random(12)
    assert {rules.forced_partner(draw(rng), "Troel", 0) for _ in range(50)} == {1, 2, 3}


def test_pre_exchange_ace_counts_apply_to_sampling():
    rng = random.Random(7)
    ex = ("HA", "C2", 1)
    draw = deal_sampler({1: {"CA", "DA"}}, [], [], {}, dealer=0, exchange=ex)
    for _ in range(10):
        deal = draw(rng)
        assert deal[1] & rules.ACES == {"HA", "CA", "DA"} and "C2" in deal[0]
    # The dealer would originally have held three aces before giving HA away.
    assert (
        deal_sampler({0: {"CA", "DA"}}, [], [], {}, dealer=0, exchange=ex)(rng) is None
    )


def test_native_play_respects_turned_card_and_forced_opening():
    if _wiezen_core is None:
        pytest.skip("Native extension not installed")
    rows = _wiezen_core.recommend_fast(
        sorted(_hand()),
        [],
        [],
        [],
        [0] * 4,
        0,
        3,
        "C2",
        0,
        "H",
        {},
        "Troel",
        8,
        1,
        0,
        [],
        1,
        7,
        5,
    )
    assert [row[0] for row in rows] == ["HA"]


def test_bid_outcomes_distinguish_contract_success_from_passing(engine):
    # Three passes leave the last bidder with all the trumps.
    bids = [{"seat": seat, "action": "Pass"} for seat in (1, 2, 3)]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=0, turned_card="H2", bids=bids, time_budget=0.05
    )
    top = rows[0]
    assert top["action"] == "Solo slim"
    assert top["contract_samples"] == top["samples"]
    assert top["stands_probability"] == pytest.approx(1)
    assert top["contract_probability"] == pytest.approx(1)
    assert top["contract_expected_score"] == pytest.approx(90)
    assert top["expected_score"] == pytest.approx(90)
    passed = next(r for r in rows if r["action"] == "Pass")
    assert passed["expected_score"] == 0
    assert passed["contract_probability"] is None
    assert passed["stands_probability"] is None
    assert passed["contract_expected_score"] is None
    piccolo = next(r for r in rows if r["action"] == "Piccolo")
    assert piccolo["contract_probability"] == 0
    assert piccolo["contract_expected_score"] == pytest.approx(-15)


def test_unjoined_asker_can_compare_playing_to_redeal(engine):
    bids = [{"seat": seat, "action": "Pass"} for seat in (1, 2, 3)]
    args = dict(dealer=0, turned_card="H2", phase="ask_alone", time_budget=0.05)
    with pytest.raises(ValueError, match="unjoined"):
        strategy.auction_tree_advice(_hand(), bids=bids, **args)
    play, decline = strategy.auction_tree_advice(
        _hand(), bids=[*bids, {"seat": 0, "action": "Vraag"}], **args
    )
    assert play["action"] == "Vraag alleen"
    assert play["contract_probability"] == pytest.approx(1)
    assert play["expected_score"] == pytest.approx(60)
    assert decline["action"] == "Redeal"
    assert decline["expected_score"] == 0
    assert decline["contract_probability"] is None
