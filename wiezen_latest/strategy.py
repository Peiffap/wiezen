"""Lightweight Monte Carlo advice engine for the manual Wiezen tracker.

This is a baseline imperfect-information engine, not a solved game. It samples
hidden deals consistent with observed voids and uses a trick-aware rollout policy.
"""
from __future__ import annotations
import random
import math
from collections import defaultdict

SUITS = 'HCDS'
RANKS = ['2','3','4','5','6','7','8','9','10','J','Q','K','A']
RV = {r:i for i,r in enumerate(RANKS)}
DECK = [s+r for s in SUITS for r in RANKS]
# Precomputed lookup tables keep the hot card-comparison path allocation-free.
CARD_RANK = {card: RV[card[1:]] for card in DECK}
CARD_SUIT = {card: card[0] for card in DECK}


def legal_cards(hand, trick, trump):
    if not trick:
        return list(hand)
    lead = trick[0][1][0]
    follow = [c for c in hand if c[0] == lead]
    return follow or list(hand)


def _card_tier(card, lead, trump):
    suit = CARD_SUIT[card]
    return 2 if trump and suit == trump else 1 if suit == lead else 0


def _card_beats(card, incumbent, lead, trump):
    """Whether card beats incumbent in this trick, without building key tuples."""
    card_tier = _card_tier(card, lead, trump)
    incumbent_tier = _card_tier(incumbent, lead, trump)
    return (card_tier > incumbent_tier or
            (card_tier == incumbent_tier and CARD_RANK[card] > CARD_RANK[incumbent]))


def trick_winner(trick, trump):
    lead = CARD_SUIT[trick[0][1]]
    winner, winning_card = trick[0]
    winning_tier = _card_tier(winning_card, lead, trump)
    winning_rank = CARD_RANK[winning_card]
    for player, card in trick[1:]:
        tier = _card_tier(card, lead, trump)
        rank = CARD_RANK[card]
        if tier > winning_tier or (tier == winning_tier and rank > winning_rank):
            winner, winning_card = player, card
            winning_tier, winning_rank = tier, rank
    return winner


def sample_deal(known_hands, played, played_records, voids, rng):
    """known_hands maps seat->known remaining cards; voids maps seat->suits."""
    hands = {p:set(cs) for p,cs in known_hands.items()}
    unseen = set(DECK) - set(played)
    for cs in hands.values():
        unseen -= cs
    capacities = {p:13-sum(1 for who, _ in played_records if who == p) for p in range(4)}
    # The caller supplies own hand only; known cards are subtracted from capacity.
    for p in range(4):
        capacities[p] -= len(hands.get(p,set()))
    if any(v < 0 for v in capacities.values()) or sum(capacities.values()) != len(unseen):
        return None
    players = [p for p in range(4) if capacities[p] > 0]
    # Constrained randomized backtracking; most cases solve immediately.
    cards = list(unseen)
    rng.shuffle(cards)
    cards.sort(key=lambda c: sum(c[0] not in voids.get(p,set()) for p in players))
    assigned = {p:set(hands.get(p,set())) for p in range(4)}
    need = capacities.copy()
    def rec(idx):
        if idx == len(cards): return all(x == 0 for x in need.values())
        card = cards[idx]
        opts = [p for p in players if need[p] and card[0] not in voids.get(p,set())]
        rng.shuffle(opts)
        opts.sort(key=lambda p: need[p], reverse=True)
        for p in opts:
            assigned[p].add(card); need[p] -= 1
            # Feasibility: remaining cards must fit remaining slots.
            if rec(idx+1): return True
            need[p] += 1; assigned[p].remove(card)
        return False
    if not rec(0): return None
    return assigned



def _expected_tricks_from_hand(hand, trump):
    """Crude bidding-strength estimate, in tricks, for conditioning sampled deals.

    This is deliberately a soft model: Wiezen bidding is contextual and players
    differ. High-card points estimate side-suit winners; trump length adds a
    modest distribution premium.
    """
    hcp = sum({'A': 4, 'K': 3, 'Q': 2, 'J': 1}.get(c[1:], 0) for c in hand)
    expected = 3.25 + (hcp - 10.0) / 4.0
    if trump:
        trump_cards = [c for c in hand if c[0] == trump]
        expected += 0.35 * (len(trump_cards) - 3.25)
        # Trump honours are especially useful for controlling the hand.
        expected += 0.12 * sum(c[1:] in ('A', 'K', 'Q', 'J') for c in trump_cards)
    return max(0.25, min(10.5, expected))


def _sigmoid(x):
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def bidding_likelihood(deal, played_records, bids, trump):
    """Likelihood of the recorded Vraag/Meegaan/pass decisions for a deal.

    Rules of thumb are treated as noisy tendencies, not legality constraints:
    asking becomes likely around 5 expected tricks; joining around 3.
    """
    if not bids:
        return 1.0
    log_likelihood = 0.0
    played_by_seat = {p: [] for p in range(4)}
    for p, card in played_records:
        played_by_seat[p].append(card)
    for bid in bids:
        seat = bid.get('seat')
        action = bid.get('action')
        if seat not in range(4) or action not in ('Pass', 'Vraag', 'Meegaan'):
            continue
        original_hand = set(deal.get(seat, set())) | set(played_by_seat[seat])
        expected = _expected_tricks_from_hand(original_hand, trump)
        if action in ('Vraag', 'Pass'):
            p_ask = min(0.97, max(0.03, _sigmoid((expected - 5.0) / 0.8)))
            probability = p_ask if action == 'Vraag' else 1.0 - p_ask
        else:
            p_join = min(0.97, max(0.03, _sigmoid((expected - 3.0) / 0.7)))
            probability = p_join
        log_likelihood += math.log(probability)
    return math.exp(log_likelihood)


def _side_of(seat, declarer, partner, contract):
    if contract in ("Vraag + meegaan", "Troel", "Troela", "High-heart variant"):
        partner_seat = partner if partner is not None else (declarer + 2) % 4
        return 0 if seat in (declarer, partner_seat) else 1
    return 0 if seat == declarer else 1


def _policy_context(declarer, partner, contract):
    """Precompute per-seat partnership and contract flags once per rollout."""
    partnership = contract in ("Vraag + meegaan", "Troel", "Troela", "High-heart variant")
    partner_seat = partner if partner is not None else (declarer + 2) % 4
    sides = tuple(0 if p == declarer or (partnership and p == partner_seat) else 1
                  for p in range(4))
    return sides, contract in ("Miserie", "Miserie op tafel", "Piccolo")


def _choose_card(hand, trick, trump, rng, player=None, declarer=0, partner=None,
                 contract="Vraag + meegaan", target=8, policy_context=None):
    """Fast deterministic tactical policy used by every simulated player.

    This is an informed heuristic, not a perfect-information solver: a player
    uses only their own hand and the public trick. It recognises partner-safe
    tricks, spends the cheapest winning card when a trick must be taken, and
    leads high cards from long suits. Contract-specific restraint matters for
    Misere/Piccolo, where taking tricks can be harmful.
    """
    legal = legal_cards(hand, trick, trump)
    if len(legal) <= 1:
        return legal[0]

    if policy_context is None:
        policy_context = _policy_context(declarer, partner, contract)
    side_map, avoid_declarer = policy_context
    side = side_map[player] if player is not None else 0
    avoid_tricks = avoid_declarer and player == declarer

    if trick:
        lead_suit = CARD_SUIT[trick[0][1]]
        current_winner, winning_card = trick[0]
        winning_tier = _card_tier(winning_card, lead_suit, trump)
        winning_rank = CARD_RANK[winning_card]
        for trick_player, card in trick[1:]:
            tier = _card_tier(card, lead_suit, trump)
            rank = CARD_RANK[card]
            if tier > winning_tier or (tier == winning_tier and rank > winning_rank):
                current_winner, winning_card = trick_player, card
                winning_tier, winning_rank = tier, rank
        winner_side = side_map[current_winner]
        already_safe = winner_side == side
        if already_safe or (avoid_tricks and winner_side != side):
            return min(legal, key=lambda c: (c[0] == trump, CARD_RANK[c]))
        winning = [c for c in legal if _card_beats(c, winning_card, lead_suit, trump)]
        if winning:
            return min(winning, key=lambda c: (c[0] == trump, CARD_RANK[c]))
        return min(legal, key=lambda c: (c[0] == trump, CARD_RANK[c]))

    # Lead: prefer a high card likely to cash, with a modest preference for
    # long suits. In negative contracts, lead low to avoid creating winners.
    if avoid_tricks:
        return min(legal, key=lambda c: (CARD_RANK[c], c[0] == trump))
    suit_lengths = {s: sum(c[0] == s for c in hand) for s in SUITS}
    return max(legal, key=lambda c: (
        CARD_RANK[c] >= RV['A'] - 1,
        CARD_RANK[c],
        suit_lengths[c[0]],
        c[0] == trump,
    ))


def rollout(hands, first_leader, trump, rng, declarer=0, partner=None,
            contract="Vraag + meegaan", target=8):
    hands = {p: set(cs) for p, cs in hands.items()}
    won = [0] * 4
    leader = first_leader
    policy_context = _policy_context(declarer, partner, contract)
    while any(hands.values()):
        trick = []
        for offset in range(4):
            p = (leader + offset) % 4
            if not hands[p]:
                continue
            c = _choose_card(hands[p], trick, trump, rng, p, declarer,
                             partner, contract, target, policy_context)
            hands[p].remove(c)
            trick.append((p, c))
        if len(trick) == 4:
            leader = trick_winner(trick, trump)
            won[leader] += 1
    return won


def _simulate_candidate_to_end(deal, candidate, seat, trick, tricks_won, leader,
                              trump, rng, declarer, partner, contract, target):
    """Play the candidate, finish the current trick, then simulate every later trick.

    Returns total trick wins for the whole hand (including already completed
    tricks). This deliberately never scores a candidate from the current trick
    alone: its value is based on the terminal hand outcome.
    """
    sim = {p: set(cards) for p, cards in deal.items()}
    policy_context = _policy_context(declarer, partner, contract)
    if candidate not in sim[seat]:
        raise ValueError("Candidate card is not in the acting player's hand")
    sim[seat].remove(candidate)
    won = list(tricks_won)
    current = list(trick) + [(seat, candidate)]

    # Complete the current trick in clockwise order after the acting player.
    next_player = (seat + 1) % 4
    while len(current) < 4:
        p = next_player
        if sim[p]:
            card = _choose_card(sim[p], current, trump, rng, p, declarer,
                                partner, contract, target, policy_context)
            sim[p].remove(card)
            current.append((p, card))
        next_player = (next_player + 1) % 4
    winner = trick_winner(current, trump)
    won[winner] += 1
    leader_now = winner

    # Continue until every remaining card has been played.
    while any(sim.values()):
        current = []
        for offset in range(4):
            p = (leader_now + offset) % 4
            if not sim[p]:
                continue
            card = _choose_card(sim[p], current, trump, rng, p, declarer,
                                partner, contract, target, policy_context)
            sim[p].remove(card)
            current.append((p, card))
        if len(current) != 4:
            raise AssertionError("Unequal remaining hand sizes in simulated deal")
        winner = trick_winner(current, trump)
        won[winner] += 1
        leader_now = winner

    if any(sim.values()):
        raise AssertionError("Simulation ended before all cards were played")
    return won


def contract_utility(contract, target, side_tricks, declarer_tricks):
    # Relative utility for the declaring side; exact settlement is handled by app.py.
    if contract in ('Vraag + meegaan','Troel'):
        base = 8 if contract == 'Vraag + meegaan' else 8
        if contract == 'Vraag + meegaan':
            return (2 + side_tricks-base) if side_tricks >= base else -(2 + base-1-side_tricks)
        return (4 + 2*(side_tricks-8)) if side_tricks >= 8 else -(4 + 2*(7-side_tricks))
    if contract in ('Troela','High-heart variant'):
        return 4 if side_tricks >= 9 else -4
    if contract in ('Vraag alleen','Alleen'):
        return (2+side_tricks-5) if side_tricks>=5 else -(2+4-side_tricks)
    if contract == 'Piccolo': return 5 if declarer_tricks==1 else -5
    if contract == 'Miserie': return 5 if declarer_tricks==0 else -5
    if contract == 'Miserie op tafel': return 10 if declarer_tricks==0 else -10
    if contract == 'Abondance':
        pts={9:4,10:7,11:8,12:9,13:25}.get(target,4)
        return pts if side_tricks>=target else -pts
    if contract == 'Solo': return 25 if declarer_tricks==13 else -25
    if contract == 'Solo slim': return 30 if declarer_tricks==13 else -30
    return side_tricks-6


def recommend(hand, played, played_records, trick, tricks_won, seat, leader, trump, voids,
              contract='Vraag + meegaan', target=8, declarer=0, partner=None,
              samples=180, seed=None, bids=None, time_budget_seconds=9.0):
    """Monte Carlo recommendation with a wall-clock budget.

    `samples` is a minimum target; after reaching it, sampling continues until
    the time budget expires. Candidate cards share each sampled deal, reducing
    variance in comparisons. Every simulated seat uses the same tactical policy.
    """
    import time
    rng = random.Random(seed)
    started = time.perf_counter()
    deadline = started + max(0.1, float(time_budget_seconds))
    hand = set(hand)
    legal = legal_cards(hand, trick, trump)
    if not legal:
        return []
    known = {seat: hand}
    current_trick = list(trick)
    weighted_results = {c: [] for c in legal}
    accepted = 0
    attempts = 0
    max_attempts = max(1000, int(max(1.0, time_budget_seconds) * 10000))

    while attempts < max_attempts and (accepted < max(samples, 1) or time.perf_counter() < deadline):
        attempts += 1
        deal = sample_deal(known, played, played_records, voids, rng)
        if deal is None:
            continue
        weight = bidding_likelihood(deal, played_records, bids or [], trump)
        if weight <= 1e-12:
            continue
        accepted += 1
        # Common random numbers: all candidate actions are evaluated against
        # the same hidden deal. The tactical policy is deterministic, so this
        # gives a much cleaner action-to-action comparison.
        for candidate in legal:
            won = _simulate_candidate_to_end(
                deal, candidate, seat, current_trick, tricks_won, leader,
                trump, rng, declarer, partner, contract, target)
            if sum(won) != 13:
                raise AssertionError("Candidate evaluation must account for all 13 tricks")
            if partner is not None:
                side_tricks = won[declarer] + won[partner]
            elif contract in ('Vraag + meegaan', 'Troel', 'Troela', 'High-heart variant'):
                side_tricks = won[declarer] + won[(declarer + 2) % 4]
            else:
                side_tricks = won[declarer]
            value = contract_utility(contract, target, side_tricks, won[declarer])
            weighted_results[candidate].append((value, weight))
        # Avoid overshooting the budget by more than one deal's evaluation.
        if accepted >= max(samples, 1) and time.perf_counter() >= deadline:
            break

    elapsed = time.perf_counter() - started
    ranked = []
    for c, vals in weighted_results.items():
        if vals:
            total_weight = sum(w for _, w in vals)
            ranked.append({
                'card': c,
                'expected_value': sum(v*w for v, w in vals) / total_weight,
                'success_probability': sum(w for v, w in vals if v > 0) / total_weight,
                'samples': len(vals),
                'effective_samples': round(total_weight**2 / sum(w*w for _, w in vals), 1),
                'elapsed_seconds': round(elapsed, 2),
                'attempts': attempts,
            })
    return sorted(ranked, key=lambda x: x['expected_value'], reverse=True)

