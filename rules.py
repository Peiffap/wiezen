"""Shared table rules for manual entry, simulations and tournament play."""

from itertools import product

SUITS = "HCDS"
RANKS = ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")
DECK = frozenset(s + r for s in SUITS for r in RANKS)
ACES = frozenset(s + "A" for s in SUITS)
HEARTS = tuple("H" + r for r in reversed(RANKS))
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
    names = {3: "Troel (3 aces)", 4: "Troela (4 aces)"}
    aces = len(ACES.intersection(hand))
    own = names.get(aces, "No Troel")
    if declarations.get(0, own) != own:
        raise ValueError(f"Your hand requires {own}")
    announced = [d for s, d in declarations.items() if s and d != "No Troel"]
    if len(announced) > 1 or any(d not in names.values() for d in announced):
        raise ValueError("Only one Troel or Troela declaration is possible")
    if announced and aces > (1 if announced[0] == names[3] else 0):
        raise ValueError("The declaration contradicts the aces in your hand")
    if turned_card is not None:
        validate_turned(hand, dealer, turned_card)
        if announced:
            declarer = next(
                s for s in declarations if s and declarations[s] != "No Troel"
            )
            if turned_card in ACES and dealer not in (0, declarer):
                if aces or announced[0] == names[4]:
                    raise ValueError("The turned ace contradicts this declaration")


def validate_partner(hand, contract, declarer, partner, dealer=None, turned_card=None):
    _seats(declarer, partner)
    if contract not in ("Troel", "Troela") or partner == declarer:
        raise ValueError("Troel or Troela requires a distinct partner")
    if contract == "Troel":
        expected = 3 if declarer == 0 else int(partner == 0)
        if len(ACES.intersection(hand)) != expected:
            raise ValueError("The fourth ace must be with the Troel partner")
    elif declarer == 0:
        if not ACES.issubset(hand):
            raise ValueError("Troela requires all four aces")
    elif (
        ACES.intersection(hand)
        or (partner == 0 and not set(hand).intersection(HEARTS))
        or ("HK" in hand and partner != 0)
    ):
        raise ValueError(
            "Troela partner must hold the highest heart outside declarer's hand"
        )
    if turned_card is not None:
        _check_position(
            hand, [], dealer, turned_card, (contract, declarer, partner), None, {}
        )


def _identifying_card(hands, contract, declarer):
    _seats(declarer)
    missing = ACES.difference(hands[declarer])
    if contract == "Troel" and len(missing) == 1:
        card = next(iter(missing))
    elif contract == "Troela" and not missing:
        card = next((c for c in HEARTS if c not in hands[declarer]), None)
    else:
        raise ValueError("Declaration contradicts declarer's aces")
    return card


def forced_partner(hands, contract, declarer):
    """Resolve only in a simulated deal or after the overcall window closes."""
    card = _identifying_card(hands, contract, declarer)
    for seat in range(4):
        if seat != declarer and card in hands[seat]:
            return seat
    raise ValueError("No matching Troel/Troela partner")


def forced_card(hands, contract, declarer, partner):
    _seats(partner)
    card = _identifying_card(hands, contract, declarer)
    if partner == declarer or card not in hands[partner]:
        raise ValueError("Forced opening card must belong to the declared partner")
    return card


MULTI = {"Piccolo", "Miserie", "Miserie op tafel"}


def _invitation(standing):
    if standing:
        action = standing[0]["action"]
        if action == "Vraag" and len(standing) == 1:
            return "Meegaan"
        if action in MULTI and len(standing) < 3:
            return action
    return None


def _auction(bids, *, starts=None):
    """Each fresh bid starts one clockwise lap. Joining uses one turn."""
    standing, remaining = [], 4
    for index, bid in enumerate(bids):
        action = bid["action"]
        if action == "Pass":
            remaining -= 1
        elif action == _invitation(standing):
            standing.append(bid)
            remaining -= 1
        else:
            if starts is not None and index:
                starts.append(index)
            standing = [bid]
            remaining = 0 if action == "Solo slim" else 3
    return standing, remaining


def bidding_rounds(bids):
    """Opening passes form their own row. A new offer resets responses."""
    starts = [0]
    _auction(bids, starts=starts)
    for number, (start, end) in enumerate(zip(starts, [*starts[1:], len(bids)]), 1):
        for index in range(start, end):
            yield number, bids[index]


def next_bidder(dealer, bids):
    """The next clockwise seat that owes a response, or None at closure."""
    _seats(dealer)
    _, remaining = _auction(bids)
    last = bids[-1]["seat"] if bids else dealer
    return (last + 1) % 4 if remaining > 0 else None


def legal_actions(bids, turned_card, base_contract=None):
    standing, remaining = _auction(bids)
    if remaining <= 0:
        return []
    top = standing[0]["action"] if standing else base_contract or "Pass"
    actions = ["Pass"]
    if top == "Pass":
        actions.append("Vraag")
    if invitation := _invitation(standing):
        actions.append(invitation)
    if top.startswith("Abondance") and standing[0]["trump"] != turned_card[0]:
        actions.append(top)
    actions.extend(
        a
        for a, n in PRIORITY.items()
        if n > max(1, PRIORITY[top]) and a not in ("Troel", "Troela")
    )
    return actions


def bid_suits(action, bids, turned_card):
    if action.startswith("Abondance"):
        if any(b["action"] == action for b in bids):
            return [turned_card[0]]
        return list(SUITS)
    if action == "Solo":
        return [*SUITS, None]
    if action in ("Solo slim", "Vraag"):
        return [turned_card[0]]
    return [None]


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
    if phase not in ("auction", "ask_alone") or list(bid_order) != [
        (dealer + i) % 4 for i in range(1, 5)
    ]:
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
    asker = None
    for i, b in enumerate(bids):
        _seats(b.get("seat"))
        prefix = bids[:i]
        if next_bidder(dealer, prefix) != b["seat"]:
            raise ValueError("Bid is out of turn")
        a = b.get("action")
        if a not in legal_actions(prefix, turned_card, base_contract):
            raise ValueError(f"Illegal bid: {a}")
        if a == "Vraag":
            asker = b["seat"]
        if b.get("joins") != (asker if a == "Meegaan" else None):
            raise ValueError("Meegaan must name the current asker")
        suit = b.get("trump")
        if suit is None and a in ("Vraag", "Solo slim"):
            continue
        if suit not in bid_suits(a, prefix, turned_card):
            raise ValueError("Invalid trump for bid")
    if phase == "ask_alone":
        final = standing_contract(bids, dealer, turned_card)
        if (
            next_bidder(dealer, bids) is not None
            or not final
            or final["contract"] != "Vraag alleen"
            or final["declarer"] != 0
        ):
            raise ValueError("Expected a completed, unjoined Vraag by seat zero")
    elif next_bidder(dealer, bids) != 0:
        raise ValueError("Seat zero is not the next bidder")


def resolve(
    bids, dealer, turned_card, base_contract=None, base_declarer=None, base_partner=None
):
    """Close bidding only when nobody still owes a response."""
    if next_bidder(dealer, bids) is not None:
        raise ValueError("Auction still needs a response")
    return standing_contract(
        bids, dealer, turned_card, base_contract, base_declarer, base_partner
    )


def standing_contract(
    bids, dealer, turned_card, base_contract=None, base_declarer=None, base_partner=None
):
    """Preview the current contract without deciding whether bidding is over."""
    standing, _ = _auction(bids)
    leader = (dealer + 1) % 4
    partner = None
    if not standing:
        if not base_contract:
            return None
        contract = base_contract
        declarer = base_declarer
        leader = partner = base_partner
        trump = "H" if contract == "Troela" else None
    else:
        best = standing[0]
        contract = best["action"]
        declarer = best["seat"]
        trump = best.get("trump")
        if contract == "Vraag":
            partner = standing[1]["seat"] if len(standing) > 1 else None
            contract = "Vraag alleen" if partner is None else "Vraag + meegaan"
            trump = turned_card[0]
        if contract == "Solo slim":
            trump = turned_card[0]
        if contract in ("Solo", "Solo slim") or contract.startswith("Abondance"):
            leader = declarer
    result = dict(
        contract=contract,
        target=TARGETS[contract],
        declarer=declarer,
        partner=partner,
        trump=trump,
        leader=leader,
    )
    if contract in MULTI and len(standing) > 1:
        result["miserie_players"] = [b["seat"] for b in standing]
    return result


def withdraw_dealer(spec, dealer):
    _seats(dealer)
    players = list(spec.get("miserie_players") or [spec["declarer"]])
    if spec["contract"] != "Miserie" or dealer not in players:
        raise ValueError("Only a dealer playing closed Miserie may withdraw")
    players.remove(dealer)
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


def ordinary_owners(known, records, dealer=None, exchange=None):
    """Constrain original ace counts while assigning cards to post-swap hands."""
    hands = [set(known.get(p, ())) for p in range(4)]
    for seat, card in records:
        hands[seat].add(card)
    fixed = exchange_owners(dealer, exchange) if exchange else {}
    for card, p in fixed.items():
        hands[p].add(card)
    remaining = sorted(ACES.difference(*hands))
    counts = [len(hand & ACES) for hand in hands]
    if exchange:
        turned, requested, owner = exchange
        change = int(turned in ACES) - int(requested in ACES)
        counts[dealer] += change
        counts[owner] -= change
    players = [p for p in range(4) if counts[p] < 2 and len(hands[p]) < 13]
    for seats in product(players, repeat=len(remaining)):
        if all(counts[p] + seats.count(p) <= 2 for p in range(4)):
            yield {**fixed, **dict(zip(remaining, seats))}


def declaration_owners(contract, declarer, partner=None, forced=None):
    """Partition hands by the identifying card and its still-possible holder."""
    _seats(declarer)
    if partner is not None:
        _seats(partner)
    if contract not in ("Troel", "Troela") or partner == declarer:
        raise ValueError("Invalid Troel or Troela declaration")
    partners = (
        [partner] if partner is not None else [p for p in range(4) if p != declarer]
    )
    fixed = {c: declarer for c in ACES}
    for card in sorted(ACES) if contract == "Troel" else HEARTS[1:]:
        if forced is None or card == forced:
            for p in partners:
                yield {**fixed, card: p}
        if contract == "Troela":
            fixed[card] = declarer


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
):
    """Require a legal completion after accounting for all public ownership."""
    _seats(dealer)
    known = {}

    def assign(card, player):
        _seats(player)
        if card not in DECK or known.setdefault(card, player) != player:
            raise ValueError(f"{card} contradicts known card ownership")

    for card in hand:
        assign(card, 0)
    if exchange:
        if declaration or exchange[0] != turned_card:
            raise ValueError("Exchange contradicts the declaration or turned card")
        for card, player in exchange_owners(dealer, exchange).items():
            assign(card, player)
    else:
        validate_turned(hand, dealer, turned_card)
        assign(turned_card, dealer)
    for card, owner in refused or ():
        assign(card, owner)
    for player, cards in (visible or {}).items():
        for card in cards:
            assign(card, player)
    voids = [set() for _ in range(4)]
    played = set()
    for i, (player, card) in enumerate(records):
        _seats(player)
        assign(card, player)
        if card in played:
            raise ValueError(f"{card} has already been played")
        if card[0] in voids[player]:
            raise ValueError("Player previously showed out of this suit")
        if i % 4:
            if player != (records[i - 1][0] + 1) % 4:
                raise ValueError("Play must proceed clockwise")
            lead = records[i - i % 4][1][0]
            if card[0] != lead:
                voids[player].add(lead)
        played.add(card)
    if any(c not in played and c[0] in voids[s] for c, s in known.items()):
        raise ValueError("Player must follow suit while holding a card of that suit")
    capacity = [13 - list(known.values()).count(p) for p in range(4)]
    if min(capacity) < 0:
        raise ValueError("More than 13 cards assigned to a player")

    # Hall's condition checks all seat subsets after fixing the few cards
    # constrained by the declaration. Voids affect only cards still in hand.
    masks = {s: sum(1 << p for p in range(4) if s not in voids[p]) for s in SUITS}
    if declaration:
        options = declaration_owners(*declaration, forced=opening)
    else:
        options = ordinary_owners(
            {}, [(p, c) for c, p in known.items()], dealer, exchange
        )
    for owners in options:
        if any(known[c] != p for c, p in owners.items() if c in known):
            continue
        extra = {c: p for c, p in owners.items() if c not in known}
        if any(c[0] in voids[p] for c, p in extra.items()):
            continue
        free = [n - list(extra.values()).count(p) for p, n in enumerate(capacity)]
        if min(free) < 0:
            continue
        unknown = DECK - known.keys() - extra.keys()
        if all(
            sum(masks[c[0]] & ~subset == 0 for c in unknown)
            <= sum(n for p, n in enumerate(free) if (1 << p) & subset)
            for subset in range(16)
        ):
            return
    raise ValueError(
        "The declaration, known cards and void suits cannot form a legal deal"
    )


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
    plays = [*records, (seat, card)]
    opening = None
    if contract in ("Troel", "Troela"):
        if plays[0][0] != partner:
            raise ValueError("The Troel/Troela partner must open")
        declaration = (contract, declarer, partner)
        opening = plays[0][1]
    if exchange and contract != "Miserie":
        raise ValueError("Only closed Miserie allows a card exchange")
    if open_hands and contract != "Miserie op tafel":
        raise ValueError("Only open Miserie exposes hands")
    _check_position(
        hand,
        plays,
        dealer,
        turned_card,
        declaration,
        opening,
        open_hands,
        exchange,
        refused,
    )


def validate_open_hands(
    hand, dealer, turned_card, open_hands, declaration=None, *, partial=False
):
    _seats(*open_hands)
    if not partial and any(
        len(cards) != 13 or len(set(cards)) != 13 for cards in open_hands.values()
    ):
        raise ValueError("Expose all 13 distinct cards before trick one")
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
    destinations = exchange_owners(dealer, exchange)
    turned, requested, owner = exchange
    if (
        turned != turned_card
        or (requested in hand) != (owner == 0)
        or requested in dict(refused)
    ):
        raise ValueError(
            "Requested card conflicts with the original hand or previous refusal"
        )
    result = set(hand) - set(destinations)
    result.update(c for c, p in destinations.items() if p == 0)
    _check_position(result, [], dealer, turned_card, None, None, {}, exchange, refused)
    return result
