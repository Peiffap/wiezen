"""Exact Python sampling for incomplete deals and declared partnerships."""

import math
from functools import cache

from rules import DECK, SUITS, declaration_owners, ordinary_owners


def seat_id(seat):
    if type(seat) is not int or seat not in range(4):
        raise ValueError(f"Invalid seat {seat!r}")
    return seat


def card_set(cards):
    hand = set(cards)
    if len(hand) != len(cards) or not hand.issubset(DECK):
        raise ValueError("Invalid or duplicate card")
    return hand


def observed_voids(records):
    """Reject revokes only after a void has been established."""
    observed = {p: set() for p in range(4)}
    for index, (seat, card) in enumerate(records):
        if card[0] in observed[seat_id(seat)]:
            raise ValueError("Played a card after showing void in its suit")
        if index % 4 == 0:
            lead = card[0]
        elif card[0] != lead:
            observed[seat].add(lead)
    return observed


def _assignment_plan(known, records, voids, owners):
    """Count all compatible completions for one set of forced card owners."""
    assigned = {p: set(known.get(p, ())) for p in range(4)}
    seen = {card: p for p, card in records}
    for p, hand in assigned.items():
        for card in hand:
            if card in seen:
                raise ValueError("Known cards overlap another hand or played cards")
            seen[card] = p
    for card, p in owners.items():
        if card in seen:
            if seen[card] != p:
                return None
        else:
            assigned[p].add(card)
            seen[card] = p
    if any(card[0] in voids[p] for p, hand in assigned.items() for card in hand):
        return None
    caps = tuple(
        13 - len(assigned[p]) - sum(q == p for q, _ in records) for p in range(4)
    )
    if min(caps) < 0:
        return None
    players = tuple(p for p in range(4) if caps[p])
    restricted, free = [], []
    for card in sorted(DECK):
        if card in seen:
            continue
        options = [p for p in players if card[0] not in voids[p]]
        if len(options) == len(players):
            free.append(card)
        else:
            restricted.append((card, options))
    restricted.sort(key=lambda pair: len(pair[1]))

    def branches(i, needs):
        for p in restricted[i][1]:
            if needs[p]:
                new = needs[:p] + (needs[p] - 1,) + needs[p + 1 :]
                yield p, new, count(i + 1, new)

    @cache
    def count(i, needs):
        if i == len(restricted):
            # Distinct deals of the remaining unrestricted cards.
            return math.factorial(len(free)) // math.prod(map(math.factorial, needs))
        return sum(weight for _, _, weight in branches(i, needs))

    def draw(rng):
        hands = {p: hand.copy() for p, hand in assigned.items()}
        needs = caps
        for i, (card, _) in enumerate(restricted):
            ticket = rng.randrange(count(i, needs))
            for p, new, weight in branches(i, needs):
                if ticket < weight:
                    hands[p].add(card)
                    needs = new
                    break
                ticket -= weight
        rest = free.copy()
        rng.shuffle(rest)
        for p, n in enumerate(needs):
            hands[p].update(rest[:n])
            del rest[:n]
        return hands

    return count(0, caps), draw


def deal_sampler(
    known,
    played,
    records,
    voids,
    contract=None,
    declarer=None,
    partner=None,
    forced=None,
    *,
    declarations_complete=False,
    exchange=None,
    dealer=None,
):
    """Compile the constraints once, then draw independent uniform deals."""
    if card_set(played) != card_set([c for _, c in records]):
        raise ValueError("Played cards must match played_records")
    observed = observed_voids(records)
    for p, suits in voids.items():
        if not set(suits).issubset(SUITS):
            raise ValueError("Invalid void suit")
        observed[seat_id(p)].update(suits)
    known = {seat_id(p): card_set(hand) for p, hand in known.items()}
    plans = []
    if contract is not None:
        if exchange:
            raise ValueError("A Troel declaration precludes a closed Miserie exchange")
        options = declaration_owners(contract, declarer, partner, forced)
    elif declarations_complete or exchange:
        options = ordinary_owners(known, records, dealer, exchange)
    else:
        options = [{}]
    for owners in options:
        plan = _assignment_plan(known, records, observed, owners)
        if plan and plan[0]:
            plans.append(plan)
    total = sum(weight for weight, _ in plans)

    def sample(rng):
        if not plans:
            return None
        ticket = rng.randrange(total)
        for weight, draw in plans:
            if ticket < weight:
                return draw(rng)
            ticket -= weight
        raise AssertionError("Invalid deal weight")

    return sample


def sample_deal(known_hands, played, played_records, voids, rng):
    """Sample remaining cards given partial hands, played cards and current voids."""
    return deal_sampler(known_hands, played, played_records, voids)(rng)
