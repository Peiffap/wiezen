"""Manual rules, scoring, review and the native Wiezen simulation interface."""

from __future__ import annotations

import math
import time

import rules

_BUILD_INSTRUCTIONS = (
    "Wiezen requires the current Rust engine for simulations. "
    "Run `uv sync --locked --reinstall-package wiezen-assistant` "
    "in the project root and restart the app."
)
_NATIVE_API_VERSION = 10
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
    """Require the current Rust engine before launching any simulation."""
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


def _seat(seat):
    if type(seat) is not int or seat not in range(4):
        raise ValueError(f"Invalid seat {seat!r}")
    return seat


def _cards(cards):
    hand = set(cards)
    if len(hand) != len(cards) or not hand.issubset(rules.DECK):
        raise ValueError("Invalid or duplicate card")
    return hand


def _observed_voids(records):
    """Reject revokes only after a void has been established."""
    observed = {p: set() for p in range(4)}
    for index, (seat, card) in enumerate(records):
        if card[0] in observed[_seat(seat)]:
            raise ValueError("Played a card after showing void in its suit")
        if index % 4 == 0:
            lead = card[0]
        elif card[0] != lead:
            observed[seat].add(lead)
    return observed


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
    if contract in ("Troel", "Troela"):
        forced = rules.forced_card(hands, contract, declarer, partner)
        if first_leader != partner or forced[0] != trump:
            raise ValueError("Forced opening requires the partner and matching trump")
    rust_hands = {int(p): sorted(cs) for p, cs in hands.items()}
    result = require_native().rollout_fast(
        rust_hands,
        first_leader,
        trump,
        declarer,
        partner,
        contract,
        list(multi) or None,
    )
    return list(result)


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


def payouts_fixed(contract, target, won, declarer, players=None):
    """Call at a trick boundary with validated seats and totals."""
    left = 13 - sum(won)
    if left == 0:
        return True
    if contract in _INDIVIDUAL_STAKES:
        return all(won[p] > target for p in (players or [declarer]))
    if contract.startswith("Abondance") or contract in ("Solo", "Solo slim"):
        return won[declarer] >= target or won[declarer] + left < target
    return False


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
        or sum(tricks_won) > 13
    ):
        raise ValueError(
            "Scoring requires four nonnegative integer trick totals summing to at most 13"
        )
    declarer_tricks = tricks_won[declarer]
    side_tricks = declarer_tricks + (tricks_won[partner] if partner is not None else 0)
    multi = _multi_declarers(normalized, declarer, miserie_players)
    if not payouts_fixed(normalized, resolved_target, tricks_won, declarer, multi):
        raise ValueError("Remaining tricks can change settlement")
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


def _remaining_ms(started, seconds):
    """Charge validation and argument preparation to the same decision clock."""
    return max(1, int((seconds - (time.perf_counter() - started)) * 1000))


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
    enhanced=True,
    settlement_tiebreak=False,
):
    """Monte Carlo recommendation with a wall-clock budget.

    `samples` hints at the initial batch size. The wall clock takes priority.
    Candidate cards share each completed sampled deal, reducing
    variance in comparisons. Simulated Rust seats search using their own hand and public facts.
    Expected value is signed for the acting side. Success probability measures
    contract fulfillment. In simultaneous Piccolo or Miserie these refer to the actor's
    personal score and chance of a positive settlement. The expected_score and
    positive_probability fields always describe the actor's personal settlement.
    Set exhaust_candidates to evaluate every legal card on every sampled deal.
    """
    started = time.perf_counter()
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
    for card, owner in owners.items():
        if any(c == card and p != owner for p, c in played_records):
            raise ValueError("Wrong player of a public card")
        if card not in played:
            if owner in known and card not in known[owner]:
                raise ValueError("A public card is missing from its owner's hand")
            if any(card in h and p != owner for p, h in known.items()):
                raise ValueError("Wrong owner of a public card")
    if not hand:
        return []
    native = require_native().recommend_fast(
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
        _remaining_ms(started, time_budget_seconds),
        declaration,
        None,  # The native single-hand slot is superseded by open_hands.
        list(multi) or None,
        {p: sorted(cards) for p, cards in visible.items()} or None,
        tuple(exchange) if exchange else None,
        [tuple(pair) for pair in refused] if refused else None,
        exhaust_candidates,
        _previous_policy,
        enhanced and not _previous_policy,
        settlement_tiebreak and not _previous_policy,
    )
    return _card_rows(native, seat, declarer, partner, multi)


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
    outcomes = require_native().evaluate_candidates_fast(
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
    played_score = next(
        (row["score"] for row in hindsight if row["card"] == card), None
    )
    best_score = hindsight[0]["score"] if hindsight else None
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
        "hindsight_gap": best_score - played_score if hindsight else None,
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
    require_native()
    records = [(int(seat), card) for seat, card in game.get("played_records", [])]
    hand = _cards(game.get("hand", []))
    complete = len(records) == 52
    if len(hand) != 13 or not 0 < len(records) <= 52 or len(records) % 4:
        raise ValueError(
            "This game log lacks the original 13-card hand or a record of complete tricks."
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
    _cards([c for _, c in records])
    actual_hands = {p: set() for p in range(4)}
    for p, card in records:
        actual_hands[_seat(p)].add(card)
    if complete and (
        actual_hands[0] != hand or any(len(h) != 13 for h in actual_hands.values())
    ):
        raise ValueError(
            "Recorded cards do not reconstruct four complete 13-card hands"
        )
    exchange = game.get("exchange")
    refused = game.get("refused")
    players = multi or (declarer,)
    owners = _public_owners(contract, players, dealer, turned, exchange, refused)
    if complete and any(c not in actual_hands[p] for c, p in owners.items()):
        raise ValueError("Wrong recorded owner of a public card")
    if declaration:
        name, caller, identified = declaration
        if identified is not None and contract not in ("Troel", "Troela"):
            raise ValueError("Overcalled declarer's partner must remain anonymous")
        if complete:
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
        len(cards) != 13 or not actual_hands[p] <= cards
        for p, cards in revealed.items()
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
    if not complete:
        score_game(contract, target, replay_totals, declarer, partner, multi)
        opening = (
            declarer
            if contract.startswith(("Solo", "Abondance"))
            else (_seat(dealer) + 1) % 4
        )
        if leader != opening:
            raise ValueError("Wrong recorded opening leader")
        # Validate all observed ownership, voids and unknown capacities together.
        rules.validate_play(
            hand,
            records[:-1],
            *records[-1],
            dealer,
            turned,
            contract,
            declarer,
            partner,
            declaration,
            revealed,
            exchange,
            refused,
        )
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
            hindsight = (
                _hindsight_ranking(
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
                if complete
                else []
            )
            results.append(_review_decision(index, card, ranked, hindsight))
            if progress is not None:
                progress(len(results), len(records) // 4)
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
    enhanced=True,
    settlement_tiebreak=False,
):
    """Compare legal bids for seat zero with the native Monte Carlo engine."""
    started = time.perf_counter()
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
    native = require_native().auction_outcomes_fast(
        sorted(hand),
        dealer,
        turned_card,
        [(b["seat"], b["action"], b.get("joins"), b.get("trump")) for b in bids],
        phase,
        order,
        _remaining_ms(started, time_budget),
        int(seed),
        troel_overcall,
        *base,
        _previous_policy,
        enhanced and not _previous_policy,
        settlement_tiebreak and not _previous_policy,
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
            initial_score=initial,
            initial_samples=screen_n,
            confirmed=confirmed,
            effective_samples=effective,
            evaluated_samples=n + (screen_n if confirmed else 0),
            elapsed_seconds=elapsed,
        )
        for (a, t, score, success, tricks, n), stands, won, points, played, (
            initial,
            screen_n,
            confirmed,
            effective,
        ) in native
    ]

    if phase == "ask_alone":
        # Declining is always worth zero for this deal, without simulation.
        results.insert(
            0,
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
            ),
        )
    return sorted(
        results,
        key=lambda x: (x.get("confirmed") is not False, x["expected_score"]),
        reverse=True,
    )
