"""Lightweight Monte Carlo advice engine for the manual Wiezen tracker.

The Rust engine searches private continuations on sampled legal deals.
The deterministic Python policy is retained for comparison experiments.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

import rules
from deal_sampling import card_set as _cards
from deal_sampling import deal_sampler as _deal_sampler
from deal_sampling import observed_voids as _observed_voids
from deal_sampling import sample_deal as sample_deal
from deal_sampling import seat_id as _seat

_BUILD_INSTRUCTIONS = (
    "Wiezen requires the current Rust engine for simulations. "
    "Run `uv sync --locked --reinstall-package wiezen-assistant` "
    "in the project root and restart the app."
)
_NATIVE_API_VERSION = 6
# Only duplicate tournaments select the previous Rust player.
_previous_policy = False
try:
    from wiezen_core import _wiezen_core as _rust_core
except ImportError as exc:
    raise RuntimeError(_BUILD_INSTRUCTIONS) from exc

SUITS = rules.SUITS
RANKS = list(rules.RANKS)
RV = {r: i for i, r in enumerate(RANKS)}
DECK = [s + r for s in SUITS for r in RANKS]
# Precomputed lookup tables keep the hot card-comparison path allocation-free.
CARD_RANK = {card: RV[card[1:]] for card in DECK}
CARD_SUIT = {card: card[0] for card in DECK}


def require_native():
    """Require the production engine before launching an interactive simulation."""
    required = (
        "auction_outcomes_fast",
        "recommend_fast",
        "evaluate_candidates_fast",
        "rollout_fast",
        "score_game_fast",
    )
    if getattr(_rust_core, "API_VERSION", None) != _NATIVE_API_VERSION or any(
        not callable(getattr(_rust_core, name, None)) for name in required
    ):
        raise RuntimeError(_BUILD_INSTRUCTIONS)
    return _rust_core


def legal_cards(hand, trick, trump):
    """Follow suit when possible. Trump affects trick strength only."""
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
    return card_tier > incumbent_tier or (
        card_tier == incumbent_tier and CARD_RANK[card] > CARD_RANK[incumbent]
    )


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


def _expected_tricks_from_hand(hand, trump):
    """Crude bidding-strength estimate, in tricks, for conditioning sampled deals.

    This is deliberately a soft model: Wiezen bidding is contextual and players
    differ. High-card points estimate side-suit winners; trump length adds a
    modest distribution premium.
    """
    hcp = sum({"A": 4, "K": 3, "Q": 2, "J": 1}.get(c[1:], 0) for c in hand)
    expected = 3.25 + (hcp - 10.0) / 4.0
    if trump:
        trump_cards = [c for c in hand if c[0] == trump]
        expected += 0.35 * (len(trump_cards) - 3.25)
        # Trump honours are especially useful for controlling the hand.
        expected += 0.12 * sum(c[1:] in ("A", "K", "Q", "J") for c in trump_cards)
    return max(0.25, min(10.5, expected))


def _sigmoid(x):
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


_AVOID_THRESHOLDS = {"Piccolo": 1, "Miserie": 0, "Miserie op tafel": -1}


def bidding_likelihood(
    deal, played_records, bids, trump, dealer=None, exchange=None, base_contract=None
):
    """Weight observed actions by each bidder's pre-exchange hand strength."""
    if not bids:
        return 1.0
    original = {p: set(deal[p]) for p in range(4)}
    for p, card in played_records:
        original[p].add(card)
    if exchange:
        turned, requested, owner = exchange
        original[dealer].remove(requested)
        original[dealer].add(turned)
        original[owner].remove(turned)
        original[owner].add(requested)
    log_likelihood = 0.0
    standing = base_contract
    for bid in bids:
        seat = bid.get("seat")
        action = bid.get("action")
        if seat not in range(4):
            continue
        # Passing after displacement says nothing about willingness to ask.
        if action == "Pass" and standing not in (None, "Vraag"):
            continue
        floor = 0.03
        if action in _AVOID_THRESHOLDS:
            expected = _expected_tricks_from_hand(original[seat], None)
            probability = _sigmoid((_AVOID_THRESHOLDS[action] - expected) / 0.65)
        elif action in ("Pass", "Vraag", "Meegaan"):
            expected = _expected_tricks_from_hand(original[seat], trump)
            joining = action == "Meegaan" or standing == "Vraag"
            probability = (
                _sigmoid((expected - 3.0) / 0.7)
                if joining
                else _sigmoid((expected - 5.0) / 0.8)
            )
            if action == "Pass":
                probability = 1 - probability
        elif action in _TARGETS and (
            action.startswith("Abondance") or action in ("Solo", "Solo slim")
        ):
            suit = trump if action == "Solo slim" else bid.get("trump")
            expected = _expected_tricks_from_hand(original[seat], suit)
            probability = _sigmoid((expected - _TARGETS[action]) / 0.8)
            # Keep long-suit evidence for rare high bids above the noise floor.
            floor = 0.0001
        else:
            continue
        if action != "Pass":
            standing = action
        log_likelihood += math.log(min(1 - floor, max(floor, probability)))
    return math.exp(log_likelihood)


def _policy_context(declarer, partner, contract, miserie_players=None):
    """Precompute per-seat partnership and contract flags once per rollout."""
    if miserie_players:
        # Each declarer plays independently. The bystanders have a shared goal.
        return tuple(
            p if p in miserie_players else 4 for p in range(4)
        ), miserie_players
    sides = tuple(int(p not in (declarer, partner)) for p in range(4))
    avoid = (
        (declarer,) if contract in ("Miserie", "Miserie op tafel", "Piccolo") else ()
    )
    return sides, avoid


def _choose_card(
    hand,
    trick,
    trump,
    player,
    declarer=0,
    partner=None,
    contract="Vraag + meegaan",
    policy_context=None,
    tricks_taken=0,
):
    """Fast deterministic tactical policy used by every simulated player.

    This is an informed heuristic, not a perfect-information solver: a player
    uses only their own hand and the public trick. It recognises partner-safe
    tricks, spends the cheapest winning card when a trick must be taken, and
    leads high cards from long suits. Contract-specific restraint matters for
    Misere/Piccolo, where taking tricks can be harmful.
    """
    # Stable suit-major order makes equal-key tie breaks identical to Rust's
    # Card index order, independent of Python's per-process set hash order.
    legal = sorted(
        legal_cards(hand, trick, trump),
        key=lambda c: SUITS.index(c[0]) * 13 + CARD_RANK[c],
    )
    if len(legal) <= 1:
        return legal[0]

    if policy_context is None:
        policy_context = _policy_context(declarer, partner, contract)
    side_map, avoid = policy_context
    side = side_map[player]
    avoid_tricks = player in avoid and (contract != "Piccolo" or tricks_taken > 0)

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
    return max(
        legal,
        key=lambda c: (
            CARD_RANK[c] >= RV["A"] - 1,
            CARD_RANK[c],
            suit_lengths[c[0]],
            c[0] == trump,
            SUITS.index(c[0]),
        ),
    )


def _open_miserie_card(hand, player, trick, public, won):
    """Tournament reference for the Rust policy, given only visible cards."""
    legal = sorted(legal_cards(hand, trick, None), key=DECK.index)
    if len(legal) == 1:
        return legal[0]
    avoiding = player in public and not won[player]
    targets = {p for p in public if p != player and not won[p]}
    high = -1
    if trick:
        lead = trick[0][1][0]
        winner, card = max(
            ((p, c) for p, c in trick if c[0] == lead),
            key=lambda play: CARD_RANK[play[1]],
        )
        high = CARD_RANK[card]
        ducks = [c for c in legal if c[0] != lead or CARD_RANK[c] < high]
        if ducks and (avoiding or winner in targets or ducks[0][0] != lead):
            return max(ducks, key=CARD_RANK.get)

    # Attack a suit that forces an unplayed declarer above the current winner.
    floors = {}
    for p in targets - {seat for seat, _ in trick}:
        for suit in SUITS:
            ranks = [CARD_RANK[c] for c in public[p] if c[0] == suit]
            if ranks:
                floors[suit] = max(floors.get(suit, -1), min(ranks))
    pressure = [c for c in legal if floors.get(c[0], -1) > max(high, CARD_RANK[c])]
    if pressure:
        return max(pressure, key=lambda c: (floors[c[0]], -CARD_RANK[c]))
    if not avoiding and not trick:
        legal = [c for c in legal if c[0] in floors] or legal
    return min(legal, key=CARD_RANK.get)


def _policy_card(
    hands, player, trick, trump, declarer, partner, contract, context, won
):
    if contract == "Miserie op tafel":
        public = {p: hands[p] for p in context[1]}
        return _open_miserie_card(hands[player], player, trick, public, won)
    return _choose_card(
        hands[player],
        trick,
        trump,
        player,
        declarer,
        partner,
        contract,
        context,
        won[player],
    )


def rollout(
    hands,
    first_leader,
    trump,
    rng=None,
    declarer=0,
    partner=None,
    contract=None,
    target=None,
    miserie_players=None,
):
    """Play a complete deal. The deterministic policy accepts rng for API compatibility."""
    if contract is None:
        contract = "Vraag alleen" if partner is None else "Vraag + meegaan"
    if target is None:
        target = rules.TARGETS.get(contract)
    contract, target = _validate_contract(contract, target, declarer, partner)
    multi = _multi_declarers(contract, declarer, miserie_players)
    _validate_trump(contract, trump)
    _seat(first_leader)
    hands = {_seat(p): _cards(cs) for p, cs in hands.items()}
    if (
        len(hands) != 4
        or any(len(cs) != 13 for cs in hands.values())
        or set.union(*hands.values()) != set(DECK)
    ):
        raise ValueError("A rollout requires four disjoint hands of 13 cards")
    forced = None
    if contract in ("Troel", "Troela"):
        forced = rules.forced_card(hands, contract, declarer, partner)
        if first_leader != partner or forced[0] != trump:
            raise ValueError("Forced opening requires the partner and matching trump")
    if _rust_core is not None:
        rust_hands = {int(p): sorted(cs) for p, cs in hands.items()}
        result = _rust_core.rollout_fast(
            rust_hands,
            first_leader,
            trump,
            declarer,
            partner,
            contract,
            list(multi) or None,
        )
        return list(result)
    candidate = forced or _policy_card(
        hands,
        first_leader,
        [],
        trump,
        declarer,
        partner,
        contract,
        _policy_context(declarer, partner, contract, multi),
        [0] * 4,
    )
    return _simulate_candidate_to_end(
        hands,
        candidate,
        first_leader,
        [],
        [0] * 4,
        first_leader,
        trump,
        declarer,
        partner,
        contract,
        multi,
    )


def _simulate_candidate_to_end(
    deal,
    candidate,
    seat,
    trick,
    tricks_won,
    leader,
    trump,
    declarer,
    partner,
    contract,
    miserie_players=None,
):
    """Play the candidate, finish the current trick, then simulate every later trick.

    Returns total trick wins for the whole hand (including already completed
    tricks). This deliberately never scores a candidate from the current trick
    alone: its value is based on the terminal hand outcome.
    """
    sim = {p: set(cards) for p, cards in deal.items()}
    policy_context = _policy_context(declarer, partner, contract, miserie_players)
    if (
        len(trick) >= 4
        or seat != (leader + len(trick)) % 4
        or candidate not in legal_cards(sim[seat], trick, trump)
    ):
        raise ValueError(
            "Candidate violates turn order, ownership or follow-suit rules"
        )
    if not trick and not sum(tricks_won) and contract in ("Troel", "Troela"):
        if (
            seat != partner
            or candidate != rules.forced_card(sim, contract, declarer, partner)
            or trump != candidate[0]
        ):
            raise ValueError("Invalid forced opening card")
    sim[seat].remove(candidate)
    won = list(tricks_won)
    current = list(trick) + [(seat, candidate)]

    # Complete the current trick in clockwise order after the acting player.
    for offset in range(1, 5 - len(current)):
        p = (seat + offset) % 4
        if not sim[p]:
            raise ValueError("Incomplete hands for current trick")
        card = _policy_card(
            sim, p, current, trump, declarer, partner, contract, policy_context, won
        )
        sim[p].remove(card)
        current.append((p, card))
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
            card = _policy_card(
                sim, p, current, trump, declarer, partner, contract, policy_context, won
            )
            sim[p].remove(card)
            current.append((p, card))
        if len(current) != 4:
            raise AssertionError("Unequal remaining hand sizes in simulated deal")
        winner = trick_winner(current, trump)
        won[winner] += 1
        leader_now = winner

    return won


_TARGETS = rules.TARGETS
_PARTNERSHIPS = {"Vraag + meegaan", "Troel", "Troela"}
_INDIVIDUAL_STAKES = {"Piccolo": 5, "Miserie": 7, "Miserie op tafel": 14}


def _validate_contract(contract, target, declarer, partner):
    if str(contract).strip().casefold() == "vraag" and partner is None:
        contract = "Vraag alleen"
    normalized, target = _canonical_contract(contract, target)
    if partner is not None and _seat(partner) == _seat(declarer):
        raise ValueError("The declarer cannot be their own partner")
    _seat(declarer)
    if (partner is not None) != (normalized in _PARTNERSHIPS):
        raise ValueError(f"Partner presence is inconsistent with {normalized}")
    return normalized, target


def _validate_trump(contract, trump):
    if contract == "Solo" and trump is None:
        return
    if contract in _INDIVIDUAL_STAKES:
        if trump is not None:
            raise ValueError(f"{contract} has no trump")
    elif trump not in tuple(SUITS) or (contract == "Troela" and trump != "H"):
        raise ValueError(f"Invalid trump for {contract}")


def _canonical_contract(contract, target):
    """Normalize UI/display labels to the scoring contract without losing targets.

    Card recommendations receive the actual bid label (for example
    ``Abondance 9``), while bidding simulations use the family label
    ``Abondance`` plus a separate target. Both paths must score identically.
    """
    import re

    label = str(contract).strip()
    abundance = re.fullmatch(
        r"Abondance\s+(9|10|11|12)(?:\s*\([^)]*\))?", label, re.IGNORECASE
    )
    if type(target) is not int:
        raise ValueError("Contract target must be an integer")
    if abundance:
        if int(abundance.group(1)) != target:
            raise ValueError("Abondance target disagrees with bid label")
        label = "Abondance"

    # Display labels in bidding advice may append the selected trump suit.
    label = re.sub(r"\s*\([^)]*\)\s*$", "", label).strip()
    aliases = {
        "vraag": "Vraag + meegaan",
        "meegaan": "Vraag + meegaan",
        "vraag + meegaan": "Vraag + meegaan",
        "vraag alleen": "Vraag alleen",
        "alleen": "Vraag alleen",
        "troel": "Troel",
        "troela": "Troela",
        "high-heart variant": "Troela",
        "piccolo": "Piccolo",
        "miserie": "Miserie",
        "miserie op tafel": "Miserie op tafel",
        "open miserie": "Miserie op tafel",
        "solo": "Solo",
        "solo slim": "Solo slim",
        "abondance": "Abondance",
    }
    canonical = aliases.get(label.casefold())
    if canonical is None:
        raise ValueError(f"Unsupported Wiezen contract label: {contract!r}")
    if canonical == "Abondance":
        if target not in range(9, 13):
            raise ValueError(f"Unsupported Abondance target {target}, expected 9–12")
    elif target != _TARGETS[canonical]:
        raise ValueError(f"Invalid target {target} for {canonical}")
    return canonical, target


def contract_utility(contract, target, side_tricks, declarer_tricks):
    """Per-opponent utility for the declaring side, shared by every AI path."""
    contract, target = _canonical_contract(contract, target)
    if (
        type(side_tricks) is not int
        or type(declarer_tricks) is not int
        or not 0 <= declarer_tricks <= side_tricks <= 13
        or (contract not in _PARTNERSHIPS and side_tricks != declarer_tricks)
    ):
        raise ValueError("Invalid side and declarer trick totals")
    if getattr(_rust_core, "API_VERSION", None) == _NATIVE_API_VERSION:
        return int(
            _rust_core.contract_utility_fast(
                contract, int(target), int(side_tricks), int(declarer_tricks)
            )
        )
    if contract in _PARTNERSHIPS or contract == "Vraag alleen":
        margin = side_tricks - target
        if margin < 0:
            return 2 * margin - (2 if contract == "Vraag alleen" else 4)
        rate = 2 if contract in ("Troel", "Troela") else 1
        return rate * (2 + margin) * (2 if side_tricks == 13 else 1)
    if contract in _INDIVIDUAL_STAKES:
        stake = _INDIVIDUAL_STAKES[contract]
        return stake if declarer_tricks == target else -stake
    if contract == "Abondance":
        points = {9: 5, 10: 6, 11: 8, 12: 9}[target]
        return points if side_tricks >= target else -points
    if contract == "Solo":
        return 25 if declarer_tricks == 13 else -25
    if contract == "Solo slim":
        return 30 if declarer_tricks == 13 else -30
    raise AssertionError(f"Unhandled canonical contract: {contract}")


def _multi_declarers(contract, declarer, miserie_players):
    if not miserie_players:
        return ()
    players = tuple(_seat(p) for p in miserie_players)
    if (
        contract not in _INDIVIDUAL_STAKES
        or players[0] != declarer
        or len(set(players)) != len(players)
        or len(players) > 3
    ):
        raise ValueError(
            "Piccolo and Miserie allow up to three distinct declarers, primary first"
        )
    return players if len(players) > 1 else ()


def _individual_changes(contract, won, players):
    """Add the separate three-against-one settlements, including mutual payments."""
    stake = _INDIVIDUAL_STAKES[contract]
    units = [0] * 4
    for p in players:
        units[p] = stake if won[p] == _TARGETS[contract] else -stake
    total = sum(units)
    return [4 * unit - total for unit in units]


def score_game(
    contract, target, tricks_won, declarer, partner=None, miserie_players=None
):
    """Return the automatic zero-sum settlement for one completed game.

    contract_utility is expressed in points per opponent. In a solo contract,
    the declarer receives three times that amount and each opponent pays it.
    In partnerships the unit is each seat's gain or loss. Simultaneous
    Piccolo or Miserie is settled individually and has no common utility.
    """
    normalized, resolved_target = _validate_contract(
        contract, target, declarer, partner
    )
    if (
        len(tricks_won) != 4
        or any(type(n) is not int or n < 0 for n in tricks_won)
        or sum(tricks_won) != 13
    ):
        raise ValueError(
            "Scoring requires four nonnegative integer trick totals summing to 13"
        )
    declarer_tricks = tricks_won[declarer]
    side_tricks = declarer_tricks + (tricks_won[partner] if partner is not None else 0)
    multi = _multi_declarers(normalized, declarer, miserie_players)
    # Manual scoring stays available without a compatible simulation engine.
    if getattr(_rust_core, "API_VERSION", None) == _NATIVE_API_VERSION:
        utility, changes = _rust_core.score_game_fast(
            normalized,
            resolved_target,
            list(tricks_won),
            declarer,
            partner,
            list(multi) or None,
        )
    elif multi:
        utility = None
        changes = _individual_changes(normalized, tricks_won, multi)
    else:
        utility = contract_utility(
            normalized, resolved_target, side_tricks, declarer_tricks
        )
        changes = _settlement(utility, declarer, partner)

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
        **({"miserie_players": list(multi)} if multi else {}),
    }


def _settlement(utility, declarer, partner):
    if partner is None:
        changes = [-utility] * 4
        changes[_seat(declarer)] = 3 * utility
    else:
        changes = [-utility] * 4
        changes[_seat(declarer)] = changes[_seat(partner)] = utility
    return changes


def _recorded_target(game, contract):
    return game.get("target", _TARGETS.get(contract))


def cumulative_scores(history):
    """Rebuild leaderboard totals from the persistent game log.

    Preserve explicit settlements. Reconstruct missing settlements from
    the contract and trick totals using the current scoring table.
    """
    totals = [0, 0, 0, 0]
    for game in history:
        try:
            if "score_changes" in game:
                changes = game["score_changes"]
                if (
                    not isinstance(changes, (list, tuple))
                    or len(changes) != 4
                    or any(type(x) is not int for x in changes)
                ):
                    continue
            else:
                result = score_game(
                    game["contract"],
                    _recorded_target(game, game["contract"]),
                    game["tricks_won"],
                    int(game["declarer"]),
                    game.get("partner"),
                    game.get("miserie_players"),
                )
                changes = result["score_changes"]
            if sum(changes) != 0:
                continue
            totals = [total + change for total, change in zip(totals, changes)]
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            # Skip malformed/incomplete historical records rather than
            # corrupting the current leaderboard.
            continue
    return totals


def _check_position(records, trick, tricks_won, seat, leader, trump):
    """Match the ordered public record to the current position."""
    if (
        len(records) > 52
        or len(trick) != len(records) % 4
        or trick != records[len(records) - len(trick) :]
    ):
        raise ValueError(
            "Current trick must be the incomplete suffix of played_records"
        )
    expected = records[0][0] if records else leader
    totals = [0] * 4
    for i, (p, card) in enumerate(records):
        if _seat(p) != (expected + i % 4) % 4:
            raise ValueError("Recorded play violates clockwise order or winner's lead")
        if i % 4 == 3:
            expected = trick_winner(records[i - 3 : i + 1], trump)
            totals[expected] += 1
    if list(tricks_won) != totals or any(type(n) is not int for n in tricks_won):
        raise ValueError("Trick totals disagree with played_records")
    if _seat(leader) != expected or _seat(seat) != (expected + len(trick)) % 4:
        raise ValueError("Acting seat or leader disagrees with played_records")


def _forced_opening(contract, partner, hand, seat, records):
    if records:
        opener, card = records[0]
        if opener != partner or (
            card[1:] != "A" if contract == "Troel" else card[0] != "H"
        ):
            raise ValueError("Invalid Troel/Troela opening")
        return card
    if seat != partner:
        raise ValueError("The partner must lead Troel/Troela")
    if contract == "Troel":
        aces = [c for c in hand if c[1:] == "A"]
        if len(aces) != 1:
            raise ValueError("Troel partner must hold exactly one ace")
        return aces[0]
    hearts = [c for c in hand if c[0] == "H"]
    if not hearts:
        raise ValueError("Troela partner must hold the highest outside heart")
    return max(hearts, key=CARD_RANK.get)


@dataclass
class _CardStats:
    """Track weighted estimates in constant space, including after pruning."""

    count: int = 0
    weight: float = 0
    squared_weight: float = 0
    mean: float = 0
    m2: float = 0
    wins: float = 0

    def add(self, utility, weight, orientation):
        self.count += 1
        self.weight += weight
        self.squared_weight += weight * weight
        self.wins += weight * (utility > 0)
        value = orientation * utility
        delta = value - self.mean
        self.mean += weight * delta / self.weight
        self.m2 += weight * delta * (value - self.mean)

    @property
    def effective_samples(self):
        return self.weight**2 / self.squared_weight

    def bounds(self):
        variance = max(0.0, self.m2 / self.weight)
        radius = 3.25 * math.sqrt(variance / max(1.0, self.effective_samples))
        return self.mean - radius, self.mean + radius


def _public_owners(contract, players, dealer, turned_card, exchange, refused):
    if turned_card is not None:
        _seat(dealer)
        if turned_card not in CARD_RANK:
            raise ValueError("Invalid turned-up card")
    owners = {turned_card: dealer} if turned_card else {}
    if exchange is not None:
        if (
            contract != "Miserie"
            or dealer not in players
            or turned_card is None
            or len(exchange) != 3
        ):
            raise ValueError("Exchange requires a dealer playing closed Miserie")
        if exchange[0] != turned_card:
            raise ValueError("Exchange must give away the turned-up card")
        owners = rules.exchange_owners(dealer, exchange)
    for card, owner in refused or ():
        if (
            contract != "Miserie"
            or not turned_card
            or _seat(owner) not in players
            or owner == dealer
            or card not in CARD_RANK
            or card in owners
        ):
            raise ValueError("Invalid refused exchange request")
        owners[card] = owner
    return owners


def simulate_exchange(hands, dealer, turned_card, spec):
    """For a high turn, request the lowest missing lower card in its suit.

    The dealer keeps the turn when a co-declarer refuses the request.
    Never mutate the paired simulation's original deal.
    """
    players = spec.get("miserie_players") or [spec["declarer"]]
    if (
        spec["contract"] != "Miserie"
        or dealer not in players
        or CARD_RANK[turned_card] < RV["8"]
    ):
        return hands, None
    for rank in RANKS[: CARD_RANK[turned_card]]:
        requested = turned_card[0] + rank
        if requested in hands[dealer]:
            continue
        return resolve_request(hands, dealer, turned_card, players, requested)
    return hands, None


def resolve_request(hands, dealer, turned_card, players, requested):
    """Tournament convention: a co-declarer refuses, then the dealer keeps."""
    owner = next(p for p in hands if requested in hands[p])
    if owner in players:
        return hands, None
    updated = {p: set(cards) for p, cards in hands.items()}
    updated[dealer].remove(turned_card)
    updated[dealer].add(requested)
    updated[owner].remove(requested)
    updated[owner].add(turned_card)
    return updated, (turned_card, requested, owner)


def _actor_multiplier(seat, declarer, partner, multi):
    # A sole declarer collects the unit once from each of three opponents.
    return 3 if not multi and partner is None and seat == declarer else 1


def _card_rows(estimates, seat, declarer, partner, multi):
    """Expose the actor's settlement alongside signed contract-unit estimates."""
    multiplier = _actor_multiplier(seat, declarer, partner, multi)
    defending = not multi and seat not in (declarer, partner)
    rows = [
        {
            "card": card,
            "expected_value": expected,
            "success_probability": success,
            "expected_score": multiplier * expected,
            "positive_probability": 1.0 - success if defending else success,
            "samples": n,
            "effective_samples": round(effective, 1),
            "elapsed_seconds": round(elapsed, 4),
            "attempts": attempts,
            "pruned_early": pruned,
            "evaluated_samples": n,
        }
        for card, expected, success, n, effective, elapsed, attempts, pruned in estimates
    ]
    return sorted(rows, key=lambda row: row["expected_score"], reverse=True)


def recommend(
    hand,
    played,
    played_records,
    trick,
    tricks_won,
    seat,
    leader,
    trump,
    voids,
    contract=None,
    target=None,
    declarer=0,
    partner=None,
    samples=180,
    seed=None,
    bids=None,
    time_budget_seconds=9.0,
    dealer=None,
    turned_card=None,
    declaration=None,
    open_hands=None,
    miserie_players=None,
    exchange=None,
    refused=None,
    exhaust_candidates=False,
):
    """Monte Carlo recommendation with a wall-clock budget.

    `samples` is a minimum target; after reaching it, sampling continues until
    the time budget expires. Candidate cards share each sampled deal, reducing
    variance in comparisons. Simulated Rust seats search using their own hand and public facts.
    Expected value is signed for the acting side. Success probability measures
    contract fulfillment. In simultaneous Piccolo or Miserie these refer to the actor's
    personal score and chance of a positive settlement. The expected_score and
    positive_probability fields always describe the actor's personal settlement.
    Set exhaust_candidates to evaluate every legal card on every sampled deal.
    """
    if contract is None:
        contract = "Vraag alleen" if partner is None else "Vraag + meegaan"
    if target is None:
        target = rules.TARGETS.get(contract)
    contract, target = _validate_contract(contract, target, declarer, partner)
    multi = _multi_declarers(contract, declarer, miserie_players)
    if (
        type(samples) is not int
        or samples < 1
        or not math.isfinite(time_budget_seconds)
        or time_budget_seconds <= 0
    ):
        raise ValueError("Provide positive sample count and time budget")
    if dealer is not None:
        _seat(dealer)
    hand, played = _cards(hand), _cards(played)
    played_records = [tuple(row) for row in played_records]
    trick = [tuple(row) for row in trick]
    if played != _cards([card for _, card in played_records]) or hand & played:
        raise ValueError("Known cards conflict with played_records")
    if len(hand) + sum(p == seat for p, _ in played_records) != 13:
        raise ValueError("The acting seat must supply its complete remaining hand")
    forced = None
    if declaration is not None:
        declaration = tuple(declaration)
        if (
            len(declaration) != 3
            or declaration[0] not in ("Troel", "Troela")
            or _seat(declaration[1]) == declaration[2]
        ):
            raise ValueError("Invalid Troel/Troela declaration")
    if contract in ("Troel", "Troela"):
        if declaration and declaration != (contract, declarer, partner):
            raise ValueError("Declaration disagrees with contract")
        declaration = contract, declarer, partner
        forced = _forced_opening(contract, partner, hand, seat, played_records)
        if trump is None:
            trump = forced[0]
        elif forced[0] != trump:
            raise ValueError("Forced opening and trump disagree")
    elif declaration and declaration[2] is not None:
        raise ValueError("An overcalled declaration must keep the partner anonymous")
    _validate_trump(contract, trump)
    _check_position(played_records, trick, tricks_won, seat, leader, trump)
    observed = _observed_voids(played_records)
    for p, suits in voids.items():
        if not set(suits).issubset(SUITS):
            raise ValueError("Invalid void suit")
        observed[_seat(p)].update(suits)
    voids = observed
    known = {seat: hand}
    players = multi or (declarer,)
    visible = {_seat(p): _cards(cs) for p, cs in (open_hands or {}).items()}
    if contract == "Miserie op tafel":
        if seat in players:
            visible.setdefault(seat, hand)
        if set(visible) != set(players):
            raise ValueError("All open declarers must expose their hands before play")
    elif visible:
        raise ValueError("Only open Miserie exposes hands")
    for p, cards in visible.items():
        if (
            len(cards) + sum(s == p for s, _ in played_records) != 13
            or (p == seat and hand != cards)
            or cards & played
            or any(cards & h for s, h in known.items() if s != p)
        ):
            raise ValueError("Inconsistent remaining revealed hand")
        known[p] = cards

    owners = _public_owners(contract, players, dealer, turned_card, exchange, refused)
    complete_hands = set(known)
    for card, owner in owners.items():
        if any(c == card and p != owner for p, c in played_records):
            raise ValueError("Wrong player of a public card")
        if card not in played:
            if owner in complete_hands and card not in known[owner]:
                raise ValueError("A public card is missing from its owner's hand")
            if any(card in h and p != owner for p, h in known.items()):
                raise ValueError("Wrong owner of a public card")
            known.setdefault(owner, set()).add(card)
    if not hand:
        return []
    if _rust_core is not None:
        native = _rust_core.recommend_fast(
            sorted(hand),
            sorted(played),
            played_records,
            trick,
            list(tricks_won),
            int(seat),
            dealer,
            turned_card,
            int(leader),
            trump,
            {int(p): sorted(suits) for p, suits in voids.items()},
            str(contract),
            int(target),
            int(declarer),
            partner,
            [
                (int(b.get("seat", 0)), str(b.get("action", "Pass")), b.get("trump"))
                for b in (bids or [])
            ],
            int(samples),
            int(seed or 0),
            max(1, int(float(time_budget_seconds) * 1000)),
            declaration,
            None,  # The native single-hand slot is superseded by open_hands.
            list(multi) or None,
            {p: sorted(cards) for p, cards in visible.items()} or None,
            tuple(exchange) if exchange else None,
            [tuple(pair) for pair in refused] if refused else None,
            exhaust_candidates,
            _previous_policy,
        )
        return _card_rows(native, seat, declarer, partner, multi)
    rng = random.Random(seed)
    started = time.perf_counter()
    deadline = started + max(0.001, min(30.0, float(time_budget_seconds)))
    legal = (
        [forced]
        if forced and not played
        else sorted(legal_cards(hand, trick, trump), key=DECK.index)
    )
    sample = _deal_sampler(
        known,
        played,
        played_records,
        voids,
        *(declaration or (None, None, None)),
        forced,
        declarations_complete=turned_card is not None,
        dealer=dealer,
        exchange=exchange,
    )
    orientation = 1 if seat in (declarer, partner) else -1
    stats = {c: _CardStats() for c in legal}
    active = list(legal)
    attempts = 0
    while attempts < samples or time.perf_counter() < deadline:
        attempts += 1
        deal = sample(rng)
        if deal is None:
            raise ValueError("No hidden deals satisfy the public constraints")
        weight = bidding_likelihood(
            deal,
            played_records,
            bids or [],
            turned_card[0] if turned_card else trump,
            dealer,
            exchange,
            declaration[0] if declaration else None,
        )
        if weight <= 0:
            raise ValueError("Invalid bidding likelihood")
        # Common random numbers: all candidate actions are evaluated against
        # the same hidden deal. The tactical policy is deterministic, so this
        # gives a much cleaner action-to-action comparison.
        for candidate in active:
            won = _simulate_candidate_to_end(
                deal,
                candidate,
                seat,
                trick,
                tricks_won,
                leader,
                trump,
                declarer,
                partner,
                contract,
                multi,
            )
            if sum(won) != 13:
                raise AssertionError(
                    "Candidate evaluation must account for all 13 tricks"
                )
            if multi:
                stats[candidate].add(
                    _individual_changes(contract, won, multi)[seat], weight, 1
                )
            else:
                side_tricks = won[declarer] + (
                    won[partner] if partner is not None else 0
                )
                value = contract_utility(contract, target, side_tricks, won[declarer])
                stats[candidate].add(value, weight, orientation)

        if not exhaust_candidates and attempts >= 120 and len(active) > 1:
            bounds = {c: stats[c].bounds() for c in active}
            best_lower = max(low for low, _ in bounds.values())
            active = [c for c in active if bounds[c][1] >= best_lower]

    elapsed = time.perf_counter() - started
    estimates = (
        (
            card,
            s.mean,
            s.wins / s.weight,
            s.count,
            s.effective_samples,
            elapsed,
            attempts,
            card not in active,
        )
        for card, s in stats.items()
    )
    return _card_rows(estimates, seat, declarer, partner, multi)


def _hindsight_ranking(
    hands,
    legal,
    trick,
    tricks_won,
    leader,
    trump,
    declarer,
    partner,
    contract,
    target,
    multi,
    review=None,
):
    """Compare every legal card on the actual remaining deal. Only used after play."""
    candidates = sorted(legal, key=DECK.index)
    if _rust_core is not None:
        outcomes = _rust_core.evaluate_candidates_fast(
            [{p: sorted(cards) for p, cards in hands.items()}],
            candidates,
            0,
            trick,
            tricks_won,
            leader,
            trump,
            declarer,
            partner,
            contract,
            target,
            list(multi) or None,
            review,
        )[0]
    else:
        outcomes = [
            _simulate_candidate_to_end(
                hands,
                alternative,
                0,
                trick,
                tricks_won,
                leader,
                trump,
                declarer,
                partner,
                contract,
                multi,
            )
            for alternative in candidates
        ]
    rows = []
    multiplier = _actor_multiplier(0, declarer, partner, multi)
    for card, won in zip(candidates, outcomes, strict=True):
        settlement = score_game(contract, target, won, declarer, partner, multi)
        score = settlement["score_changes"][0]
        utility = score // multiplier
        rows.append(dict(card=card, utility=utility, score=score, tricks_won=won))
    return sorted(rows, key=lambda row: row["score"], reverse=True)


def _review_decision(index, card, ranked, hindsight):
    """Keep simulated public estimates separate from revealed-deal comparisons."""
    best = ranked[0] if ranked else {}
    chosen = next((row for row in ranked if row["card"] == card), {})
    played_score = next(row["score"] for row in hindsight if row["card"] == card)
    best_score = hindsight[0]["score"]
    return {
        "record_index": index,
        "trick_number": index // 4 + 1,
        "chosen_card": card,
        "recommendations": ranked,
        "best_card": best.get("card"),
        "chosen_expected_value": chosen.get("expected_value"),
        "best_expected_value": best.get("expected_value"),
        "regret_estimate": best["expected_value"] - chosen["expected_value"]
        if chosen
        else None,
        "chosen_expected_score": chosen.get("expected_score"),
        "best_expected_score": best.get("expected_score"),
        "chosen_positive_probability": chosen.get("positive_probability"),
        "best_positive_probability": best.get("positive_probability"),
        "score_gap": best["expected_score"] - chosen["expected_score"]
        if chosen
        else None,
        "hindsight_ranking": hindsight,
        "chosen_hindsight_score": played_score,
        "best_hindsight_score": best_score,
        "hindsight_gap": best_score - played_score,
    }


def analyse_recorded_game(
    game, time_budget_per_move=0.65, seed=20261226, progress=None
):
    """Reanalyse every decision by seat 0 from the recorded public history.

    Reconstructs the acting player's remaining hand, current trick, completed
    tricks and void information at each historical decision. Hidden hands are
    sampled from what was knowable at that moment; the final revealed deal is
    used only to validate/replay the hand, not leaked into the recommendation.
    An optional progress(done, total) callback runs after each analyzed move.
    """
    records = [(int(seat), card) for seat, card in game.get("played_records", [])]
    hand = _cards(game.get("hand", []))
    if len(hand) != 13 or len(records) != 52:
        raise ValueError(
            "This game log lacks the original 13-card hand or complete 52-card play record."
        )
    contract = game.get("contract", "Vraag + meegaan")
    declarer = int(game.get("declarer", 0))
    partner = game.get("partner")
    trump = game.get("trump")
    target = _recorded_target(game, contract)
    contract, target = _validate_contract(contract, target, declarer, partner)
    multi = _multi_declarers(contract, declarer, game.get("miserie_players"))
    _validate_trump(contract, trump)
    opening_leader = game.get("opening_leader")
    leader = records[0][0] if opening_leader is None else _seat(opening_leader)
    dealer = game.get("dealer")
    turned = game.get("turned_card")
    declaration = game.get("declaration")
    remaining = set(hand)
    if _cards([c for _, c in records]) != rules.DECK:
        raise ValueError("Recorded cards must reconstruct a complete deck")
    actual_hands = {p: set() for p in range(4)}
    for p, card in records:
        actual_hands[_seat(p)].add(card)
    if actual_hands[0] != hand or any(len(h) != 13 for h in actual_hands.values()):
        raise ValueError(
            "Recorded cards do not reconstruct four complete 13-card hands"
        )
    exchange = game.get("exchange")
    refused = game.get("refused")
    players = multi or (declarer,)
    owners = _public_owners(contract, players, dealer, turned, exchange, refused)
    if any(c not in actual_hands[p] for c, p in owners.items()):
        raise ValueError("Wrong recorded owner of a public card")
    if declaration:
        name, caller, identified = declaration
        if identified is not None and contract not in ("Troel", "Troela"):
            raise ValueError("Overcalled declarer's partner must remain anonymous")
        rules.forced_partner(actual_hands, name, caller)
    forced = None
    if contract in ("Troel", "Troela"):
        forced = rules.forced_card(actual_hands, contract, declarer, partner)
        if records[0] != (partner, forced) or forced[0] != trump:
            raise ValueError("Invalid recorded Troel/Troela opening")
    revealed = {
        _seat(int(p)): _cards(cs) for p, cs in (game.get("open_hands") or {}).items()
    }
    public = set(players) if contract == "Miserie op tafel" else set()
    if set(revealed) != public or any(
        actual_hands[p] != cards for p, cards in revealed.items()
    ):
        raise ValueError("Inconsistent exposed declarer hands")
    _observed_voids(records)
    expected = leader
    replay_totals = [0] * 4
    for i, (p, c) in enumerate(records):
        if p != (expected + i % 4) % 4:
            raise ValueError("Wrong recorded turn or trick leader")
        if i % 4 == 3:
            expected = trick_winner(records[i - 3 : i + 1], trump)
            replay_totals[expected] += 1
    if "tricks_won" in game and game["tricks_won"] != replay_totals:
        raise ValueError("Logged trick totals do not match the recorded plays")
    played = set()
    prefix = []
    trick = []
    tricks_won = [0, 0, 0, 0]
    voids = {p: set() for p in range(4)}
    results = []
    for index, (seat, card) in enumerate(records):
        if seat == 0:
            legal = (
                [forced]
                if index == 0 and forced
                else legal_cards(remaining, trick, trump)
            )
            if card not in legal:
                raise ValueError(
                    f"Logged move {index + 1} ({card}) is illegal under the reconstructed position."
                )
            ranked = recommend(
                remaining,
                played,
                prefix,
                trick,
                tricks_won,
                0,
                leader,
                trump,
                voids,
                contract=contract,
                target=target,
                declarer=declarer,
                partner=partner,
                samples=1,
                seed=seed + index,
                bids=game.get("bids", []),
                time_budget_seconds=time_budget_per_move,
                dealer=dealer,
                turned_card=turned,
                declaration=declaration,
                miserie_players=multi,
                open_hands={p: cards - played for p, cards in revealed.items()},
                exchange=exchange,
                refused=refused,
                exhaust_candidates=True,
            )
            hindsight = _hindsight_ranking(
                actual_hands,
                legal,
                trick,
                tricks_won,
                leader,
                trump,
                declarer,
                partner,
                contract,
                target,
                multi,
                review=(
                    prefix,
                    dealer,
                    turned,
                    tuple(declaration) if declaration else None,
                    tuple(exchange) if exchange else None,
                    [tuple(pair) for pair in refused or ()],
                    seed + index,
                ),
            )
            results.append(_review_decision(index, card, ranked, hindsight))
            if progress is not None:
                progress(len(results), len(hand))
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


def _bid(seat, action, suit, bids):
    result = dict(seat=seat, action=action, trump=suit)
    if action == "Meegaan":
        result["joins"] = next(b["seat"] for b in bids if b["action"] == "Vraag")
    return result


def simulate_bid(seat, hand, bids, turned_card, base_contract, rng):
    """Sample a legal continuation from the acting bidder's hand and public bids."""
    actions = rules.legal_actions(bids, turned_card, base_contract)
    strength = {s: _expected_tricks_from_hand(hand, s) for s in (*SUITS, None)}
    for action in sorted(actions, key=rules.PRIORITY.get, reverse=True):
        if action == "Pass":
            break
        suits = rules.bid_suits(action, bids, turned_card)
        suit = max(suits, key=strength.get)
        if action in _AVOID_THRESHOLDS:
            probability = _sigmoid((_AVOID_THRESHOLDS[action] - strength[None]) / 0.65)
        else:
            if action in ("Vraag", "Meegaan"):
                target = 5 if action == "Vraag" else 3
                expected = strength[turned_card[0]]
            else:
                target = _TARGETS[action]
                expected = strength[suit]
            probability = _sigmoid((expected - target) / 0.8)
        if rng.random() < probability:
            return _bid(seat, action, suit, bids)
    return _bid(seat, "Pass", None, bids)


def auction_tree_advice(
    hand,
    dealer=3,
    turned_card=None,
    bids=None,
    phase="auction",
    bid_order=None,
    time_budget=30.0,
    seed=20261226,
    troel_overcall=False,
    base_contract=None,
    base_declarer=None,
    base_partner=None,
):
    """Fast, sampled auction-continuation search for seat 0.

    This is a shallow stochastic auction tree: each sampled deal is reused for
    every root action, and opponents' future decisions are sampled from soft
    strength-based policies. Each terminal contract is then played out with
    the shared trick simulator and scored with the shared settlement engine.
    It deliberately favours throughput over a large explicit game tree.
    """
    if not math.isfinite(time_budget) or time_budget <= 0:
        raise ValueError("Provide a positive auction search budget")
    hand = _cards(hand)
    if len(hand) != 13:
        raise ValueError("Auction analysis requires the original 13-card hand")
    if turned_card is not None:
        rules.validate_turned(hand, dealer, turned_card)
    if bool(troel_overcall) != (base_contract is not None):
        raise ValueError("A Troel/Troela overcall requires the declaration")
    order = (
        list(bid_order)
        if bid_order is not None
        else [(dealer + i) % 4 for i in range(1, 5)]
    )
    turned = turned_card[0] if turned_card else None
    bids = [dict(b) for b in (bids or [])]
    for b in bids:
        if b.get("trump") == "Turned-up trump":
            b["trump"] = turned
    base = base_contract, base_declarer, base_partner
    rules.validate_auction(dealer, turned_card, bids, phase, order, *base)
    started = time.perf_counter()
    if _rust_core is not None:
        native = _rust_core.auction_outcomes_fast(
            sorted(hand),
            dealer,
            turned_card,
            [(b["seat"], b["action"], b.get("joins"), b.get("trump")) for b in bids],
            phase,
            order,
            max(50, int(float(time_budget) * 1000)),
            int(seed),
            troel_overcall,
            *base,
            _previous_policy,
        )
        elapsed = time.perf_counter() - started
        results = [
            dict(
                action=a,
                trump=t,
                expected_score=score,
                success_probability=success,
                expected_tricks=tricks,
                samples=n,
                stands_probability=stands,
                contract_probability=won,
                contract_expected_score=points,
                contract_samples=played,
                elapsed_seconds=elapsed,
            )
            for (a, t, score, success, tricks, n), stands, won, points, played in native
        ]

    else:
        results = _reference_auction(
            hand, dealer, turned_card, bids, base, phase, time_budget, seed
        )
    if phase == "ask_alone":
        # Declining is always worth zero for this deal, without simulation.
        results.append(
            dict(
                action="Redeal",
                trump=None,
                expected_score=0,
                success_probability=0,
                expected_tricks=0,
                samples=0,
                elapsed_seconds=0,
                stands_probability=None,
                contract_probability=None,
                contract_expected_score=None,
                contract_samples=0,
            )
        )
    return sorted(results, key=lambda x: x["expected_score"], reverse=True)


def _reference_auction(hand, dealer, turned_card, bids, base, phase, time_budget, seed):
    """Python baseline for tournament and conformance runs."""
    started = time.perf_counter()
    base_contract, base_declarer, _ = base
    turned = turned_card[0]
    alone = phase == "ask_alone"
    known = {0: hand}
    if turned_card and dealer != 0:
        known[dealer] = {turned_card}
    sample = _deal_sampler(known, [], [], {}, *base, declarations_complete=True)
    rng = random.Random(seed)
    roots = (
        [dict(action="Vraag alleen", trump=turned)]
        if alone
        else [
            _bid(0, action, suit, bids)
            for action in rules.legal_actions(bids, turned_card, base_contract)
            for suit in rules.bid_suits(action, bids, turned_card)
        ]
    )

    def evaluate(root, deal):
        auction = list(bids) if alone else [*bids, root]
        while (seat := rules.next_bidder(dealer, auction)) is not None:
            auction.append(
                simulate_bid(seat, deal[seat], auction, turned_card, base_contract, rng)
            )
        spec = rules.resolve(auction, dealer, turned_card, *base)
        if spec is None:
            return 0, 0, False
        if spec["contract"] in ("Troel", "Troela"):
            partner = rules.forced_partner(deal, base_contract, base_declarer)
            spec["partner"] = spec["leader"] = partner
            spec["trump"] = rules.forced_card(
                deal, base_contract, base_declarer, partner
            )[0]
        deal, _ = simulate_exchange(deal, dealer, turned_card, spec)
        leader = spec.pop("leader")
        trump = spec.pop("trump")
        won = rollout(deal, leader, trump, **spec)
        settlement = score_game(tricks_won=won, **spec)
        stands = alone or any(b is root for b in rules._standing(auction))
        return settlement["score_changes"][0], won[0], stands

    totals = [0.0] * len(roots)
    wins = [0.0] * len(roots)
    tricks = [0.0] * len(roots)
    played = [0] * len(roots)
    standing_weights = [0.0] * len(roots)
    standing_totals = [0.0] * len(roots)
    standing_wins = [0.0] * len(roots)
    count = 0
    sum_weight = 0.0
    deadline = started + min(30.0, max(0.05, float(time_budget)))
    while count == 0 or time.perf_counter() < deadline:
        deal = sample(rng)
        if deal is None:
            raise ValueError("No compatible hidden deals for auction")
        weight = bidding_likelihood(deal, [], bids, turned, base_contract=base_contract)
        for i, root in enumerate(roots):
            value, n, stands = evaluate(root, deal)
            if stands:
                played[i] += 1
                standing_weights[i] += weight
                standing_totals[i] += weight * value
                standing_wins[i] += weight * (value > 0)
            totals[i] += weight * value
            wins[i] += weight * (value > 0)
            tricks[i] += weight * n
        sum_weight += weight
        count += 1
    elapsed = time.perf_counter() - started
    results = [
        dict(
            action=root["action"],
            trump=root["trump"],
            expected_score=totals[i] / sum_weight,
            success_probability=wins[i] / sum_weight,
            expected_tricks=tricks[i] / sum_weight,
            stands_probability=standing_weights[i] / sum_weight
            if root["action"] != "Pass"
            else None,
            contract_probability=standing_wins[i] / standing_weights[i]
            if played[i]
            else None,
            contract_expected_score=standing_totals[i] / standing_weights[i]
            if played[i]
            else None,
            contract_samples=played[i],
            samples=count,
            elapsed_seconds=elapsed,
        )
        for i, root in enumerate(roots)
    ]
    return results
