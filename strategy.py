"""Manual rules, scoring, review and the native Wiezen simulation interface."""

from __future__ import annotations

import math
import time
from concurrent.futures import CancelledError as SearchCancelled
from dataclasses import dataclass

import rules
from rules import codec

_BUILD_INSTRUCTIONS = (
    "Wiezen requires the current Rust engine for play, scoring and simulations. "
    "Run `uv sync --locked --reinstall-package wiezen-assistant` "
    "in the project root and restart the app."
)
_NATIVE_API_VERSION = 17
REVIEW_CARD_SECONDS = 10

_native_error = None
try:
    import wiezen_core
except (ImportError, OSError) as exc:
    # Preserve the loader error while allowing read-only archive access.
    _native_error = exc
    _rust_core = None
else:
    _rust_core = wiezen_core._wiezen_core

SUITS = rules.SUITS
RANKS = rules.RANKS
DECK = getattr(codec, "DECK", [])
CARD_RANK = getattr(codec, "RANK", {})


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
        "contract_info",
        "contract_utility_fast",
        "score_game_fast",
        "legal_cards",
        "trick_winner",
        "replay_prefix",
        "grade_review",
        "PublicCursor",
        "payouts_fixed",
        "auction_view",
        "validate_auction",
        "after_withdrawal",
        "validate_position",
        "possible_cards",
        "turned_cards",
        "declarations",
        "manual_request",
        "declaration",
        "partner_lead",
        "forced_opening",
    )
    loaded = getattr(_rust_core, "API_VERSION", None)
    if loaded is not None and loaded != _NATIVE_API_VERSION:
        raise RuntimeError(
            f"This server loaded Rust API {loaded}. Wiezen needs API {_NATIVE_API_VERSION}. "
            "If you already rebuilt the engine, restart the Streamlit server. "
            "Refreshing the browser keeps the old engine loaded. Otherwise run "
            "`uv sync --locked --reinstall-package wiezen-assistant` and restart Streamlit."
        )
    if (
        loaded is None
        or not hasattr(_rust_core, "cards")
        or not callable(
            getattr(getattr(_rust_core, "PublicCursor", None), "coordinates", None)
        )
        or any(not callable(getattr(_rust_core, name, None)) for name in required)
    ):
        raise RuntimeError(_BUILD_INSTRUCTIONS)
    if (
        getattr(_rust_core, "AUCTION_POLICY", None) != "selective_vraag_v2_meegaan_v1"
        or getattr(_rust_core, "RANK_GROUPING", None) != "winning_signals_v2"
        or getattr(_rust_core, "PAIRED_REVIEW", None) != 1
    ):
        raise RuntimeError(
            f"Rebuild the engine for Vraag and card signalling. {_BUILD_INSTRUCTIONS}"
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
    observation,
    config,
    profile,
    cancel,
    *,
    adaptive_auction=None,
    focus=None,
    ordered_auction=False,
):
    native = require_native()
    evaluate = native.evaluate
    options = {} if cancel is None else {"cancel": cancel}
    if ordered_auction:
        if getattr(native, "ORDERED_AUCTION", None) != "ordered_outer_v2":
            raise RuntimeError(
                f"Rebuild for ordered auction evidence. {_BUILD_INSTRUCTIONS}"
            )
        options["ordered_auction"] = True
    if focus is not None:
        options["focus"] = focus
    if adaptive_auction is not None:
        options["adaptive_auction"] = adaptive_auction
    return evaluate(observation, config, profile, **options)


def legal_cards(hand, trick, trump):
    """Follow suit when possible. Trump affects trick strength only."""
    native = require_native()
    lead = codec.card_id(trick[0][1]) if trick else None
    return [DECK[i] for i in native.legal_cards(codec.ids(list(hand)), lead)]


def _seat(seat):
    if type(seat) is not int or seat not in range(4):
        raise ValueError(f"Invalid seat {seat!r}")
    return seat


def _hands(hands):
    return codec.hands({_seat(p): list(cards) for p, cards in hands.items()})


def trick_winner(trick, trump):
    """Return the leading seat, including for a partially played trick."""
    return require_native().trick_winner(
        codec.records([(_seat(p), card) for p, card in trick]), trump
    )


def _byte(value):
    """Reject booleans and out-of-range integers before PyO3 coercion."""
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError(f"Expected an unsigned byte, got {value!r}")
    return value


def contract_utility(contract, target, side_tricks, declarer_tricks):
    """Per-opponent utility for the declaring side."""
    return require_native().contract_utility_fast(
        contract, _byte(target), _byte(side_tricks), _byte(declarer_tricks)
    )


def score_game(
    contract, target, tricks_won, declarer, partner=None, miserie_players=None
):
    """Return the automatic zero-sum settlement for one completed game.

    contract_utility is expressed in points per opponent. In a solo contract,
    the declarer receives three times that amount and each opponent pays it.
    In partnerships the unit is each seat's gain or loss. Simultaneous
    Piccolo or Miserie is settled individually and has no common utility.
    """
    players = [_seat(p) for p in miserie_players or ()]
    utility, changes = require_native().score_game_fast(
        contract,
        _byte(target),
        [_byte(n) for n in tricks_won],
        _seat(declarer),
        None if partner is None else _seat(partner),
        players or None,
    )
    declarer_tricks = tricks_won[declarer]
    side_tricks = declarer_tricks + (tricks_won[partner] if partner is not None else 0)
    return {
        "contract": contract,
        "target": target,
        "declarer": declarer,
        "partner": partner,
        "side_tricks": side_tricks,
        "declarer_tricks": declarer_tricks,
        "utility_per_opponent": utility,
        "score_changes": changes,
        **({"miserie_players": players} if len(players) > 1 else {}),
    }


def _check_position(
    records,
    trick,
    tricks_won,
    seat,
    leader,
    trump,
    contract,
    target,
    declarer,
    partner,
    hand=None,
):
    """Match the ordered public record to the current position."""
    _seat(leader)
    _seat(seat)
    for player, _ in records:
        _seat(player)
    encoded = codec.records(records)
    prefix = require_native().replay_prefix(
        encoded,
        records[0][0] if records else leader,
        trump,
        contract,
        _byte(target),
        _seat(declarer),
        None if partner is None else _seat(partner),
        hand,
    )
    if trick != records[prefix["trick_start"] :]:
        raise ValueError(
            "Current trick must be the incomplete suffix of played_records"
        )
    if list(tricks_won) != prefix["won"] or any(type(n) is not int for n in tricks_won):
        raise ValueError("Trick totals disagree with played_records")
    if leader != prefix["lead"] or seat != prefix["actor"]:
        raise ValueError("Acting seat or leader disagrees with played_records")
    return encoded, {p: set(suits) for p, suits in enumerate(prefix["voids"])}


def partner_lead(hand, contract):
    return DECK[require_native().partner_lead(codec.mask(list(hand)), contract)]


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayState:
    """Public contract and ordered plays. Rust derives the trick, leader and totals."""

    seat: int
    played_records: list[tuple[int, int]]
    trump: str | None
    voids: dict[int, list[str]]
    contract: str
    target: int
    declarer: int
    partner: int | None
    miserie_players: list[int] | None
    open_hands: dict[int, int]
    exchange: tuple[int, int, int] | None
    refused: list[tuple[int, int]]


@dataclass(frozen=True, slots=True, kw_only=True)
class Observation:
    """The acting seat's private hand and the information available at this turn."""

    hand: int
    dealer: int | None
    turned_card: int | None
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
    fixed_hands: dict[int, int] | None = None


def _remaining_ms(started, seconds):
    """Charge validation and argument preparation to the same decision clock."""
    return max(1, int((seconds - (time.perf_counter() - started)) * 1000))


def _play_observation(
    holding,
    encoded,
    seat,
    trump,
    voids,
    contract,
    target,
    declarer,
    partner,
    dealer,
    turned_card,
    bids,
    declaration,
    miserie_players,
    open_hands,
    exchange,
    refused,
):
    return Observation(
        hand=holding,
        dealer=dealer,
        turned_card=codec.card_id(turned_card) if turned_card is not None else None,
        bids=rules.bid_records(bids),
        phase="play",
        declaration=declaration,
        play=PlayState(
            seat=seat,
            played_records=encoded,
            trump=trump,
            voids={p: sorted(suits) for p, suits in voids.items()},
            contract=contract,
            target=target,
            declarer=declarer,
            partner=partner,
            miserie_players=[_seat(p) for p in miserie_players or ()] or None,
            open_hands=_hands(open_hands or {}),
            exchange=(
                codec.card_id(exchange[0]),
                codec.card_id(exchange[1]),
                _seat(exchange[2]),
            )
            if exchange
            else None,
            refused=[(codec.card_id(c), _seat(p)) for c, p in refused or ()],
        ),
    )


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
    ordered_auction=False,
):
    """Monte Carlo recommendation with a wall-clock budget.

    `samples` hints at the initial batch size. The wall clock takes priority.
    Candidate cards share each completed sampled deal, reducing
    variance in comparisons. Simulated Rust seats search using their own hand and public facts.
    Expected value is signed for the acting side. Success probability measures
    contract fulfillment. In simultaneous Piccolo or Miserie these refer to the actor's
    personal score and chance of a positive settlement. The expected_score and
    positive_probability fields always describe the actor's personal settlement.
    ordered_auction opts into the experimental Rust auction likelihood.
    Pass focus as the played card in review, including forced moves.
    Set exhaust_candidates only for all-action validation. Normally
    the lowest equivalent private card represents each same-suit run after
    skipping completed tricks. Public cards and the current trick stay distinct.
    A winning run containing the highest live card in its suit is evaluated
    card by card in second and third hand, before another player responds.
    The experimental contract_ranks option uses strict adjacency instead.
    All legal cards are returned. Only representatives count as evaluations.
    For postgame review only, fixed_hands maps each seat to its remaining
    hand mask. Future actors still search from their own information.
    Pass a fresh search_cancel_token() to interrupt this request with SearchCancelled.
    """
    _check_cancel(cancel)
    started = time.perf_counter()
    if (
        type(samples) is not int
        or samples < 1
        or not math.isfinite(time_budget_seconds)
        or time_budget_seconds <= 0
    ):
        raise ValueError("Provide positive sample count and time budget")
    if dealer is not None:
        _seat(dealer)
    native = require_native()
    if contract is None or target is None:
        info = native.contract_info(
            "Vraag" if contract is None else contract,
            None if target is None else _byte(target),
            joined=partner is not None,
        )
        contract, target = info["contract"], info["target"]
    holding = codec.mask(list(hand))
    played_records = [tuple(row) for row in played_records]
    trick = [tuple(row) for row in trick]
    if declaration is not None:
        label, caller, identified = declaration
        declaration = (
            label,
            _seat(caller),
            None if identified is None else _seat(identified),
        )
    encoded, observed = _check_position(
        played_records,
        trick,
        tricks_won,
        seat,
        leader,
        trump,
        contract,
        target,
        declarer,
        partner,
        holding,
    )
    for p, suits in voids.items():
        observed[_seat(p)].update(suits)
    voids = observed
    codec.position(holding, codec.mask(list(played)), encoded, seat)
    # Rust validates public ownership, open declarers and exchange evidence.
    if not hand:
        _check_cancel(cancel)
        return []
    observation = _play_observation(
        holding,
        encoded,
        seat,
        trump,
        voids,
        contract,
        target,
        declarer,
        partner,
        dealer,
        turned_card,
        bids,
        declaration,
        miserie_players,
        open_hands,
        exchange,
        refused,
    )
    config = SearchConfig(
        time_budget_ms=_remaining_ms(started, time_budget_seconds),
        seed=int(seed or 0),
        min_samples=samples,
        exhaust_candidates=exhaust_candidates,
        contract_ranks=contract_ranks,
        fixed_hands=fixed_hands,
    )
    rows = _evaluate(
        observation,
        config,
        profile,
        cancel,
        focus=codec.card_id(focus) if focus is not None else None,
        ordered_auction=ordered_auction,
    )
    for row in rows:
        row["card"] = DECK[row["card"]]
        if "representative" in row:
            row["representative"] = DECK[row["representative"]]
    _check_cancel(cancel)
    return rows


def review_remaining(record):
    """Unplayed cards by seat when a manual record identifies every hand."""
    if record.get("remaining") is not None:
        return record["remaining"]
    records = record["played_records"]
    if len(records) == 52 or not record.get("open_hands"):
        return None
    # Archives remain readable without inferring an unknown fourth hand.
    try:
        cards = require_native().cards
    except RuntimeError:
        return None
    exposed = {int(p): list(h) for p, h in record["open_hands"].items()}
    exposed[0] = record["hand"]
    if len(exposed) < 3:
        return None
    hands = cards.hands(exposed)
    played = cards.mask([c for _, c in records])
    unseen = cards.unseen([played, *hands.values()])
    return {
        p: sorted(cards.remaining(hands[p], played) if p in hands else unseen)
        for p in range(4)
    }


def review_positions(records, remaining):
    return require_native().cards.timeline(
        codec.records([tuple(row) for row in records]),
        codec.hands({int(p): list(h) for p, h in (remaining or {}).items()}),
    )


def exchange_advice(
    hand, dealer, turned, players, refused, pending, *, seed, seconds, fixed_hands=None
):
    """One native comparison of the complete menu before any cards are played."""
    native = require_native()
    return native.review_exchange(
        codec.mask(hand),
        dealer,
        codec.card_id(turned),
        players,
        codec.records([(p, c) for c, p in refused]),
        codec.card_id(pending) if pending else None,
        seed,
        round(seconds * 1000),
        fixed_hands,
    )


def fixed_view(hands, actor, dealer, undo_exchange):
    if undo_exchange:
        turned, requested, owner = undo_exchange
        hands = codec.restore(
            hands, dealer, codec.card_id(turned), codec.card_id(requested), owner
        )
    return {(p - actor) % 4: h for p, h in enumerate(hands)}


def replay_cards(records, hand, *, trump, open_hands, display_only=False, **context):
    """Yield the actor's private hand and public prefix before each play.

    The caller rotates the acting seat to zero. A trailing (0, None) represents
    a pending live choice. No future opponent cards enter the yielded inputs.
    """
    if not records:
        return
    initial = _play_observation(
        codec.mask(list(hand)), [], 0, trump, {}, open_hands=open_hands, **context
    )
    cursor = require_native().PublicCursor(initial, records[0][0])
    start = 0
    for i, (p, card) in enumerate(records):
        if p == 0:
            frame = cursor.before(
                codec.records(records[start:i]),
                codec.card_id(card) if card is not None else None,
            )
            start = i + 1
            # Coaching notes need the current trick and trump. Only searches
            # need the complete prefix and formatted private and exposed hands.
            trick = records[i - i % 4 : i]
            if display_only:
                yield i, card, frame, dict(trick=trick, trump=trump)
                continue
            yield (
                i,
                card,
                frame,
                dict(
                    context,
                    hand=sorted(codec.labels(frame["hand"])),
                    played=sorted(codec.labels(frame["played"])),
                    played_records=records[:i],
                    trick=trick,
                    tricks_won=frame["won"],
                    seat=0,
                    leader=records[i - i % 4][0],
                    trump=trump,
                    voids={},
                    open_hands={
                        # A partial exposed hand stays as recorded. A turned
                        # card can be public without belonging to this field.
                        seat: sorted(codec.remaining(mask, frame["played"]))
                        for seat, mask in initial.play.open_hands.items()
                    },
                ),
            )


def review_comparison(row, best):
    """Read the recorded comparison, including archives predating native labels."""
    if "paired" in row and "unresolved" in row:
        return {
            key: row.get(key)
            for key in (
                "paired_gap",
                "paired_samples",
                "paired_se",
                "paired_stage",
                "paired",
                "contender",
                "unresolved",
            )
        }
    # Legacy display only. Never feed an inferred comparison back into grading.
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
    ordered_auction=False,
):
    """Compare legal bids for seat zero with the native Monte Carlo engine.

    ordered_auction opts into the experimental Rust auction likelihood.
    focus is the played label including trump, e.g. "Solo NT".
    exhaust_candidates is reserved for exhaustive validation. Use the same
    native default for either view. adaptive_auction=False selects the old shortlist.
    For postgame review only, fixed_hands maps each seat to its pre-exchange hand mask.
    Pass a fresh search_cancel_token() to interrupt this request with SearchCancelled.
    """
    _check_cancel(cancel)
    started = time.perf_counter()
    if not math.isfinite(time_budget) or time_budget <= 0:
        raise ValueError("Provide a positive auction search budget")
    require_native()
    holding = codec.mask(list(hand))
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
        hand=holding,
        dealer=dealer,
        turned_card=codec.card_id(turned_card) if turned_card is not None else None,
        bids=rules.bid_records(bids),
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
        ordered_auction=ordered_auction,
        focus=focus,
    )
    _check_cancel(cancel)
    return results
