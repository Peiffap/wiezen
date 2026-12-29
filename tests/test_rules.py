"""Table invariants independent of Streamlit and the simulation policies."""

import pytest

import rules
import strategy

HAND = set(rules.HEARTS)


# Independent table for every legal overcall, including equal levels.
PRIORITY = {
    "Pass": 0,
    "Vraag": 1,
    "Meegaan": 1,
    "Abondance 9": 2,
    "Piccolo": 3,
    "Abondance 10": 4,
    "Miserie": 5,
    "Abondance 11": 6,
    "Abondance 12": 7,
    "Troel": 8,
    "Troela": 8,
    "Miserie op tafel": 9,
    "Solo": 10,
    "Solo slim": 11,
}


def test_native_priority_reference_matches_agreed_table():
    assert dict(strategy.require_native().BID_PRIORITIES) == PRIORITY


def test_mandatory_declarations():
    three = (HAND - {"H2", "H3"}) | {"CA", "SA"}
    rules.validate_declarations(three, {0: "Troel (3 aces)"})
    with pytest.raises(ValueError):
        rules.validate_declarations(three, {0: "No Troel"})
    with pytest.raises(ValueError):
        rules.validate_declarations(three, {2: "Troel (3 aces)"})
    with pytest.raises(ValueError):
        rules.validate_declarations(HAND, {1: "Troel (3 aces)", 2: "Troel (3 aces)"})


def test_forced_heart_and_subsequent_ownership():
    hand = (HAND - {"HA", "HK"}) | {"C2", "C3"}

    def play(records, p, c):
        rules.validate_play(hand, records, p, c, 3, "S2", "Troela", 1, 0)

    play([], 0, "HQ")
    with pytest.raises(ValueError):
        rules.validate_play(hand, [], 0, "HQ", 3, "HK", "Troela", 1, 0)
    with pytest.raises(ValueError):
        play([], 0, "HJ")
    with pytest.raises(ValueError):
        play([(0, "HQ"), (1, "HA")], 2, "HK")


def test_time_ordered_voids():
    hand = set("S" + r for r in rules.RANKS)
    first = [(1, "HA"), (2, "H2"), (3, "H3"), (0, "S2")]
    second = [(1, "HK"), (2, "C2"), (3, "H4"), (0, "S3")]

    def play(records, p, c):
        rules.validate_play(hand, records, p, c, 3, "H4", "Vraag alleen", 1, None)

    play(first + second[:1], 2, "C2")
    with pytest.raises(ValueError, match="showing void"):
        play(first + second + [(1, "H5")], 2, "H6")
    with pytest.raises(ValueError):
        play(first + second[:2], 3, "D4")
    with pytest.raises(ValueError):
        play(first, 1, "S10")
    with pytest.raises(ValueError):
        play(first, 1, "H4")


def test_unseen_ace_cannot_force_undeclared_troel():
    # Both opponents discard on hearts. Only seat 1 could have the ace,
    # but two other aces already belong to that seat.
    hand = {"S" + r for r in rules.RANKS} - {"SA"} | {"H2"}
    records = [(1, "CA"), (2, "C2"), (3, "C3"), (0, "S2"), (1, "H3"), (2, "D2")]
    with pytest.raises(ValueError, match="legal deal"):
        rules.validate_play(hand, records, 3, "D3", 1, "DA", "Miserie", 1, None)


@pytest.mark.parametrize(
    "bid,suit,target,contract,trump,leader",
    [
        ("Solo", "H", 13, "Solo", "H", 2),
        ("Solo slim", None, 13, "Solo slim", "H", 2),
        ("Solo", None, 13, "Solo", None, 2),
        ("Abondance 11", "S", 11, "Abondance 11", "S", 2),
        ("Piccolo", None, 1, "Piccolo", None, 1),
        ("Miserie", None, 0, "Miserie", None, 1),
        ("Miserie op tafel", None, 0, "Miserie op tafel", None, 1),
    ],
)
def test_special_bid_beats_vraag(bid, suit, target, contract, trump, leader):
    bids = [
        dict(seat=1, action="Vraag"),
        dict(seat=2, action=bid, trump=suit),
        dict(seat=3, action="Pass"),
        dict(seat=0, action="Pass"),
    ]
    if bid == "Solo slim":
        bids = bids[:2]
    else:
        assert rules.auction_view(bids, dealer=0)["next"] == 1
        bids.append(dict(seat=1, action="Pass"))
    assert rules.auction_view(bids, dealer=0)["next"] is None
    assert rules.resolve(bids, 0, "H9") == dict(
        contract=contract,
        target=target,
        declarer=2,
        partner=None,
        trump=trump,
        leader=leader,
    )


def test_raise_reopens_both_partners_and_the_previous_passer():
    bids = [dict(seat=1, action="Vraag"), dict(seat=2, action="Meegaan", joins=1)]
    assert rules.standing_contract(bids, 0, "C2") == dict(
        contract="Vraag + meegaan", target=8, declarer=1, partner=2, trump="C", leader=1
    )
    bids.extend([dict(seat=3, action="Pass"), dict(seat=0, action="Piccolo")])
    assert rules.auction_view(bids, dealer=0)["next"] == 1
    assert {"Vraag", "Meegaan", "Abondance 9"}.isdisjoint(
        rules.legal_actions(bids, "C2")
    )
    bids.append(dict(seat=1, action="Abondance 10", trump="S"))
    assert rules.auction_view(bids, dealer=0)["next"] == 2
    bids.append(dict(seat=2, action="Pass"))
    assert rules.auction_view(bids, dealer=0)["next"] == 3
    bids.append(dict(seat=3, action="Pass"))
    assert rules.auction_view(bids, dealer=0)["next"] == 0
    bids.append(dict(seat=0, action="Pass"))
    assert rules.auction_view(bids, dealer=0)["next"] is None
    assert rules.resolve(bids, 0, "C2")["declarer"] == 1


def test_all_pass_and_unjoined_asker():
    bids = [dict(seat=p, action="Pass") for p in (1, 2, 3, 0)]
    assert rules.auction_view(bids, dealer=0)["next"] is None
    assert rules.resolve(bids, 0, "H9") is None
    bids[1]["action"] = "Vraag"
    assert rules.auction_view(bids, dealer=0)["next"] == 1
    assert {"Pass", "Meegaan", "Piccolo"} <= set(rules.legal_actions(bids, "H9"))
    bids.append(dict(seat=1, action="Pass"))
    assert rules.auction_view(bids, dealer=0)["next"] is None
    assert rules.resolve(bids, 0, "H9")["contract"] == "Vraag alleen"


@pytest.mark.parametrize("name", ["Miserie", "Piccolo", "Miserie op tafel"])
def test_three_independent_declarers_leave_one_defender(name):
    bids = [dict(seat=p, action=name) for p in (1, 2, 3)]
    assert name in rules.legal_actions(bids[:2], "D2")
    assert name not in rules.legal_actions(bids, "D2")
    assert rules.auction_view(bids, dealer=0)["next"] == 0
    assert "Solo" in rules.legal_actions(bids, "D2")
    assert rules.standing_contract(bids, 0, "D2")["miserie_players"] == [1, 2, 3]


def test_open_replaces_closed_and_can_be_matched():
    bids = [dict(seat=1, action="Miserie"), dict(seat=2, action="Miserie op tafel")]
    assert set(rules.legal_actions(bids, "D2")) == {
        "Pass",
        "Solo",
        "Solo slim",
        "Miserie op tafel",
    }
    bids.append(dict(seat=3, action="Miserie op tafel"))
    result = rules.standing_contract(bids, 0, "D2")
    assert result["miserie_players"] == [2, 3]
    assert (
        rules.auction_view(bids + [dict(seat=0, action="Pass")], dealer=0)["next"] == 1
    )


def test_abondance_same_level_only_for_turned_suit():
    bids = [dict(seat=2, action="Abondance 9", trump="H")]
    options = rules.bid_options(rules.auction_view(bids, "D2")["choices"])
    assert options["Abondance 9"] == ["D"]
    assert "Piccolo" in options
    bids.append(dict(seat=3, action="Abondance 9", trump="D"))
    rules.validate_auction(1, "D2", bids, "auction", [2, 3, 0, 1])
    assert "Abondance 9" not in rules.legal_actions(bids, "D2")
    assert rules.standing_contract(bids, 1, "D2")["declarer"] == 3
    bids[-1]["trump"] = "S"
    with pytest.raises(ValueError):
        rules.validate_auction(1, "D2", bids, "auction", [2, 3, 0, 1])


def test_exchanges_and_declining_miserie():
    denied = [("C4", 2)]
    rules.validate_refusal(HAND, 0, "HA", "C4", 2, [0, 2], [])
    with pytest.raises(ValueError):
        rules.validate_refusal(HAND, 0, "HA", "C4", 1, [0, 2], [])
    with pytest.raises(ValueError):
        rules.validate_exchange(HAND, 0, "HA", ("HA", "C4", 2), denied)
    ex = ("HA", "C2", 1)
    swapped = rules.validate_exchange(HAND, 0, "HA", ex, denied)
    assert swapped == HAND - {"HA"} | {"C2"}

    def play(p, card):
        rules.validate_play(
            swapped,
            [],
            p,
            card,
            0,
            "HA",
            "Miserie",
            0,
            None,
            exchange=ex,
            refused=denied,
        )

    play(1, "HA")
    for p, card in [(1, "C2"), (1, "C4"), (2, "HA")]:
        with pytest.raises(ValueError):
            play(p, card)
    spec = rules.standing_contract(
        [dict(seat=p, action="Miserie") for p in (0, 1)], 0, "HA"
    )
    remaining = rules.withdraw_dealer(spec, 0)
    assert remaining["declarer"] == 1 and "miserie_players" not in remaining
    assert rules.withdraw_dealer(remaining, 1) is None


def test_exposure_respects_turned_card_before_any_play():
    clubs = {"C" + r for r in rules.RANKS}
    rules.validate_open_hands(HAND, 1, "CA", {0: HAND, 1: clubs})
    for invalid in [clubs - {"CA"}, clubs - {"CA"} | {"S3"}, HAND]:
        with pytest.raises(ValueError):
            rules.validate_open_hands(HAND, 1, "CA", {1: invalid})


def test_turned_card_and_anonymous_troel():
    rules.validate_declarations(HAND, {1: "Troel (3 aces)"}, 1, "CA")
    with pytest.raises(ValueError):
        rules.validate_declarations(HAND, {1: "Troel (3 aces)"}, 2, "CA")
    rules.validate_partner(HAND, "Troel", 1, 0, 1, "CA")
    with pytest.raises(ValueError):
        rules.validate_partner(HAND, "Troel", 1, 0, 2, "CA")
    spec = rules.standing_contract([], 2, "D2", "Troel", 1)
    assert spec["leader"] is spec["partner"] is None
    assert set(rules.legal_actions([], "D2", "Troel")) == {
        "Pass",
        "Miserie op tafel",
        "Solo",
        "Solo slim",
    }


def test_ask_alone_advice_requires_every_other_seat_to_have_passed():
    order = [3, 0, 1, 2]
    prefix = [
        dict(seat=3, action="Pass"),
        dict(seat=0, action="Vraag"),
        dict(seat=1, action="Pass"),
    ]
    assert rules.auction_view(prefix, dealer=2)["next"] == 2
    assert "Meegaan" in rules.legal_actions(prefix, "H9")
    with pytest.raises(ValueError, match="unjoined"):
        rules.validate_auction(2, "H9", prefix, "ask_alone", order)
    joined = [*prefix, dict(seat=2, action="Meegaan", joins=0)]
    with pytest.raises(ValueError, match="unjoined"):
        rules.validate_auction(2, "H9", joined, "ask_alone", order)
    passed = [*prefix, dict(seat=2, action="Pass")]
    with pytest.raises(ValueError, match="unjoined"):
        rules.validate_auction(2, "H9", passed, "ask_alone", order)
    passed.append(dict(seat=3, action="Pass"))
    rules.validate_auction(2, "H9", passed, "ask_alone", order)
    assert rules.legal_actions(passed, "H9") == []


@pytest.mark.parametrize("dealer", range(4))
@pytest.mark.parametrize("earlier", range(4))
def test_vraag_invites_each_other_seat_once(dealer, earlier):
    order = [(dealer + i) % 4 for i in range(1, 5)]
    bids = [dict(seat=p, action="Pass") for p in order[:earlier]]
    asker = order[earlier]
    bids.append(dict(seat=asker, action="Vraag"))
    for offset in range(1, 4):
        p = (asker + offset) % 4
        view = rules.auction_view(bids, "H9", dealer=dealer)
        assert view["next"] == p
        actions = rules.bid_options(view["choices"])
        assert "Meegaan" in actions
        assert "Piccolo" in actions
        joined = [*bids, dict(seat=p, action="Meegaan", joins=asker)]
        result = rules.auction_view(joined, "H9", dealer=dealer, preview=(None, None))
        assert result["contract"]["partner"] == p
        assert result["next"] == ((p + 1) % 4 if offset < 3 else None)
        bids.append(dict(seat=p, action="Pass"))
    assert rules.auction_view(bids, dealer=dealer)["next"] is None


def test_overcall_closes_invitation_and_reopens_all_seats():
    bids = [
        dict(seat=0, action="Pass"),
        dict(seat=1, action="Vraag"),
        dict(seat=2, action="Pass"),
        dict(seat=3, action="Abondance 9", trump="H"),
    ]
    for seat in (0, 1, 2):
        assert rules.auction_view(bids, dealer=3)["next"] == seat
        assert "Meegaan" not in rules.legal_actions(bids, "H9")
        assert "Piccolo" in rules.legal_actions(bids, "H9")
        bids.append(dict(seat=seat, action="Pass"))
    assert rules.auction_view(bids, dealer=3)["next"] is None


def test_turned_suit_upgrade_restarts_all_three_responses():
    bids = [
        dict(seat=0, action="Abondance 9", trump="C"),
        dict(seat=1, action="Pass"),
        dict(seat=2, action="Pass"),
        dict(seat=3, action="Abondance 9", trump="H"),
    ]
    for seat in (0, 1, 2):
        assert rules.auction_view(bids, dealer=3)["next"] == seat
        assert "Abondance 9" not in rules.legal_actions(bids, "H9")
        bids.append(dict(seat=seat, action="Pass"))
    assert rules.resolve(bids, 3, "H9")["declarer"] == 3


@pytest.mark.parametrize("name", ["Piccolo", "Miserie", "Miserie op tafel"])
def test_late_independent_bid_reopens_matching_until_full(name):
    bids = [dict(seat=p, action="Pass") for p in (1, 2, 3)]
    bids.append(dict(seat=0, action=name))
    for p in (1, 2):
        assert rules.auction_view(bids, dealer=0)["next"] == p
        assert {"Pass", name, "Solo"} <= set(rules.legal_actions(bids, "D2"))
        with pytest.raises(ValueError, match="response"):
            rules.resolve(bids, 0, "D2")
        bids.append(dict(seat=p, action=name))
    assert rules.auction_view(bids, dealer=0)["next"] == 3
    assert "Solo" in rules.legal_actions(bids, "D2")
    assert name not in rules.legal_actions(bids, "D2")
    bids.append(dict(seat=3, action="Pass"))
    assert rules.auction_view(bids, dealer=0)["next"] is None
    assert not rules.legal_actions(bids, "D2")
    assert rules.resolve(bids, 0, "D2")["miserie_players"] == [0, 1, 2]


def test_only_three_passes_after_vraag_close_the_invitation():
    bids = [dict(seat=p, action="Pass") for p in (1, 2, 3)]
    bids.append(dict(seat=0, action="Vraag"))
    for p in (1, 2, 3):
        with pytest.raises(ValueError, match="response"):
            rules.resolve(bids, 0, "D2")
        bids.append(dict(seat=p, action="Pass"))
    assert rules.resolve(bids, 0, "D2")["contract"] == "Vraag alleen"


def test_reachable_auction_states_terminate_and_never_lower_the_bid():
    # Fix the dealer and turned suit by symmetry. Histories that leave the
    # same rights, standing group and speaker have the same continuations.
    seen, path = set(), set()

    def visit(bids, base):
        view = rules.auction_view(bids, "H2", base, dealer=3)
        standing = [bids[i] for i in view["standing"]]
        remaining = view["remaining"]
        seat = view["next"]
        group = tuple((b["seat"], b["action"], b["trump"]) for b in standing)
        key = base, group, remaining, seat
        assert key not in path, "Auction cycle"
        if key in seen:
            return
        seen.add(key)
        actions = {action for action, _ in view["choices"]}
        if seat is None:
            assert not actions
            result = rules.resolve(bids, 3, "H2", base, 0 if base else None)
            if result is None or result["contract"] in {"Troel", "Troela"}:
                assert [b["action"] for b in bids] == ["Pass"] * 4
            elif result["contract"] == "Vraag alleen":
                assert [b["action"] for b in bids[-4:]] == ["Vraag"] + ["Pass"] * 3
            return
        path.add(key)
        assert "Pass" in actions
        top = standing[0]["action"] if standing else base or "Pass"
        assert "Solo slim" in actions
        assert seat == ((bids[-1]["seat"] + 1) % 4 if bids else 0)
        for action, trump in view["choices"]:
            if action != "Pass":
                assert PRIORITY[action] >= PRIORITY[top]
            visit([*bids, dict(seat=seat, action=action, trump=trump)], base)
        path.remove(key)

    for base in (None, "Troel", "Troela"):
        visit([], base)


def test_public_preview_keeps_matching_order_and_anonymous_overcalls():
    bids = [dict(seat=s, action="Miserie") for s in (3, 0, 1)]
    spec = rules.standing_contract(bids, 2, "S3")
    assert spec["miserie_players"] == [3, 0, 1]
    assert rules.withdraw_dealer(spec, 0)["miserie_players"] == [3, 1]
    solo = [dict(seat=3, action="Solo")]
    assert rules.standing_contract(solo, 2, None, "Troel", 1)["partner"] is None
    with pytest.raises(ValueError, match="response"):
        rules.resolve(solo, 2, "D2")
    with pytest.raises(ValueError, match="anonymous"):
        rules.validate_auction(3, "D2", [], "auction", [0, 1, 2, 3], "Troel", 1, 2)


@pytest.mark.parametrize("seat", [None, True, -1, 257])
def test_round_labels_are_the_only_projection_without_seats(seat):
    bids = [dict(action="Vraag")]
    if seat is not None:
        bids[0]["seat"] = seat
    assert list(rules.bidding_rounds(bids)) == [(1, bids[0])]
    for query in (
        lambda: rules.bid_records(bids),
        lambda: rules.auction_view(bids, dealer=3)["next"],
        lambda: rules.standing_contract(bids, 3, "D2"),
        lambda: rules.legal_actions(bids, "D2"),
    ):
        with pytest.raises(ValueError, match="Seat"):
            query()


def test_batch_picker_matches_individual_ownership_and_order(monkeypatch):
    core = strategy.require_native()
    count = 0
    batch = core.possible_cards

    def observe(*args):
        nonlocal count
        count += 1
        return batch(*args)

    monkeypatch.setattr(core, "possible_cards", observe)
    clubs = {"C" + rank for rank in rules.RANKS}
    exposed = clubs - {"C2", "C3"} | {"D2", "D3"}
    prefix = [(2, "C2"), (3, "C3"), (0, "H2")]
    swapped = HAND - {"HA"} | {"C2"}
    cases = [
        (HAND, [], 1, 0, "HA", "Miserie", 1, None, {}),
        (
            HAND,
            [(1, "C2")],
            2,
            0,
            "HA",
            "Miserie op tafel",
            1,
            None,
            dict(open_hands={1: clubs}),
        ),
        (
            swapped,
            [],
            1,
            0,
            "HA",
            "Miserie",
            0,
            None,
            dict(exchange=("HA", "C2", 1), refused=[("C4", 2)]),
        ),
        (clubs - {"CA"} | {"D2"}, [], 2, 0, "C2", "Troel", 1, 2, {}),
        (clubs - {"CA"} | {"D2"}, [], 1, 0, "C3", "Troela", 2, 1, {}),
        (
            HAND,
            [(1, "C2"), (2, "D2"), (3, "S2"), (0, "H2"), (1, "C3")],
            2,
            0,
            "H2",
            "Vraag alleen",
            1,
            None,
            {},
        ),
    ]
    # Full and partial exposures must follow clubs. H3 conflicts with seat zero.
    for shown in (exposed, exposed - {"C4"}, exposed - {"C4"} | {"H3"}):
        extra = dict(open_hands={1: shown})
        cases.append((HAND, prefix, 1, 0, "HA", "Miserie op tafel", 1, None, extra))
    for hand, records, actor, dealer, turned, label, declarer, partner, extra in cases:
        args = dealer, turned, label, declarer, partner
        menu = rules.validate_play(hand, records, actor, rules.MENU, *args, **extra)
        expected = []
        for card in strategy.DECK:
            try:
                rules.validate_play(hand, records, actor, card, *args, **extra)
            except ValueError:
                continue
            expected.append(card)
        assert menu == expected
        if records == prefix:
            assert set(menu) == (
                set() if "H3" in extra["open_hands"][1] else clubs - {"C2", "C3"}
            )
        if label == "Miserie" and not extra:
            assert set(menu) == rules.DECK - HAND
        if label == "Troela":
            assert menu and all(card.startswith("H") and card != "HA" for card in menu)
    assert count == len(cases)


def test_declared_seat_and_turned_card_come_from_the_same_native_hand():
    assert rules.validate_declarations(
        HAND, {0: "No Troel", 1: "Troel (3 aces)"}, 1, "CA"
    ) == ("Troel", 1)
    assert rules.validate_declarations(HAND, {0: "No Troel"}, 0, "H2") is None
    with pytest.raises(ValueError):
        rules.validate_declarations(HAND, {True: "No Troel"}, 0, "H2")
    with pytest.raises(ValueError):
        rules.validate_turned(HAND, True, "C2")
    with pytest.raises(ValueError):
        rules.validate_declarations(HAND, {1: "invalid"}, 1, "C2")


@pytest.mark.parametrize(
    "dealer,turned,owner", [(0, "H2", 1), (3, "S2", 0), (3, "S2", 1)]
)
def test_exchange_and_refusal_menus_match_typed_entry(dealer, turned, owner):
    previous = [("C4", 2)]
    for refusing in (None, [dealer, owner]):
        menu = rules.request_cards(HAND, dealer, turned, owner, previous, refusing)
        assert turned not in menu and "C4" not in menu
        expected = []
        for card in strategy.DECK:
            try:
                if refusing:
                    rules.validate_refusal(
                        HAND, dealer, turned, card, owner, refusing, previous
                    )
                else:
                    rules.validate_exchange(
                        HAND, dealer, turned, (turned, card, owner), previous
                    )
            except ValueError:
                continue
            expected.append(card)
        assert menu == expected
        assert set(menu) == (HAND if owner == 0 else rules.DECK - HAND - {turned, "C4"})


@pytest.mark.parametrize(
    "label,side,level,canonical,target",
    [
        ("Vraag", [1], None, "Vraag alleen", 5),
        ("Vraag", [1, 0], None, "Vraag + meegaan", 8),
        ("Meegaan", [2, 3], None, "Vraag + meegaan", 8),
        ("Alleen", [0], None, "Vraag alleen", 5),
        ("High-heart variant", [3, 0], None, "Troela", 9),
        ("Open Miserie", [0, 3], 0, "Miserie op tafel", 0),
        ("Abondance", [2], 11, "Abondance 11", 11),
        ("Abondance 12 (S)", [2], None, "Abondance 12", 12),
    ],
)
def test_recorded_contracts_share_the_resolved_bid(
    label, side, level, canonical, target
):
    info = rules.contract_info(dict(contract=label, side=side, target=level))
    assert (info["contract"], info["target"]) == (canonical, target)
    assert info["independent"] == (canonical == "Miserie op tafel")
    assert info["partnership"] == (canonical in ("Vraag + meegaan", "Troela"))


@pytest.mark.parametrize(
    "name,target",
    [("Abondance", None), ("Abondance 10", 11), ("Miserie", False), ("Pass", 0)],
)
def test_bad_target_never_silently_changes_a_saved_game(name, target):
    game = dict(contract=name, target=target)
    with pytest.raises(ValueError):
        rules.contract_info(game)
    assert rules.table_goal(game) == dict(target=target, independent=None)
