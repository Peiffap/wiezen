"""Lightweight Monte Carlo advice engine for the manual Wiezen tracker.

This is a baseline imperfect-information engine, not a solved game. It samples
hidden deals consistent with observed voids and uses a trick-aware rollout policy.
"""
from __future__ import annotations
import random
import math
import time
from collections import defaultdict

try:
    from wiezen_core import _wiezen_core as _rust_core
except ImportError:  # Keep the source tree usable before the Rust extension is built.
    _rust_core = None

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
    # Stable suit-major order makes equal-key tie breaks identical to Rust's
    # Card index order, independent of Python's per-process set hash order.
    legal = sorted(legal_cards(hand, trick, trump), key=lambda c: SUITS.index(c[0]) * 13 + CARD_RANK[c])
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
        SUITS.index(c[0]),
    ))


def rollout(hands, first_leader, trump, rng, declarer=0, partner=None,
            contract="Vraag + meegaan", target=8):
    # One coarse-grained FFI call keeps Python out of the inner trick/card loop.
    # The Rust implementation validates the deal and uses typed cards, seats,
    # hands and tricks. Python remains the reference implementation/fallback.
    if _rust_core is not None:
        rust_hands = {int(p): sorted(cs) for p, cs in hands.items()}
        result = _rust_core.rollout_fast(
            rust_hands, int(first_leader), trump, int(declarer), partner, contract
        )
        return list(result)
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


def _canonical_contract(contract, target):
    """Normalize UI/display labels to the scoring contract without losing targets.

    Card recommendations receive the actual bid label (for example
    ``Abondance 9``), while bidding simulations use the family label
    ``Abondance`` plus a separate target. Both paths must score identically.
    """
    import re

    label = str(contract).strip()
    abundance = re.fullmatch(r"Abondance\s+(9|10|11|12|13)(?:\s*\([^)]*\))?", label, re.IGNORECASE)
    if abundance:
        return "Abondance", int(abundance.group(1))

    # Display labels in bidding advice may append the selected trump suit.
    label = re.sub(r"\s*\([^)]*\)\s*$", "", label).strip()
    aliases = {
        "vraag": "Vraag + meegaan", "meegaan": "Vraag + meegaan",
        "vraag + meegaan": "Vraag + meegaan", "vraag alleen": "Vraag alleen",
        "alleen": "Vraag alleen", "troel": "Troel", "troela": "Troela",
        "high-heart variant": "High-heart variant", "piccolo": "Piccolo",
        "miserie": "Miserie", "miserie op tafel": "Miserie op tafel",
        "open miserie": "Miserie op tafel", "solo": "Solo",
        "solo slim": "Solo slim", "abondance": "Abondance",
    }
    canonical = aliases.get(label.casefold())
    if canonical is None:
        raise ValueError(f"Unsupported Wiezen contract label: {contract!r}")
    return canonical, int(target)


def contract_utility(contract, target, side_tricks, declarer_tricks):
    """Per-opponent utility for the declaring side, shared by every AI path."""
    contract, target = _canonical_contract(contract, target)
    if _rust_core is not None and hasattr(_rust_core, "contract_utility_fast"):
        return int(_rust_core.contract_utility_fast(
            contract, int(target), int(side_tricks), int(declarer_tricks)
        ))
    if contract in ('Vraag + meegaan', 'Troel'):
        if contract == 'Vraag + meegaan':
            # Sweeping all 13 tricks doubles the normal partnership settlement.
            if side_tricks == 13:
                return 14
            return (2 + side_tricks - 8) if side_tricks >= 8 else -(2 + 7 - side_tricks)
        # Troel is doubled Vraag scoring; the all-tricks settlement is special.
        if side_tricks == 13:
            return 20
        return (4 + 2 * (side_tricks - 8)) if side_tricks >= 8 else -(4 + 2 * (7 - side_tricks))
    if contract in ('Troela', 'High-heart variant'):
        return 4 if side_tricks >= 9 else -4
    if contract == 'Vraag alleen':
        return (2 + side_tricks - 5) if side_tricks >= 5 else -(2 + 4 - side_tricks)
    if contract == 'Piccolo':
        return 5 if declarer_tricks == 1 else -5
    if contract == 'Miserie':
        return 7 if declarer_tricks == 0 else -7
    if contract == 'Miserie op tafel':
        return 14 if declarer_tricks == 0 else -14
    if contract == 'Abondance':
        points = {9: 4, 10: 7, 11: 8, 12: 9}.get(target)
        if points is None:
            raise ValueError(f"Unsupported Abondance target: {target}; expected 9–12")
        return points if side_tricks >= target else -points
    if contract == 'Solo':
        return 25 if declarer_tricks == 13 else -25
    if contract == 'Solo slim':
        return 30 if declarer_tricks == 13 else -30
    raise AssertionError(f"Unhandled canonical contract: {contract}")


def score_game(contract, target, tricks_won, declarer, partner=None):
    """Return the automatic zero-sum settlement for one completed game.

    contract_utility is expressed in points per opponent. In a solo contract,
    the declarer receives three times that amount and each opponent pays it.
    In a partnership contract, each teammate receives twice that amount and
    each opposing player pays twice that amount.
    """
    if _rust_core is not None and hasattr(_rust_core, "score_game_fast"):
        utility, changes = _rust_core.score_game_fast(
            str(contract), int(target), list(tricks_won), int(declarer), partner)
        normalized, resolved_target = _canonical_contract(contract, target)
        if normalized == "Vraag + meegaan" and partner is None:
            normalized, resolved_target = "Vraag alleen", 5
        elif normalized == "Vraag + meegaan":
            resolved_target = 8
        side_seats = {declarer} if partner is None else {declarer, partner}
        return {"contract": contract, "target": resolved_target, "declarer": declarer,
                "partner": partner, "side_tricks": sum(tricks_won[p] for p in side_seats),
                "declarer_tricks": tricks_won[declarer],
                "utility_per_opponent": int(utility), "score_changes": list(changes)}
    if len(tricks_won) != 4 or sum(tricks_won) != 13:
        raise ValueError("Scoring requires the final trick totals for all four players (13 tricks).")
    if declarer not in range(4) or (partner is not None and partner not in range(4)):
        raise ValueError("Invalid declarer or partner seat.")
    if partner == declarer:
        raise ValueError("The declarer cannot be their own partner.")

    normalized, resolved_target = _canonical_contract(contract, target)
    if normalized == "Vraag + meegaan" and partner is None:
        normalized, resolved_target = "Vraag alleen", 5
    elif normalized == "Vraag + meegaan":
        resolved_target = 8
    elif normalized == "Vraag alleen":
        resolved_target = 5

    side_seats = {declarer} if partner is None else {declarer, partner}
    side_tricks = sum(tricks_won[seat] for seat in side_seats)
    declarer_tricks = tricks_won[declarer]
    utility = contract_utility(normalized, resolved_target, side_tricks, declarer_tricks)

    if partner is None:
        changes = [(-utility) for _ in range(4)]
        changes[declarer] = 3 * utility
    else:
        changes = [(-2 * utility) for _ in range(4)]
        changes[declarer] = 2 * utility
        changes[partner] = 2 * utility

    if sum(changes) != 0:
        raise AssertionError("Wiezen settlement must be zero-sum.")
    return {
        "contract": contract,
        "target": resolved_target,
        "declarer": declarer,
        "partner": partner,
        "side_tricks": side_tricks,
        "declarer_tricks": declarer_tricks,
        "utility_per_opponent": utility,
        "score_changes": changes,
    }


def score_changes_from_legacy_record(game):
    """Recover a prior app version's manually entered per-opponent settlement."""
    delta = int(game["points_per_opponent"])
    declarer = int(game["declarer"])
    partner = game.get("partner")
    if partner is None:
        changes = [-delta] * 4
        changes[declarer] = 3 * delta
    else:
        partner = int(partner)
        changes = [-2 * delta] * 4
        changes[declarer] = 2 * delta
        changes[partner] = 2 * delta
    return changes


def cumulative_scores(history):
    """Rebuild leaderboard totals from the persistent game log.

    New records store exact score_changes. Older records are migrated from
    their former points_per_opponent field, or calculated from their final
    contract/trick totals when that field is absent.
    """
    totals = [0, 0, 0, 0]
    for game in history:
        try:
            if "score_changes" in game and len(game["score_changes"]) == 4:
                changes = [int(x) for x in game["score_changes"]]
            elif "points_per_opponent" in game:
                changes = score_changes_from_legacy_record(game)
            else:
                result = score_game(
                    game["contract"], game.get("target", 8), game["tricks_won"],
                    int(game["declarer"]), game.get("partner"))
                changes = result["score_changes"]
            if sum(changes) != 0:
                continue
            totals = [total + change for total, change in zip(totals, changes)]
        except (KeyError, TypeError, ValueError, IndexError):
            # Skip malformed/incomplete historical records rather than
            # corrupting the current leaderboard.
            continue
    return totals


def _recommend_with_rust_batches(hand, played, played_records, trick, tricks_won,
                                 seat, leader, trump, voids, contract, target,
                                 declarer, partner, samples, seed, bids,
                                 time_budget_seconds, dealer=None, turned_card=None):
    """Compatibility bridge for older native extensions.

    New builds use recommend_fast, which moves sampling, Bayesian weighting,
    rollouts, aggregation and elimination into one native call.
    """
    started = time.perf_counter()
    deadline = started + max(0.001, float(time_budget_seconds))
    legal = legal_cards(hand, trick, trump)
    if not legal:
        return []
    active = list(legal)
    values = {c: [] for c in legal}
    pruned = set()
    accepted = attempts = 0
    min_samples = max(1, int(samples))
    max_attempts = max(1000, int(max(1.0, time_budget_seconds) * 10000))
    void_payload = {int(p): sorted(suits) for p, suits in voids.items()}
    known_payload = {int(seat): sorted(hand)}
    if dealer is not None and turned_card and turned_card not in played:
        if int(dealer) == int(seat):
            if turned_card not in hand:
                raise ValueError("Unplayed turned-up card is missing from the dealer's hand")
        else:
            if turned_card in hand:
                raise ValueError("Turned-up card cannot be in a non-dealer's hand")
            known_payload[int(dealer)] = [turned_card]
    # Small budgets need small batches to avoid overshooting the decision
    # deadline; longer budgets amortize FFI overhead and use more Rayon work.
    batch_size = max(1, min(24, int(round(16 * max(0.05, time_budget_seconds)))))

    while attempts < max_attempts and (accepted < min_samples or time.perf_counter() < deadline):
        request_n = min(batch_size, max_attempts - attempts)
        batch = _rust_core.sample_deals_fast(
            known_payload, sorted(played), list(played_records), void_payload,
            request_n, int(seed or 0) + attempts * 104729,
        )
        attempts += len(batch)
        if not batch:
            # Inconsistent constraints should fail clearly, not spin for 9 s.
            if accepted == 0:
                raise ValueError("No hidden deals satisfy the known cards and void constraints")
            break
        valid_deals, weights = [], []
        for raw in batch:
            deal = {int(p): set(cards) for p, cards in raw.items()}
            weight = bidding_likelihood(deal, played_records, bids or [], trump)
            if weight > 1e-12:
                valid_deals.append(raw)
                weights.append(weight)
        if valid_deals:
            evaluated = _rust_core.evaluate_candidates_fast(
                valid_deals, active, int(seat), list(trick), list(tricks_won),
                int(leader), trump, int(declarer), partner, contract, int(target),
            )
            for deal_results, weight in zip(evaluated, weights):
                accepted += 1
                for candidate, won in zip(active, deal_results):
                    if sum(won) != 13:
                        raise AssertionError("Candidate evaluation must account for all 13 tricks")
                    if partner is not None:
                        side_tricks = won[declarer] + won[int(partner)]
                    elif contract in ('Vraag + meegaan', 'Troel', 'Troela', 'High-heart variant'):
                        side_tricks = won[declarer] + won[(declarer + 2) % 4]
                    else:
                        side_tricks = won[declarer]
                    values[candidate].append((contract_utility(contract, target, side_tricks, won[declarer]), weight))

        if accepted >= 120 and len(active) > 1:
            bounds = {}
            for card in active:
                vals = values[card]
                total_w = sum(w for _, w in vals)
                if total_w <= 0:
                    continue
                mean = sum(v * w for v, w in vals) / total_w
                variance = sum(w * (v - mean) ** 2 for v, w in vals) / total_w
                effective_n = total_w ** 2 / sum(w * w for _, w in vals)
                radius = 3.25 * math.sqrt(variance / max(1.0, effective_n))
                bounds[card] = (mean - radius, mean + radius)
            if bounds:
                best_lower = max(v[0] for v in bounds.values())
                survivors = [c for c in active if c not in bounds or bounds[c][1] >= best_lower]
                pruned.update(c for c in active if c not in survivors)
                active = survivors or active
        if accepted >= min_samples and time.perf_counter() >= deadline:
            break

    elapsed = time.perf_counter() - started
    ranked = []
    for card, vals in values.items():
        if not vals:
            continue
        total_w = sum(w for _, w in vals)
        ranked.append({
            'card': card,
            'expected_value': sum(v * w for v, w in vals) / total_w,
            'success_probability': sum(w for v, w in vals if v > 0) / total_w,
            'samples': len(vals),
            'effective_samples': round(total_w ** 2 / sum(w * w for _, w in vals), 1),
            'elapsed_seconds': round(elapsed, 2),
            'attempts': attempts,
            'pruned_early': card in pruned,
            'evaluated_samples': len(vals),
        })
    return sorted(ranked, key=lambda row: row['expected_value'], reverse=True)


def recommend(hand, played, played_records, trick, tricks_won, seat, leader, trump, voids,
              contract='Vraag + meegaan', target=8, declarer=0, partner=None,
              samples=180, seed=None, bids=None, time_budget_seconds=9.0,
              dealer=None, turned_card=None):
    """Monte Carlo recommendation with a wall-clock budget.

    `samples` is a minimum target; after reaching it, sampling continues until
    the time budget expires. Candidate cards share each sampled deal, reducing
    variance in comparisons. Every simulated seat uses the same tactical policy.
    """
    import time
    if _rust_core is not None and hasattr(_rust_core, "recommend_fast"):
        native = _rust_core.recommend_fast(
            sorted(set(hand)), sorted(set(played)), list(played_records), list(trick),
            list(tricks_won), int(seat), dealer, turned_card, int(leader), trump,
            {int(p): sorted(suits) for p, suits in voids.items()}, str(contract),
            int(target), int(declarer), partner,
            [(int(b.get("seat", 0)), str(b.get("action", "Pass"))) for b in (bids or [])],
            int(samples), int(seed or 0), max(1, int(float(time_budget_seconds)*1000)),
        )
        return [{"card": card, "expected_value": expected,
                 "success_probability": success, "samples": n,
                 "effective_samples": round(effective, 1),
                 "elapsed_seconds": round(elapsed, 4), "attempts": attempts,
                 "pruned_early": pruned, "evaluated_samples": n}
                for card, expected, success, n, effective, elapsed, attempts, pruned in native]
    if (_rust_core is not None and hasattr(_rust_core, "sample_deals_fast")
            and hasattr(_rust_core, "evaluate_candidates_fast")):
        return _recommend_with_rust_batches(
            set(hand), set(played), list(played_records), list(trick), list(tricks_won),
            seat, leader, trump, voids, contract, target, declarer, partner,
            samples, seed, bids, time_budget_seconds, dealer, turned_card,
        )
    rng = random.Random(seed)
    started = time.perf_counter()
    deadline = started + max(0.001, float(time_budget_seconds))
    hand = set(hand)
    legal = legal_cards(hand, trick, trump)
    if not legal:
        return []
    known = {seat: hand}
    if dealer is not None and turned_card and turned_card not in played:
        if int(dealer) == int(seat):
            if turned_card not in hand:
                raise ValueError("Unplayed turned-up card is missing from the dealer's hand")
        else:
            if turned_card in hand:
                raise ValueError("Turned-up card cannot be in a non-dealer's hand")
            known[int(dealer)] = {turned_card}
    current_trick = list(trick)
    weighted_results = {c: [] for c in legal}
    active_candidates = list(legal)
    accepted = 0
    attempts = 0
    pruned = []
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
        for candidate in active_candidates:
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

        # Conservative empirical pruning: only stop evaluating a card when its
        # upper confidence bound is clearly below another card's lower bound.
        # This never removes a legal move from the returned table; it only saves
        # future rollout work. A minimum of 120 paired deals avoids early noise.
        if accepted >= 120 and len(active_candidates) > 1:
            stats = {}
            for card in active_candidates:
                vals = weighted_results[card]
                total_w = sum(w for _, w in vals)
                mean = sum(v * w for v, w in vals) / total_w
                variance = sum(w * (v - mean) ** 2 for v, w in vals) / total_w
                effective_n = total_w ** 2 / sum(w * w for _, w in vals)
                radius = 3.25 * math.sqrt(variance / max(1.0, effective_n))
                stats[card] = (mean - radius, mean + radius)
            best_lower = max(bounds[0] for bounds in stats.values())
            survivors = [card for card in active_candidates if stats[card][1] >= best_lower]
            if survivors:
                removed = [card for card in active_candidates if card not in survivors]
                pruned.extend(removed)
                active_candidates = survivors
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
                'pruned_early': c in pruned,
                'evaluated_samples': len(vals),
            })
    return sorted(ranked, key=lambda x: x['expected_value'], reverse=True)



def bidding_advice(hand, trump=None, dealer=3, turned_card=None, samples=120,
                   time_budget=30.0, seed=20261226, min_samples=24,
                   batch_size=8, troel_overcall=False):
    """Adaptively compare legal contract families for a known 13-card hand.

    Vraag is evaluated only with the already-established turned-up trump; it
    never searches over trump suits. Abondance and Solo may choose a suit.
    Solo slim is included only when a turned-up card exists, and retains that
    card's suit and the dealer-left opening lead.

    Every candidate is evaluated on the same sampled hidden deal in a round.
    Successive elimination uses confidence intervals to stop spending time on
    contracts that are convincingly worse. The wall-clock budget is capped at
    30 seconds. This remains an approximate, information-limited rollout
    model and does not predict whether a partner will join Vraag.
    """
    hand = set(hand)
    if len(hand) != 13:
        raise ValueError("Bidding advice requires exactly 13 cards")
    if trump is None and turned_card is not None:
        trump = turned_card[0]
    if not troel_overcall and trump not in SUITS:
        raise ValueError("The turned-up trump suit must be known before evaluating Vraag")
    if turned_card is not None and turned_card not in DECK:
        raise ValueError("Invalid turned-up card")
    budget = min(30.0, max(0.1, float(time_budget)))
    min_n = max(8, int(min_samples))
    batch = max(1, int(batch_size))
    rng = random.Random(seed)
    unseen = list(set(DECK) - hand)

    # (display name, scoring contract, target, trump, opening leader)
    left_of_dealer = (dealer + 1) % 4
    candidates = [] if troel_overcall else [("Vraag alleen (turned-up trump)", "Vraag alleen", 5, trump, left_of_dealer)]
    if troel_overcall:
        candidates.append(("Miserie op tafel", "Miserie op tafel", 0, None, left_of_dealer))
    else:
        candidates += [("Miserie", "Miserie", 0, None, left_of_dealer),
                       ("Miserie op tafel", "Miserie op tafel", 0, None, left_of_dealer),
                       ("Piccolo", "Piccolo", 1, None, left_of_dealer)]
    for suit in SUITS:
        for target in ((11, 12) if troel_overcall else (9, 10, 11, 12)):
            candidates.append((f"Abondance {target} ({suit})", "Abondance", target, suit, 0))
        candidates.append((f"Solo ({suit})", "Solo", 13, suit, 0))
    if turned_card is not None:
        candidates.append((f"Solo slim ({trump}, turned-up)", "Solo slim", 13, trump, left_of_dealer))

    values = {c[0]: [] for c in candidates}
    tricks = {c[0]: [] for c in candidates}
    active = list(candidates)
    started = time.monotonic()
    deals = 0
    stopped_early = False

    def bounds(vals):
        n = len(vals)
        mean = sum(vals) / n
        if n < 2:
            return mean, float("inf"), mean
        variance = sum((x - mean) ** 2 for x in vals) / (n - 1)
        radius = 1.96 * math.sqrt(variance / n)
        return mean, mean - radius, mean + radius

    while active and time.monotonic() - started < budget:
        for _ in range(batch):
            if time.monotonic() - started >= budget:
                break
            cards = unseen[:]
            rng.shuffle(cards)
            deal = {0: set(hand), 1: set(cards[:13]), 2: set(cards[13:26]), 3: set(cards[26:39])}
            # Paired comparison: every active contract sees this exact deal.
            for name, contract, target, suit, leader in active:
                won = rollout(deal, leader, suit, rng, declarer=0, partner=None,
                              contract=contract, target=target)
                utility = contract_utility(contract, target, won[0], won[0])
                values[name].append(utility)
                tricks[name].append(won[0])
            deals += 1

        if deals >= min_n and len(active) > 1:
            stats = [(c, bounds(values[c[0]])) for c in active]
            best_lower = max(stat[1][1] for stat in stats)
            survivors = [c for c, (_, lower, upper) in stats
                         if upper >= best_lower or len(values[c[0]]) < min_n]
            if survivors and len(survivors) < len(active):
                active = survivors
            elif len(active) == 1:
                stopped_early = True
                break
        if len(active) == 1 and deals >= min_n:
            stopped_early = True
            break

    elapsed = time.monotonic() - started
    results = []
    for name, contract, target, suit, leader in candidates:
        vals = values[name]
        if not vals:
            continue
        mean, lower, upper = bounds(vals)
        results.append({
            "contract": name,
            "expected_value": mean,
            "confidence_lower": lower,
            "confidence_upper": upper,
            "success_probability": sum(v > 0 for v in vals) / len(vals),
            "expected_tricks": sum(tricks[name]) / len(tricks[name]),
            "samples": len(vals),
            "active_at_stop": name in {c[0] for c in active},
        })
    results.sort(key=lambda x: x["expected_value"], reverse=True)
    # Metadata is attached to each row so callers can persist/display the
    # results without changing the existing list-based app interface.
    for row in results:
        row["elapsed_seconds"] = elapsed
        row["sampled_deals"] = deals
        row["stopped_early"] = stopped_early
    return results


def second_chance_join_order(bid_order, bids):
    """Seats who passed and must get a second chance after the first Vraag."""
    askers = [b["seat"] for b in bids if b.get("action") == "Vraag"]
    if not askers:
        return []
    asker = askers[0]
    passed = {b["seat"] for b in bids if b.get("action") == "Pass"}
    clockwise = list(bid_order)
    start = clockwise.index(asker)
    rotated = clockwise[start + 1:] + clockwise[:start]
    return [seat for seat in rotated if seat in passed]


def analyse_recorded_game(game, time_budget_per_move=0.65, seed=20261226):
    """Reanalyse every decision by seat 0 from the recorded public history.

    Reconstructs the acting player's remaining hand, current trick, completed
    tricks and void information at each historical decision. Hidden hands are
    sampled from what was knowable at that moment; the final revealed deal is
    used only to validate/replay the hand, not leaked into the recommendation.
    """
    records = [(int(seat), card) for seat, card in game.get('played_records', [])]
    hand = set(game.get('hand', []))
    if len(hand) != 13 or len(records) != 52:
        raise ValueError('This game log lacks the original 13-card hand or complete 52-card play record.')
    contract = game.get('contract', 'Vraag + meegaan')
    declarer = int(game.get('declarer', 0))
    partner = game.get('partner')
    trump = game.get('trump')
    target = int(game.get('target', 8))
    opening_leader = game.get('opening_leader')
    leader = int(records[0][0] if opening_leader is None else opening_leader)
    remaining = set(hand)
    actual_hands = {p: set() for p in range(4)}
    for p, card in records:
        actual_hands[p].add(card)
    if actual_hands[0] != hand or any(len(actual_hands[p]) != 13 for p in range(4)):
        raise ValueError('Recorded cards do not reconstruct four complete 13-card hands.')
    played = set()
    prefix = []
    trick = []
    tricks_won = [0, 0, 0, 0]
    voids = {p: set() for p in range(4)}
    results = []
    for index, (seat, card) in enumerate(records):
        if seat == 0:
            legal = legal_cards(remaining, trick, trump)
            if card not in legal:
                raise ValueError(f'Logged move {index+1} ({card}) is illegal under the reconstructed position.')
            ranked = recommend(remaining, played, prefix, trick, tricks_won, 0, leader,
                trump, voids, contract=contract, target=target, declarer=declarer,
                partner=partner, samples=120, seed=seed + index, bids=game.get('bids', []),
                time_budget_seconds=time_budget_per_move)
            chosen = next((r for r in ranked if r['card'] == card), None)
            best = ranked[0] if ranked else None
            # Hindsight diagnostic: now that the game is over, the complete deal
            # is known. Evaluate each legal card against the actual remaining
            # hands, but keep each simulated player limited to their own cards.
            hindsight = []
            for alternative in legal:
                outcome = _simulate_candidate_to_end(actual_hands, alternative, 0,
                    trick, tricks_won, leader, trump, random.Random(seed + index),
                    declarer, partner, contract, target)
                if partner is not None:
                    side_tricks = outcome[declarer] + outcome[int(partner)]
                elif contract in ('Vraag + meegaan', 'Troel', 'Troela', 'High-heart variant'):
                    side_tricks = outcome[declarer] + outcome[(declarer + 2) % 4]
                else:
                    side_tricks = outcome[declarer]
                hindsight.append({'card': alternative,
                    'utility': contract_utility(contract, target, side_tricks, outcome[declarer]),
                    'tricks_won': outcome})
            hindsight.sort(key=lambda x: x['utility'], reverse=True)
            results.append({
                'record_index': index, 'trick_number': sum(tricks_won) + 1,
                'chosen_card': card, 'recommendations': ranked,
                'best_card': best['card'] if best else None,
                'chosen_expected_value': chosen['expected_value'] if chosen else None,
                'best_expected_value': best['expected_value'] if best else None,
                'regret_estimate': (best['expected_value'] - chosen['expected_value']) if best and chosen else None,
                'hindsight_ranking': hindsight,
            })
        if trick and card[0] != trick[0][1][0]:
            voids[seat].add(trick[0][1][0])
        if seat == 0:
            remaining.remove(card)
        actual_hands[seat].remove(card)
        played.add(card)
        prefix.append((seat, card))
        trick.append((seat, card))
        if len(trick) == 4:
            winner = trick_winner(trick, trump)
            tricks_won[winner] += 1
            leader = winner
            trick = []
    return results


def auction_tree_advice(hand, dealer=3, turned_card=None, bids=None,
                        phase="auction", bid_order=None, time_budget=30.0,
                        seed=20261226, batch_size=4, troel_overcall=False,
                        base_contract=None, base_declarer=None, base_partner=None):
    """Fast, sampled auction-continuation search for seat 0.

    This is a shallow stochastic auction tree: each sampled deal is reused for
    every root action, and opponents' future decisions are sampled from soft
    strength-based policies. Each terminal contract is then played out with
    the shared trick simulator and scored with the shared settlement engine.
    It deliberately favours throughput over a large explicit game tree.
    """
    hand = set(hand)
    if len(hand) != 13:
        raise ValueError("Auction analysis requires the original 13-card hand")
    bids = list(bids or [])
    phase = str(phase)
    turned_trump = turned_card[0] if turned_card else None
    for bid in bids:
        if bid.get("trump") == "Turned-up trump":
            bid["trump"] = turned_trump
    # Native path: one coarse-grained call performs deal sampling, opponent
    # bidding, auction continuation, trick rollouts, scoring and bandit
    # allocation entirely in Rust. Keep the Python implementation below as an
    # independently executable reference baseline for parity/tournaments.
    if _rust_core is not None and hasattr(_rust_core, "auction_tree_advice_fast"):
        order = list(bid_order) if bid_order is not None else [(dealer + i) % 4 for i in (1, 2, 3, 4)]
        native_bids = [(
            int(b.get("seat", 0)), str(b.get("action", "Pass")),
            None if b.get("joins") is None else int(b.get("joins")),
            None if b.get("trump") is None else str(turned_trump if b.get("trump") == "Turned-up trump" else b.get("trump")),
        ) for b in bids]
        native_started = time.perf_counter()
        native = _rust_core.auction_tree_advice_fast(
            sorted(hand), int(dealer), turned_card, native_bids, str(phase),
            order, max(50, int(float(time_budget) * 1000)), int(seed),
            bool(troel_overcall), base_contract,
            None if base_declarer is None else int(base_declarer),
            None if base_partner is None else int(base_partner),
        )
        elapsed = time.perf_counter() - native_started
        rows = [{"action": action, "trump": trump, "expected_score": expected,
                 "success_probability": success, "expected_tricks": tricks,
                 "samples": samples, "elapsed_seconds": elapsed}
                for action, trump, expected, success, tricks, samples in native]
        # The Rust result includes the sample count; elapsed time is measured
        # around the native call and attached uniformly for the UI.
        return rows
    if bid_order is None:
        bid_order = [(dealer + i) % 4 for i in (1, 2, 3, 4)]
    bid_order = list(bid_order)
    asker = next((b["seat"] for b in bids if b.get("action") == "Vraag"), None)
    already_joined = any(b.get("action") == "Meegaan" for b in bids)
    priority = {"Vraag": 1, "Meegaan": 1, "Piccolo": 2, "Abondance 9": 3,
                "Abondance 10": 4, "Miserie": 5, "Abondance 11": 6,
                "Abondance 12": 7, "Troel": 8, "Troela": 8,
                "Miserie op tafel": 9, "Solo": 10, "Abondance 13": 10,
                "Solo slim": 11}
    highest = max(8, max((priority.get(b.get("action"), 0) for b in bids), default=0)) if troel_overcall else max((priority.get(b.get("action"), 0) for b in bids), default=0)
    roots = [{"action": "Pass"}]
    if phase == "join_round":
        if asker is None:
            raise ValueError("Join analysis requires a recorded Vraag")
        if not already_joined:
            roots.append({"action": "Meegaan", "joins": asker})
    else:
        if asker is not None and not already_joined and not troel_overcall:
            roots.append({"action": "Meegaan", "joins": asker})
        if not troel_overcall and asker is None and highest < 1:
            roots.append({"action": "Vraag"})
        candidates = (["Miserie op tafel", "Solo", "Abondance 13"]
                      if troel_overcall else
                      ["Piccolo", "Abondance 9", "Abondance 10", "Miserie",
                       "Abondance 11", "Abondance 12", "Miserie op tafel", "Solo", "Abondance 13"])
        for action in candidates:
            if priority.get(action, 0) <= highest:
                continue
            if action.startswith("Abondance") or action == "Solo":
                for suit in SUITS:
                    target = {"Abondance 9":9,"Abondance 10":10,"Abondance 11":11,
                              "Abondance 12":12,"Abondance 13":13}.get(action)
                    roots.append({"action": action, "trump": suit, **({"target":target} if target else {})})
            else:
                roots.append({"action": action})
        if turned_trump and highest < priority["Solo slim"]:
            roots.append({"action": "Solo slim", "trump": turned_trump})

    # Cache the static candidate contract details and prune obviously implausible
    # bids for this hand before entering the expensive Monte Carlo loop.
    strength = _expected_tricks_from_hand(hand, turned_trump)
    filtered = []
    for root in roots:
        a = root["action"]
        if a == "Abondance 12" and strength < 7.0: continue
        if a == "Abondance 11" and strength < 6.0: continue
        if a == "Abondance 10" and strength < 5.0: continue
        if a == "Solo slim" and strength < 8.0: continue
        filtered.append(root)
    roots = filtered

    known_auction = {0: set(hand)}
    if turned_card:
        if dealer == 0:
            if turned_card not in hand:
                raise ValueError("Turned-up card must be in the dealer's hand")
        else:
            if turned_card in hand:
                raise ValueError("Turned-up card cannot be in a non-dealer's hand")
            known_auction[int(dealer)] = {turned_card}
    unseen = list(set(DECK) - set().union(*known_auction.values()))
    rng = random.Random(seed)
    started = time.perf_counter()
    budget = min(30.0, max(0.1, float(time_budget)))
    deadline = started + budget
    totals = {i: 0.0 for i in range(len(roots))}
    wins = {i: 0 for i in range(len(roots))}
    trick_totals = {i: 0.0 for i in range(len(roots))}
    n = 0

    def opponent_choice(seat, deal, auction, trump):
        original = deal[seat]
        exp = _expected_tricks_from_hand(original, trump)
        priority = {"Piccolo":2,"Abondance 9":3,"Abondance 10":4,"Miserie":5,
                    "Abondance 11":6,"Abondance 12":7,"Miserie op tafel":9,
                    "Solo":10,"Abondance 13":10,"Solo slim":11}
        existing = [b for b in auction if b.get("action") in priority]
        if existing:
            best = max(priority[b["action"]] for b in existing)
            if best < 10 and exp >= 8.6 and rng.random() < min(.9, _sigmoid((exp-8.7)/.65)):
                return "Solo"
            if best == 10 and turned_trump and exp >= 9.5 and rng.random() < min(.8, _sigmoid((exp-9.5)/.55)):
                return "Solo slim"
            return "Pass"
        if troel_overcall:
            if exp >= 8.6 and rng.random() < min(.9, _sigmoid((exp-8.7)/.65)):
                return "Solo"
            return "Pass"
        asker = next((b["seat"] for b in auction if b["action"] == "Vraag"), None)
        if asker is not None:
            p = min(.94, max(.06, _sigmoid((exp - 3.0) / .85)))
            return "Meegaan" if rng.random() < p else "Pass"
        p = min(.92, max(.04, _sigmoid((exp - 5.0) / .95)))
        return "Vraag" if rng.random() < p else "Pass"

    def terminal_scenario(deal, auction, root):
        """Resolve an auction leaf into a typed simulation request."""
        priority = {"Piccolo":2,"Abondance 9":3,"Abondance 10":4,"Miserie":5,
                    "Abondance 11":6,"Abondance 12":7,"Miserie op tafel":9,
                    "Solo":10,"Abondance 13":10,"Solo slim":11}
        specials = [b for b in auction if b.get("action") in priority]
        if specials:
            winner = max(specials, key=lambda b: (priority[b["action"]], -auction.index(b)))
            declarer, partner, action = int(winner["seat"]), None, winner["action"]
            trump = winner.get("trump")
            target = int(action.split()[1]) if action.startswith("Abondance") else (1 if action == "Piccolo" else 13 if action in ("Solo", "Solo slim") else 0)
            if action == "Solo" and trump is None:
                trump = max(SUITS, key=lambda suit: sum(c[0] == suit for c in deal[declarer]))
            if action == "Abondance 13":
                action = "Solo slim" if turned_trump and trump == turned_trump else "Solo"
                target = 13
            if action == "Solo slim":
                trump = turned_trump
                leader = (dealer + 1) % 4
            elif action in ("Miserie", "Miserie op tafel", "Piccolo"):
                trump = None
                leader = (dealer + 1) % 4
            else:
                leader = declarer
            contract = action
        else:
            asker = next((b["seat"] for b in auction if b["action"] == "Vraag"), None)
            joiner = next((b["seat"] for b in auction if b["action"] == "Meegaan"), None)
            if asker is not None:
                declarer, partner = asker, joiner
                contract = "Vraag + meegaan" if partner is not None else "Vraag alleen"
                target, trump, leader = (8 if partner is not None else 5), turned_trump, (dealer + 1) % 4
            elif troel_overcall and base_contract in ("Troel", "Troela") and base_declarer is not None and base_partner is not None:
                declarer, partner, contract = int(base_declarer), int(base_partner), base_contract
                target = 8 if contract == "Troel" else 9
                if contract == "Troel":
                    forced = next(c for c in deal[partner] if c[1:] == "A")
                else:
                    forced = max((c for c in deal[partner] if c[0] == "H"), key=lambda c: RV[c[1:]])
                trump, leader = forced[0], partner
            else:
                return None
        return (int(declarer), None if partner is None else int(partner),
                str(contract), int(target), trump, int(leader))

    def scenario_score(scenario, won):
        declarer, partner, contract, target, _trump, _leader = scenario
        result = score_game(contract, target, won, declarer, partner)
        return float(result["score_changes"][0]), won[0]

    # Fixed auction decisions are replayed; root action is inserted at seat 0.
    # Hidden deals are generated in Rust batches when the extension is present.
    while time.perf_counter() < deadline:
        request_n = max(1, min(16, int(batch_size)))
        if _rust_core is not None and hasattr(_rust_core, "sample_deals_fast"):
            raw_batch = _rust_core.sample_deals_fast(
                {p: sorted(cards) for p, cards in known_auction.items()}, [], [], {}, request_n, int(seed) + n * 104729
            )
            deal_batch = [{int(p): set(cs) for p, cs in raw.items()} for raw in raw_batch]
        else:
            deal_batch = []
            for _ in range(request_n):
                sampled = sample_deal(known_auction, set(), [], {p:set() for p in range(4)}, rng)
                if sampled is not None:
                    deal_batch.append(sampled)
        if not deal_batch:
            break
        for deal in deal_batch:
            pending = []
            for i, root in enumerate(roots):
                auction = [dict(b) for b in bids]
                auction.append({"seat": 0, **root})
                for seat in bid_order:
                    if seat == 0 or any(b.get("seat") == seat for b in auction):
                        continue
                    if phase == "join_round" and not any(b.get("action") == "Vraag" for b in auction):
                        break
                    action = opponent_choice(seat, deal, auction, turned_trump)
                    entry = {"seat": seat, "action": action}
                    if action == "Solo":
                        entry["trump"] = max(SUITS, key=lambda suit: sum(c[0] == suit for c in deal[seat]))
                    auction.append(entry)
                asker = next((b["seat"] for b in auction if b["action"] == "Vraag"), None)
                joiner = next((b["seat"] for b in auction if b["action"] == "Meegaan"), None)
                if asker is not None and joiner is None:
                    for seat in bid_order:
                        if seat in (asker, 0) or any(b.get("seat") == seat and b.get("action") == "Meegaan" for b in auction):
                            continue
                        exp = _expected_tricks_from_hand(deal[seat], turned_trump)
                        if rng.random() < min(.85, max(.03, _sigmoid((exp - 3.0) / .8))):
                            auction.append({"seat": seat, "action": "Meegaan", "joins": asker})
                            break
                scenario = terminal_scenario(deal, auction, root)
                if scenario is None:
                    totals[i] += 0.0
                    trick_totals[i] += 0.0
                else:
                    pending.append((i, scenario))

            if pending and _rust_core is not None and hasattr(_rust_core, "rollouts_for_deal_fast"):
                wins_batch = _rust_core.rollouts_for_deal_fast(
                    {p: sorted(cards) for p, cards in deal.items()},
                    [scenario[5] for _, scenario in pending],
                    [scenario[4] for _, scenario in pending],
                    [scenario[0] for _, scenario in pending],
                    [scenario[1] for _, scenario in pending],
                    [scenario[2] for _, scenario in pending],
                )
            else:
                wins_batch = [rollout(deal, scenario[5], scenario[4], rng,
                                      declarer=scenario[0], partner=scenario[1],
                                      contract=scenario[2], target=scenario[3])
                              for _, scenario in pending]
            for (i, scenario), won in zip(pending, wins_batch):
                val, tricks0 = scenario_score(scenario, won)
                totals[i] += val
                wins[i] += int(val > 0)
                trick_totals[i] += tricks0
            n += 1
            if time.perf_counter() >= deadline:
                break
        if time.perf_counter() >= deadline:
            break

    elapsed = time.perf_counter() - started
    results = []
    for i, root in enumerate(roots):
        if n == 0: continue
        mean = totals[i] / n
        variance = max(0.0, (trick_totals[i] / n))
        results.append({"action": root["action"], "trump": root.get("trump"),
                        "expected_score": mean, "success_probability": wins[i] / n,
                        "expected_tricks": variance, "samples": n,
                        "elapsed_seconds": elapsed})
    return sorted(results, key=lambda x: x["expected_score"], reverse=True)
