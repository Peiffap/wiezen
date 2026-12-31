import pytest

import rules
import strategy
from wiezen_core import _wiezen_core

native = pytest.mark.skipif(
    _wiezen_core is None, reason="Native extension not installed"
)


def _hand():
    return {f"H{rank}" for rank in strategy.RANKS}


def test_ordinary_deals_limit_aces_in_original_hands():
    from itertools import product

    # Seat one is known to hold HA. Check all possible locations of the
    # other aces without asking the engine for the expected locations.
    for holders in product(range(4), repeat=3):
        owners = (1, *holders)
        shown = {p: [] for p in range(4)}
        for p, ace in zip(owners, ("HA", "CA", "DA", "SA"), strict=True):
            shown[p].append(ace)
        if max(owners.count(p) for p in shown) > 2:
            with pytest.raises(ValueError):
                rules.validate_open_hands({"H2"}, 0, "H2", shown, partial=True)
        else:
            rules.validate_open_hands({"H2"}, 0, "H2", shown, partial=True)


@native
def test_ordinary_auction_rejects_three_aces():
    hand = (_hand() - {"H2", "H3"}) | {"CA", "DA"}
    with pytest.raises(ValueError):
        strategy.auction_tree_advice(hand, dealer=3, turned_card="D2", time_budget=0.15)
    with pytest.raises(ValueError):
        _wiezen_core.evaluate(
            strategy.Observation(
                hand=_wiezen_core.cards.mask(list(hand)),
                dealer=3,
                turned_card=26,
                bids=[],
            ),
            strategy.SearchConfig(time_budget_ms=50, seed=7),
        )


@pytest.mark.parametrize("name", ["Miserie", "Piccolo", "Miserie op tafel"])
@native
def test_joint_bid_limits_and_matching(name):
    bids = [dict(seat=p, action=name) for p in (1, 2, 3)]

    def actions():
        return {
            r["action"]
            for r in strategy.auction_tree_advice(
                _hand(), dealer=0, turned_card="H2", bids=bids, time_budget=0.15
            )
        }

    assert actions() == set(rules.legal_actions(bids, "H2"))
    assert name not in actions()
    bids[0]["action"] = "Pass"
    assert name in actions()
    assert {"Vraag", "Meegaan", "Abondance 9"}.isdisjoint(actions())


@native
def test_auction_tree_returns_ranked_initial_actions_with_shared_samples():
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", time_budget=0.15, seed=7
    )
    assert rows
    assert rows[0]["expected_score"] >= rows[-1]["expected_score"]
    assert {row["action"] for row in rows} >= {"Pass", "Vraag", "Solo"}
    # Pruned actions keep their measured sample counts.
    assert all(row["samples"] > 0 for row in rows)
    assert len({(row["action"], row["trump"]) for row in rows}) == len(rows)


@native
def test_asker_can_counter_after_one_circuit():
    bids = [
        dict(seat=0, action="Vraag"),
        dict(seat=1, action="Pass"),
        dict(seat=2, action="Abondance 9", trump="S"),
        dict(seat=3, action="Pass"),
    ]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", bids=bids, time_budget=0.15
    )
    assert {(r["action"], r["trump"]) for r in rows} == set(
        rules.auction_view(bids, "D2")["choices"]
    )
    assert {r["trump"] for r in rows if r["action"] == "Abondance 9"} == {"D"}
    assert {r["trump"] for r in rows if r["action"] == "Solo"} == {None, *rules.SUITS}


@native
def test_passing_respects_overcall():
    bids = [
        dict(seat=1, action="Pass"),
        dict(seat=2, action="Solo", trump="H"),
        dict(seat=3, action="Pass"),
    ]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=0, turned_card="H2", bids=bids, time_budget=0.15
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
            _wiezen_core.evaluate(
                strategy.Observation(
                    hand=_wiezen_core.cards.mask(list(_hand())),
                    dealer=1,
                    turned_card=26,
                    bids=actions,
                ),
                strategy.SearchConfig(time_budget_ms=50, seed=8),
            )


@pytest.mark.parametrize("contract", ["Troel", "Troela"])
@native
def test_auction_declaration_constrains_deals(contract):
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
        time_budget=0.15,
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
            _wiezen_core.evaluate(
                strategy.Observation(
                    hand=_wiezen_core.cards.mask(list(hand)),
                    dealer=3,
                    turned_card=13,
                    bids=[],
                    declaration=(contract, 0, 2),
                ),
                strategy.SearchConfig(time_budget_ms=50, seed=8),
            )


@pytest.mark.parametrize(("name", "card"), [("Troel", "SA"), ("Troela", "HK")])
def test_anonymous_declaration_permits_every_other_partner(name, card):
    caller = {"HA", "CA", "DA"}
    if name == "Troela":
        caller.add("SA")
    for p in (1, 2, 3):
        rules.validate_open_hands(
            caller, 0, "HA", {p: [card]}, (name, 0, None), partial=True
        )
        with pytest.raises(ValueError):
            rules.validate_open_hands(
                caller, 0, "HA", {p: [card]}, (name, 0, p % 3 + 1), partial=True
            )


def test_pre_exchange_ace_counts_apply_to_public_constraints():
    # A swap can create a third ace, but cannot conceal one in the original deal.
    ex = ("HA", "C2", 1)
    assert rules.validate_exchange({"C2", "CA", "DA"}, 2, "HA", ("HA", "C2", 0)) == {
        "HA",
        "CA",
        "DA",
    }
    with pytest.raises(ValueError):
        rules.validate_exchange({"HA", "CA", "DA"}, 0, "HA", ex)
    with pytest.raises(ValueError):
        rules.validate_exchange({"C2", "CA", "DA", "SA"}, 2, "HA", ("HA", "C2", 0))


def test_native_play_respects_turned_card_and_forced_opening():
    if _wiezen_core is None:
        pytest.skip("Native extension not installed")
    rows = strategy.recommend(
        sorted(_hand()),
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        "H",
        {},
        contract="Troel",
        target=8,
        declarer=1,
        partner=0,
        dealer=3,
        turned_card="C2",
        time_budget_seconds=0.1,
        seed=7,
    )
    assert [row["card"] for row in rows] == ["HA"]


@native
def test_bid_outcomes_distinguish_contract_success_from_passing():
    # Three passes leave the last bidder with all the trumps.
    bids = [{"seat": seat, "action": "Pass"} for seat in (1, 2, 3)]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=0, turned_card="H2", bids=bids, time_budget=0.5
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
    # All hearts cannot take a trick from this seat without trump. From
    # zero to two other seats can now match and change our loss by ±5 each.
    assert -25 <= piccolo["contract_expected_score"] <= -5
    guaranteed = next(
        r for r in rows if r["action"] == "Abondance 9" and r["trump"] == "H"
    )
    assert guaranteed["contract_expected_score"] == pytest.approx(15)
    # Earlier passers can overbid. The dealer then rebids Solo slim.
    # A short clock can finish before the first such draw. Check the
    # weighted mixture even when every completed draw stands.
    stands = guaranteed["stands_probability"]
    assert 0 < guaranteed["contract_samples"] <= guaranteed["samples"]
    assert 0 < stands <= 1
    assert guaranteed["expected_score"] == pytest.approx(
        15 * stands + 90 * (1 - stands)
    )


@native
def test_overcalled_bid_excludes_the_dealers_rebid_from_standing_results():
    # Give the next seat all clubs, guaranteeing a club Solo overcall.
    # The dealer can win Solo slim after the original bid is displaced.
    hands = {i: [s + r for r in strategy.RANKS] for i, s in enumerate(strategy.SUITS)}
    rows = strategy.auction_tree_advice(
        hands[0],
        dealer=0,
        turned_card="H2",
        bids=[{"seat": seat, "action": "Pass"} for seat in (1, 2, 3)],
        fixed_hands=strategy._hands(hands),
        time_budget=0.25,
    )
    bid = next(r for r in rows if r["action"] == "Abondance 9" and r["trump"] == "H")
    assert bid["samples"] > 0
    assert bid["expected_score"] == pytest.approx(90)
    assert bid["contract_samples"] == bid["stands_probability"] == 0
    assert bid["contract_probability"] is bid["contract_expected_score"] is None


@native
def test_unjoined_asker_can_compare_playing_to_redeal():
    bids = [{"seat": seat, "action": "Pass"} for seat in (1, 2, 3)]
    args = dict(dealer=0, turned_card="H2", phase="ask_alone", time_budget=0.15)
    with pytest.raises(ValueError, match="unjoined"):
        strategy.auction_tree_advice(_hand(), bids=bids, **args)
    asked = [*bids, {"seat": 0, "action": "Vraag"}]
    with pytest.raises(ValueError, match="unjoined"):
        strategy.auction_tree_advice(_hand(), bids=asked, **args)
    play, decline = strategy.auction_tree_advice(
        _hand(), bids=asked + bids, focus="Redeal", **args
    )
    assert play["paired_gap"] == 0
    assert decline["paired_gap"] == pytest.approx(60)
    assert decline["paired_se"] == pytest.approx(0)
    assert decline["paired_samples"] == play["samples"] > 0
    assert decline["evaluated_samples"] == 0
    assert play["action"] == "Vraag alleen"
    assert play["contract_probability"] == pytest.approx(1)
    assert play["expected_score"] == pytest.approx(60)
    assert decline["action"] == "Redeal"
    assert decline["expected_score"] == 0
    assert decline["contract_probability"] is None


@native
def test_native_redeal_first_matches_fixed_review_without_second_search(monkeypatch):
    hands = {i: [s + r for r in strategy.RANKS] for i, s in enumerate("CDSH")}
    bids = [{"seat": 0, "action": "Vraag"}] + [
        {"seat": seat, "action": "Pass"} for seat in (1, 2, 3)
    ]
    evaluate = _wiezen_core.evaluate
    native_rows = []

    def capture(*args, **kwargs):
        rows = evaluate(*args, **kwargs)
        native_rows.extend(row.copy() for row in rows)
        return rows

    monkeypatch.setattr(_wiezen_core, "evaluate", capture)
    rows = strategy.auction_tree_advice(
        hands[0],
        dealer=3,
        turned_card="H2",
        phase="ask_alone",
        bids=bids,
        focus="Vraag alleen",
        fixed_hands=strategy._hands(hands),
        time_budget=0.15,
    )
    assert native_rows == rows
    decline, play = rows
    assert decline.keys() == play.keys()
    assert decline["action"] == "Redeal" and decline["exact"]
    assert decline["expected_score"] == decline["paired_gap"] == 0
    assert decline["samples"] == decline["evaluated_samples"] == 0
    assert decline["tree_visits"] == decline["elapsed_seconds"] == 0
    assert play["action"] == "Vraag alleen"
    assert play["expected_score"] < 0
    assert play["paired_gap"] == pytest.approx(-play["expected_score"])
    assert decline["paired_samples"] == play["paired_samples"] == play["samples"] > 0


@native
def test_pass_scores_defense_when_it_closes_the_auction():
    # Dealer holds all hearts and is last to speak. A Solo in hearts
    # by seat one must fail because our trump takes the first trick.
    rows = strategy.auction_tree_advice(
        _hand(),
        dealer=0,
        turned_card="H2",
        time_budget=0.15,
        bids=[
            dict(seat=1, action="Solo", trump="H"),
            dict(seat=2, action="Pass"),
            dict(seat=3, action="Pass"),
        ],
    )
    passed = next(r for r in rows if r["action"] == "Pass")
    assert passed["expected_score"] == pytest.approx(25)
    assert passed["success_probability"] == 1
    assert passed["contract_probability"] is None
    assert _wiezen_core.last_tree_visits() > 0


@native
def test_earlier_passer_can_raise_or_join_in_native_advice():
    bids = [
        dict(seat=0, action="Pass"),
        dict(seat=1, action="Vraag"),
        dict(seat=2, action="Pass"),
        dict(seat=3, action="Pass"),
    ]
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", bids=bids, time_budget=0.25
    )
    assert {row["action"] for row in rows} == set(rules.legal_actions(bids, "D2"))
    assert all(row["samples"] > 0 for row in rows)


@pytest.mark.parametrize("name", ["Piccolo", "Miserie", "Miserie op tafel"])
@native
def test_passers_can_match_or_raise_the_new_independent_contract(name):
    bids = [dict(seat=p, action="Pass") for p in (0, 1, 2)]
    bids.append(dict(seat=3, action=name))
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", bids=bids, time_budget=0.25
    )
    assert {row["action"] for row in rows} == set(rules.legal_actions(bids, "D2"))
    assert all(row["samples"] > 0 for row in rows)


@native
def test_exhaustive_auction_bypasses_adaptive_and_reference_shortlists():
    for adaptive in (False, True):
        rows = strategy.auction_tree_advice(
            _hand(),
            dealer=3,
            turned_card="D2",
            time_budget=0.25,
            seed=75,
            exhaust_candidates=True,
            adaptive_auction=adaptive,
        )
        assert len(rows) == 27
        assert len({r["samples"] for r in rows}) == 1
        assert all(
            r["confirmed"] is None
            and r["evaluated_samples"] == r["samples"] == r["initial_samples"] > 0
            for r in rows
        )


@native
def test_partnership_advice_uses_priced_rows_for_live_and_review():
    import practice_review

    hands = {i: [s + r for r in strategy.RANKS] for i, s in enumerate("HCDS")}
    for bids, dealer in [([], 3), ([dict(seat=3, action="Vraag")], 2)]:
        for focus in [None, "Pass"]:
            rows = strategy.auction_tree_advice(
                hands[0],
                dealer=dealer,
                turned_card=hands[dealer][0],
                bids=bids,
                time_budget=0.25,
                seed=3,
                focus=focus,
            )
            assert all(
                "meegaan_probability" not in r and "vraag_probability" not in r
                for r in rows
            )
            options = practice_review._options(rows)
            assert all(
                o["meegaan_probability"] is None and o["vraag_probability"] is None
                for o in options
            )
            assert rows[0]["expected_score"] == max(
                r["expected_score"] for r in rows if r["confirmed"] is not False
            )
