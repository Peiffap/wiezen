"""Manual rules, scoring, review and the native Wiezen simulation interface."""

from __future__ import annotations

import math
import time
from concurrent.futures import CancelledError as SearchCancelled
from dataclasses import dataclass

import rules

_BUILD_INSTRUCTIONS = (
    "Wiezen requires the current Rust engine for simulations. "
    "Run `uv sync --locked --reinstall-package wiezen-assistant` "
    "in the project root and restart the app."
)
_NATIVE_API_VERSION = 14
REVIEW_CARD_SECONDS = 30

_native_error = None
try:
    import wiezen_core
except (ImportError, OSError) as exc:
    # Preserve the loader failure for simulation callers. Standings and
    # archives can still be opened while the local engine is being repaired.
    _native_error = exc
    _rust_core = None
else:
    _rust_core = wiezen_core._wiezen_core

SUITS = rules.SUITS
RANKS = rules.RANKS
CARD_RANK = {s + r: rank for s in SUITS for rank, r in enumerate(RANKS)}
DECK = list(CARD_RANK)


def require_native():
    """Require the current Rust engine before launching any simulation."""
    if _native_error is not None:
        raise RuntimeError(
            f"{_BUILD_INSTRUCTIONS} Loader error: {_native_error}"
        ) from _native_error
    if wiezen_core.binary_changed():
        raise RuntimeError(
            "The Rust extension changed on disk. Restart the Streamlit server "
            "before running simulations. Refreshing the browser keeps the old engine loaded."
        )
    required = (
        "evaluate",
        "contract_utility_fast",
        "score_game_fast",
    )
    loaded = getattr(_rust_core, "API_VERSION", None)
    if loaded is not None and loaded != _NATIVE_API_VERSION:
        raise RuntimeError(
            f"This server loaded Rust API {loaded}. Wiezen needs API {_NATIVE_API_VERSION}. "
            "If you already rebuilt the engine, restart the Streamlit server. "
            "Refreshing the browser keeps the old engine loaded. Otherwise run "
            "`uv sync --locked --reinstall-package wiezen-assistant` and restart Streamlit."
        )
    if loaded is None or any(
        not callable(getattr(_rust_core, name, None)) for name in required
    ):
        raise RuntimeError(_BUILD_INSTRUCTIONS)
    if (
        getattr(_rust_core, "AUCTION_POLICY", None) != "paired_screen_v2"
        or getattr(_rust_core, "PAIRED_REVIEW", None) != 1
    ):
        raise RuntimeError(
            f"Rebuild the engine for paired decisions. {_BUILD_INSTRUCTIONS}"
        )
    return _rust_core


def search_cancel_token():
    """Create a one-way cancellation signal for a single advisory request."""
    token = getattr(require_native(), "SearchCancelToken", None)
    if token is None:
        raise RuntimeError(
            f"This engine lacks search cancellation. {_BUILD_INSTRUCTIONS}"
        )
    return token()


def _check_cancel(cancel):
    if cancel is not None and cancel.cancelled():
        raise SearchCancelled("search cancelled")


def _evaluate(
    observation, config, profile, cancel, *, adaptive_auction=None, focus=None
):
    native = require_native()
    evaluate = native.evaluate
    options = {} if cancel is None else {"cancel": cancel}
    if focus is not None:
        options["focus"] = focus
    if adaptive_auction is not None:
        options["adaptive_auction"] = adaptive_auction
    return evaluate(observation, config, profile, **options)


def legal_cards(hand, trick, trump):
    """Follow suit when possible. Trump affects trick strength only."""
    if not trick:
        return list(hand)
    lead = trick[0][1][0]
    follow = [c for c in hand if c[0] == lead]
    return follow or list(hand)


def _card_tier(card, lead, trump):
    suit = card[0]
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
    lead = trick[0][1][0]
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


def _scorer(name):
    if getattr(_rust_core, "API_VERSION", None) == _NATIVE_API_VERSION:
        method = getattr(_rust_core, name, None)
        if callable(method) and not wiezen_core.binary_changed():
            return method
    return None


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
    if native := _scorer("contract_utility_fast"):
        return int(native(contract, target, side_tricks, declarer_tricks))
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
    if native := _scorer("score_game_fast"):
        utility, changes = native(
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


def _actor_multiplier(seat, declarer, partner, multi):
    # A sole declarer collects the unit once from each of three opponents.
    return 3 if not multi and partner is None and seat == declarer else 1


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayState:
    """Public contract and ordered plays. Rust derives the trick, leader and totals."""

    seat: int
    played_records: list[tuple[int, str]]
    trump: str | None
    voids: dict[int, list[str]]
    contract: str
    target: int
    declarer: int
    partner: int | None
    miserie_players: list[int] | None
    open_hands: dict[int, list[str]]
    exchange: tuple[str, str, int] | None
    refused: list[tuple[str, int]]


@dataclass(frozen=True, slots=True, kw_only=True)
class Observation:
    """The acting seat's private hand and the information available at this turn."""

    hand: list[str]
    dealer: int | None
    turned_card: str | None
    bids: list[tuple[int, str, int | None, str | None]]
    declaration: tuple[str, int, int | None] | None = None
    phase: str = "auction"
    play: PlayState | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchConfig:
    time_budget_ms: int
    seed: int
    min_samples: int = 1
    exhaust_candidates: bool = False
    contract_ranks: bool = False
    # Postgame only. Never copy other hands into a simulated seat's observation.
    fixed_hands: dict[int, list[str]] | None = None


def _bids(bids):
    return [
        (b["seat"], b["action"], b.get("joins"), b.get("trump")) for b in bids or ()
    ]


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
    contract_ranks=False,
    fixed_hands=None,
    profile=None,
    *,
    cancel=None,
    focus=None,
):
    """Monte Carlo recommendation with a wall-clock budget.

    `samples` hints at the initial batch size. The wall clock takes priority.
    Candidate cards share each completed sampled deal, reducing
    variance in comparisons. Simulated Rust seats search using their own hand and public facts.
    Expected value is signed for the acting side. Success probability measures
    contract fulfillment. In simultaneous Piccolo or Miserie these refer to the actor's
    personal score and chance of a positive settlement. The expected_score and
    positive_probability fields always describe the actor's personal settlement.
    Pass focus as the played card in review, including forced moves.
    Set exhaust_candidates only for all-action validation. Throughout Rust A
    the lowest equivalent private card represents each same-suit run after
    skipping completed tricks. Public cards and the current trick stay distinct.
    The experimental contract_ranks option uses strict adjacency instead.
    All legal cards are returned. Only representatives count as evaluations.
    For postgame review only, fixed_hands supplies each seat's actual remaining
    cards. Future actors still search from their own information.
    Pass a fresh search_cancel_token() to interrupt this request with SearchCancelled.
    """
    _check_cancel(cancel)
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
        _check_cancel(cancel)
        return []
    observation = Observation(
        hand=sorted(hand),
        dealer=dealer,
        turned_card=turned_card,
        bids=_bids(bids),
        phase="play",
        declaration=declaration,
        play=PlayState(
            seat=seat,
            played_records=played_records,
            trump=trump,
            voids={p: sorted(suits) for p, suits in voids.items()},
            contract=contract,
            target=target,
            declarer=declarer,
            partner=partner,
            miserie_players=list(multi) or None,
            open_hands={p: sorted(cards) for p, cards in visible.items()},
            exchange=tuple(exchange) if exchange else None,
            refused=[tuple(pair) for pair in refused or ()],
        ),
    )
    config = SearchConfig(
        time_budget_ms=_remaining_ms(started, time_budget_seconds),
        seed=int(seed or 0),
        min_samples=samples,
        exhaust_candidates=exhaust_candidates,
        contract_ranks=contract_ranks,
        fixed_hands=fixed_hands,
    )
    rows = _evaluate(observation, config, profile, cancel, focus=focus)
    # Compatibility with single-game exports that used per-opponent values.
    multiplier = _actor_multiplier(seat, declarer, partner, multi)
    for row in rows:
        row["expected_value"] = row["expected_score"] / multiplier
    _check_cancel(cancel)
    return rows


def review_remaining(record):
    """Unplayed cards by seat when a manual record identifies every hand."""
    if record.get("remaining") is not None:
        return record["remaining"]
    records = record["played_records"]
    if len(records) == 52 or not record.get("open_hands"):
        return None
    # Two exposed opponents plus our own hand determine the fourth by exclusion.
    played = {card for _, card in records}
    exposed = {
        int(p): set(h) - played for p, h in (record.get("open_hands") or {}).items()
    }
    exposed[0] = set(record["hand"]) - played
    if len(exposed) < 3:
        return None
    unseen = rules.DECK.difference(played, *exposed.values())
    return {p: sorted(exposed.get(p, unseen)) for p in range(4)}


def review_hands(
    records, remaining, index, *, actor=0, dealer=None, undo_exchange=None
):
    """Reconstruct only the hindsight world. Bidding precedes any exchange."""
    if remaining is None and len(records) < 52:
        return None
    hands = {int(p): _cards(cards) for p, cards in (remaining or {}).items()}
    for p in range(4):
        hands.setdefault(p, set())
    for p, card in records[index:]:
        hands[p].add(card)
    if undo_exchange:
        turned, requested, owner = undo_exchange
        if requested not in hands[dealer] or turned not in hands[owner]:
            raise ValueError("Exchange disagrees with the recorded hands")
        hands[dealer].remove(requested)
        hands[owner].remove(turned)
        hands[dealer].add(turned)
        hands[owner].add(requested)
    return {(p - actor) % 4: sorted(cards) for p, cards in hands.items()}


def replay_cards(records, hand, *, trump, open_hands, **context):
    """Yield the actor's private hand and public prefix before each play.

    The caller rotates the acting seat to zero. A trailing (0, None) represents
    a pending live choice. No future opponent cards enter the yielded inputs.
    """
    remaining = set(hand)
    played = set()
    won = [0] * 4
    for i, (p, card) in enumerate(records):
        if p == 0:
            trick = records[i - i % 4 : i]
            if card is not None and card not in legal_cards(remaining, trick, trump):
                raise ValueError(f"Illegal recorded move {i + 1} ({card})")
            yield (
                i,
                card,
                dict(
                    context,
                    hand=sorted(remaining),
                    played=sorted(played),
                    played_records=records[:i],
                    trick=trick,
                    tricks_won=won.copy(),
                    seat=0,
                    leader=records[i - i % 4][0],
                    trump=trump,
                    voids={},
                    open_hands={s: sorted(h - played) for s, h in open_hands.items()},
                ),
            )
            if card is None:
                return
            remaining.remove(card)
        played.add(card)
        if i % 4 == 3:
            won[trick_winner(records[i - 3 : i + 1], trump)] += 1


def review_comparison(row, best):
    """Describe uncertainty against the recommendation on common draws only."""
    same = row is best or (
        row.get("representative") is not None
        and row["representative"] == best.get("representative")
    )
    gap = 0 if same else row.get("paired_gap")
    count = row.get("paired_samples") or 0
    se = 0 if same else row.get("paired_se")
    paired = same or (gap is not None and (count > 0 or bool(row.get("exact"))))
    contender = same or row.get("contender", True)
    return dict(
        paired_gap=gap,
        paired_samples=count,
        paired_se=se,
        paired_stage=row.get("paired_stage"),
        paired=paired,
        contender=contender,
        unresolved=not same and (not paired or contender or se is None),
    )


def _review_decision(index, card, ranked, hindsight):
    """Keep simulated public estimates separate from revealed-deal comparisons."""
    best = ranked[0] if ranked else {}
    chosen = next((row for row in ranked if row["card"] == card), {})
    if chosen.get("representative") and chosen["representative"] == best.get(
        "representative"
    ):
        best = chosen
    fixed = next((row for row in hindsight if row["card"] == card), {})
    played_score = fixed.get("expected_score")
    best_score = hindsight[0]["expected_score"] if hindsight else None

    def difference(rows, played, comparison):
        if not played:
            return None
        if comparison["paired"]:
            return comparison["paired_gap"]
        # Older estimates give only a descriptive difference.
        return rows[0]["expected_score"] - played["expected_score"]

    comparison = review_comparison(chosen, best)
    gap = difference(ranked, chosen, comparison)
    known = review_comparison(fixed, hindsight[0]) if fixed else {}
    return {
        "record_index": index,
        "trick_number": index // 4 + 1,
        "chosen_card": card,
        "recommendations": ranked,
        "best_card": best.get("card"),
        "chosen_expected_value": chosen.get("expected_value"),
        "best_expected_value": best.get("expected_value"),
        "regret_estimate": gap,
        "chosen_expected_score": chosen.get("expected_score"),
        "best_expected_score": best.get("expected_score"),
        "chosen_positive_probability": chosen.get("positive_probability"),
        "best_positive_probability": best.get("positive_probability"),
        "score_gap": gap,
        **comparison,
        "hindsight_ranking": hindsight,
        "chosen_hindsight_score": played_score,
        "best_hindsight_score": best_score,
        "hindsight_gap": difference(hindsight, fixed, known),
        "hindsight_paired": known.get("paired", False),
        "hindsight_unresolved": known.get("unresolved", True),
    }


def analyse_recorded_game(
    game, time_budget_per_move=REVIEW_CARD_SECONDS, seed=20261226, progress=None
):
    """Reanalyse every decision by seat 0 from the recorded public history.

    Reconstructs the acting player's remaining hand, current trick, completed
    tricks and void information at each historical decision. Hidden hands are
    sampled from what was knowable at that moment. When every card is known
    after play, run a separate timed search on that deal. Each perspective
    receives time_budget_per_move seconds.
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
    leftovers = review_remaining(game)
    turns = replay_cards(
        records,
        hand,
        trump=trump,
        open_hands=revealed,
        contract=contract,
        target=target,
        declarer=declarer,
        partner=partner,
        bids=game.get("bids", []),
        dealer=dealer,
        turned_card=turned,
        declaration=declaration,
        miserie_players=multi,
        exchange=exchange,
        refused=refused,
    )
    results = []
    for index, card, inputs in turns:
        search = dict(
            inputs,
            samples=1,
            seed=seed + index,
            time_budget_seconds=time_budget_per_move,
            focus=card,
        )
        ranked = recommend(**search)
        fixed = review_hands(records, leftovers, index)
        hindsight = recommend(**search, fixed_hands=fixed) if fixed is not None else []
        results.append(_review_decision(index, card, ranked, hindsight))
        if progress is not None:
            progress(len(results), len(records) // 4)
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
    contract_ranks=False,
    fixed_hands=None,
    profile=None,
    *,
    cancel=None,
    exhaust_candidates=False,
    adaptive_auction=None,
    focus=None,
):
    """Compare legal bids for seat zero with the native Monte Carlo engine.

    focus is the played label including trump, e.g. "Solo NT".
    exhaust_candidates is reserved for exhaustive validation. Use the same
    native default for either view. adaptive_auction=False selects the old shortlist.
    For postgame review only, fixed_hands supplies all four pre-exchange hands.
    Pass a fresh search_cancel_token() to interrupt this request with SearchCancelled.
    """
    _check_cancel(cancel)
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
    observation = Observation(
        hand=sorted(hand),
        dealer=dealer,
        turned_card=turned_card,
        bids=_bids(bids),
        phase=phase,
        declaration=base if troel_overcall else None,
    )
    config = SearchConfig(
        time_budget_ms=_remaining_ms(started, time_budget),
        seed=int(seed),
        contract_ranks=contract_ranks,
        exhaust_candidates=exhaust_candidates,
        fixed_hands=fixed_hands,
    )
    results = _evaluate(
        observation,
        config,
        profile,
        cancel,
        adaptive_auction=adaptive_auction,
        focus=focus,
    )
    if phase == "ask_alone":
        # Decline has zero standalone cost and shares every acceptance draw.
        paired = results[0].pop("decline_comparison", {})
        results.insert(
            0,
            dict(
                action="Redeal",
                trump=None,
                expected_score=0,
                success_probability=0,
                positive_probability=0,
                exact=True,
                standard_error=0,
                effective_samples=0,
                evaluated_samples=0,
                tree_visits=0,
                elapsed_ms=0,
                initial_score=None,
                initial_samples=0,
                confirmed=None,
                samples=0,
                elapsed_seconds=0,
                stands_probability=None,
                contract_probability=None,
                contract_expected_score=None,
                contract_samples=0,
                confirmation_samples=0,
                **paired,
            ),
        )
        # Native bidding already returns the policy ranking. Only this
        # deterministic option is added here. Decline wins a zero tie.
        if results[1]["expected_score"] > 0:
            results.reverse()
    _check_cancel(cancel)
    return results
