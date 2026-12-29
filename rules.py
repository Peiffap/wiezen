"""Shared table rules for manual entry, simulations and tournament play."""

try:
    from wiezen_core import _wiezen_core
except (ImportError, OSError):
    _wiezen_core = None

# Display metadata is optional when opening an archive without an engine.
codec = getattr(_wiezen_core, "cards", None)
SUITS = getattr(codec, "SUITS", "")
RANKS = tuple(getattr(codec, "RANKS", ()))
DECK = frozenset(getattr(codec, "DECK", ()))
ACES = frozenset(getattr(codec, "ACES", ()))
HEARTS = tuple(getattr(codec, "HEARTS", ()))
TARGETS = {
    "Vraag alleen": 5,
    "Vraag + meegaan": 8,
    "Troel": 8,
    "Troela": 9,
    "High-heart variant": 9,
    "Piccolo": 1,
    "Miserie": 0,
    "Miserie op tafel": 0,
    "Solo": 13,
    "Solo slim": 13,
    **{f"Abondance {n}": n for n in range(9, 13)},
}


def _seats(*values):
    if any(type(s) is not int or s not in range(4) for s in values):
        raise ValueError("Seat must be an integer from 0 to 3")


def validate_turned(hand, dealer, turned_card):
    _seats(dealer)
    if turned_card not in DECK or (turned_card in hand) != (dealer == 0):
        raise ValueError("The turned-up card must belong to the dealer")


def validate_declarations(hand, declarations, dealer=None, turned_card=None):
    """Check all public facts, including those known before seat zero speaks."""
    _seats(*declarations)
    labels = {"Troel (3 aces)": "Troel", "Troela (4 aces)": "Troela", "No Troel": None}
    own = _native().declaration(codec.mask(list(hand)))
    if 0 in declarations and labels.get(declarations[0], "") != own:
        raise ValueError(f"Your hand requires {own or 'No Troel'}")
    announced = [
        (p, labels.get(name)) for p, name in declarations.items() if name != "No Troel"
    ]
    if len(announced) > 1 or any(not name for _, name in announced):
        raise ValueError("Only one Troel or Troela declaration is possible")
    if turned_card is not None:
        validate_turned(hand, dealer, turned_card)
    if announced:
        caller, name = announced[0]
        _check_position(hand, [], dealer, turned_card, (name, caller, None), None, {})


def validate_partner(hand, contract, declarer, partner, dealer=None, turned_card=None):
    _seats(declarer, partner)
    _check_position(
        hand, [], dealer, turned_card, (contract, declarer, partner), None, {}
    )


def _opening(hands, contract, declarer):
    _seats(declarer, *hands)
    return _native().forced_opening(
        codec.hands({p: list(h) for p, h in hands.items()}), contract, declarer
    )


def forced_partner(hands, contract, declarer):
    """Resolve only in a simulated deal or after the overcall window closes."""
    return _opening(hands, contract, declarer)[0]


def forced_card(hands, contract, declarer, partner):
    _seats(partner)
    holder, card = _opening(hands, contract, declarer)
    if partner != holder:
        raise ValueError("Forced opening card must belong to the declared partner")
    return codec.label(card)


MULTI = {"Piccolo", "Miserie", "Miserie op tafel"}


def _native():
    # strategy imports the display vocabulary above even for read-only archives.
    from strategy import require_native

    return require_native()


def bid_records(bids):
    records = []
    for bid in bids or ():
        seat, joins = bid.get("seat"), bid.get("joins")
        _seats(seat)
        if joins is not None:
            _seats(joins)
        records.append((seat, bid["action"], joins, bid.get("trump")))
    return records


def auction_view(bids, turned_card=None, base_contract=None, preview=None):
    """Project the recorded prefix without inferring missing bids or hidden hands."""
    if preview is not None:
        dealer, caller, partner = preview
        _seats(dealer, *(p for p in (caller, partner) if p is not None))
    records = bid_records(bids)
    return _native().auction_view(
        records,
        codec.card_id(turned_card) if turned_card is not None else None,
        base_contract,
        preview,
    )


def bidding_rounds(bids):
    # Grouping only needs the ordered action names. Never feed these rows
    # to an observation, a next-bidder query or a contract preview.
    actions = [(0, bid["action"], None, None) for bid in bids]
    return zip(_native().auction_view(actions)["rounds"], bids, strict=True)


def next_bidder(dealer, bids):
    _seats(dealer)
    records = bid_records(bids)
    return _native().auction_view(records, dealer=dealer)["next"]


def bid_options(bids, turned_card, base_contract=None):
    options = {}
    for action, suit in auction_view(bids, turned_card, base_contract)["choices"]:
        options.setdefault(action, []).append(suit)
    return options


def legal_actions(bids, turned_card, base_contract=None):
    return list(bid_options(bids, turned_card, base_contract))


def bid_suits(action, bids, turned_card):
    return bid_options(bids, turned_card).get(action, [])


def validate_auction(
    dealer,
    turned_card,
    bids,
    phase,
    bid_order,
    base_contract=None,
    base_declarer=None,
    base_partner=None,
):
    """Validate an advice prefix from the perspective of the next bidder, seat 0."""
    _seats(dealer)
    bid_order = list(bid_order)
    _seats(*bid_order)
    if phase not in ("auction", "ask_alone") or len(bid_order) != 4:
        raise ValueError(
            "Auction order must start left of the dealer and proceed clockwise"
        )
    if turned_card not in DECK:
        raise ValueError("Auction requires the dealer's turned card")
    if base_partner is not None:
        raise ValueError("Troel partner must remain anonymous during bidding")
    if base_contract is not None:
        _seats(base_declarer)
        if base_contract not in ("Troel", "Troela"):
            raise ValueError("Invalid Troel/Troela declaration")
    elif base_declarer is not None:
        raise ValueError("Unexpected declarer")
    _native().validate_auction(
        dealer,
        codec.card_id(turned_card),
        bid_records(bids),
        phase == "ask_alone",
        bid_order,
        (base_contract, base_declarer, None) if base_contract else None,
    )


def resolve(
    bids, dealer, turned_card, base_contract=None, base_declarer=None, base_partner=None
):
    """Close bidding only when nobody still owes a response."""
    view = auction_view(
        bids, turned_card, base_contract, (dealer, base_declarer, base_partner)
    )
    if view["remaining"]:
        raise ValueError("Auction still needs a response")
    return view.get("contract")


def standing_contract(
    bids, dealer, turned_card, base_contract=None, base_declarer=None, base_partner=None
):
    """Preview a contract even if the closing passes were never recorded."""
    return auction_view(
        bids, turned_card, base_contract, (dealer, base_declarer, base_partner)
    ).get("contract")


def withdraw_dealer(spec, dealer):
    _seats(dealer)
    group = spec.get("miserie_players") or [spec["declarer"]]
    _seats(*group)
    players = _native().withdraw_dealer(spec["contract"], group, dealer)
    if not players:
        return None
    result = dict(spec, declarer=players[0])
    result.pop("miserie_players", None)
    if len(players) > 1:
        result["miserie_players"] = players
    return result


def exchange_owners(dealer, exchange):
    """Both cards become public, including their destination after a swap."""
    turned, requested, owner = exchange
    _seats(dealer, owner)
    if (
        turned not in DECK
        or requested not in DECK
        or turned == requested
        or owner == dealer
    ):
        raise ValueError(
            "Exchange requires two distinct cards held by different players"
        )
    return {turned: owner, requested: dealer}


def _check_position(
    hand,
    records,
    dealer,
    turned_card,
    declaration,
    opening,
    visible,
    exchange=None,
    refused=None,
    *,
    menu=None,
):
    """Require a legal completion after accounting for all public ownership."""
    owners = [(0, c) for c in hand]
    if exchange:
        if declaration or exchange[0] != turned_card:
            raise ValueError("Exchange contradicts the declaration or turned card")
        owners.extend((p, c) for c, p in exchange_owners(dealer, exchange).items())
    elif turned_card is not None:
        validate_turned(hand, dealer, turned_card)
        owners.append((dealer, turned_card))
    owners.extend((p, c) for c, p in refused or ())
    owners.extend((p, c) for p, cards in (visible or {}).items() for c in cards)
    if declaration:
        name, caller, *partner = declaration
        declaration = (name, caller, partner[0] if partner else None)
        _seats(caller, *(p for p in partner if p is not None))
    _seats(*(p for p, _ in owners), *(p for p, _ in records))
    args = (
        codec.records(owners),
        codec.records([tuple(play) for play in records]),
        declaration,
        codec.card_id(opening) if opening is not None else None,
        (dealer, codec.card_id(exchange[0]), codec.card_id(exchange[1]), exchange[2])
        if exchange
        else None,
    )

    if menu is not None:
        return codec.labels(_native().possible_cards(*args, *menu))
    _native().validate_position(*args)


MENU = object()


def validate_play(
    hand,
    records,
    seat,
    card,
    dealer,
    turned_card,
    contract,
    declarer,
    partner,
    declaration=None,
    open_hands=None,
    exchange=None,
    refused=None,
):
    """Check a proposed play before committing it to the manual entry log."""
    plays = records if card is MENU else [*records, (seat, card)]
    opening = None
    if contract in ("Troel", "Troela"):
        if (plays[0][0] if plays else seat) != partner:
            raise ValueError("The Troel/Troela partner must open")
        declaration = (contract, declarer, partner)
        opening = plays[0][1] if plays else None
    if exchange and contract != "Miserie":
        raise ValueError("Only closed Miserie allows a card exchange")
    if open_hands and contract != "Miserie op tafel":
        raise ValueError("Only open Miserie exposes hands")
    return _check_position(
        hand,
        plays,
        dealer,
        turned_card,
        declaration,
        opening,
        open_hands,
        exchange,
        refused,
        menu=(seat, not plays and contract in ("Troel", "Troela"))
        if card is MENU
        else None,
    )


def validate_open_hands(
    hand, dealer, turned_card, open_hands, declaration=None, *, partial=False
):
    _seats(*open_hands)
    if not partial and any(len(cards) != 13 for cards in open_hands.values()):
        raise ValueError("Expose all 13 distinct cards before trick one")
    for cards in open_hands.values():
        codec.mask(list(cards))
    _check_position(hand, [], dealer, turned_card, declaration, None, open_hands)


def validate_refusal(hand, dealer, turned_card, card, owner, players, refused=()):
    if owner == dealer or owner not in players or dealer not in players:
        raise ValueError("Only another Miserie declarer can refuse the dealer")
    if card in dict(refused):
        raise ValueError("Choose a different card after a refusal")
    _check_position(
        hand, [], dealer, turned_card, None, None, {}, refused=[*refused, (card, owner)]
    )


def validate_exchange(hand, dealer, turned_card, exchange, refused=()):
    """Validate original ownership and return a new post-exchange user hand."""
    validate_turned(hand, dealer, turned_card)
    exchange_owners(dealer, exchange)
    turned, requested, owner = exchange
    if (
        turned != turned_card
        or (requested in hand) != (owner == 0)
        or requested in dict(refused)
    ):
        raise ValueError(
            "Requested card conflicts with the original hand or previous refusal"
        )
    result = codec.exchange(
        codec.mask(list(hand)),
        codec.card_id(turned),
        codec.card_id(requested),
        dealer,
        owner,
    )
    _check_position(result, [], dealer, turned_card, None, None, {}, exchange, refused)
    return set(result)
