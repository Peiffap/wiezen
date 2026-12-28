"""On-demand review and portable exports of a single completed deal."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import streamlit as st

import game_history
import practice_review
import rules
import strategy

GUIDE = """Seat 0 is you. Seats increase clockwise. H, C, D and S mean hearts,
clubs, diamonds and spades. Each trick lists plays in order.

The estimates come from bounded Monte Carlo search. Points are your expected
change on the leaderboard. Positive is the chance you gain points. The gap
is the estimated difference between the top option and your choice. Small
differences can be sampling noise. Gaps across decisions cannot be added
to predict a different final score.

For bids, stands measures how often your bid survives the auction. Success
and points if standing are conditional on that outcome. Rechecked bids
compete on a fresh set of deals. Initial-only bids did not reach that
round. Each stage has its own sample count and uncertainty. For card play,
contract success refers to the declaring side. Effective samples account for
unequal weights. A pruned option received fewer trials in live analysis.
Deep review compares every legal card on the same simulated deals.
Private cards in one suit share an estimate if every intervening rank
is also private in your hand or was played in a completed trick. A public
card in hand breaks the run. Shared trial counts describe the same work.
Hindsight repeats the search on the actual deal when all four hands can be
reconstructed. SE is the estimated standard error in points. Zero samples
for a card means its payout was determined without simulation. Elapsed time
and tree visits describe the search, so do not sum them across options.
Earlier logs can show contract units instead of seat points.
A dash means the estimate was unavailable or inapplicable."""

TABLE_RULES = """Deal 13 cards each, aces high. Follow suit if possible. Otherwise
any card is legal. The highest trump wins, or the highest card of the led
suit if no trump was played. The winner leads next. Stop recording after
the first completed trick that fixes every payout. A failed co-declarer
continues playing while another result is unresolved.

The dealer's last card is public before declarations. Three aces force Troel,
four Troela. Only if the contract stands does the partner reveal themselves.
They must lead the fourth ace for Troel or the highest heart outside the
caller's hand for Troela. That lead establishes trump.

Bids start left of the dealer. Vraag invites the three others clockwise
until someone joins or raises. A pass applies only to the current bid.
Each new bid or turned-suit upgrade reopens all three other seats. A join
or match uses a turn without reopening bidding. Solo slim closes bidding.
After three consecutive refusals of Vraag, the asker can
accept Vraag alone or redeal. A passed-out deal scores zero. Abondance can
match the current level only by switching to the turned suit. Up to three
players may share Piccolo, closed Miserie or open Miserie of the same kind.
Open Miserie supersedes closed bids and exposes hands before play. Only
a dealer playing closed Miserie may exchange the turned card. A co-declarer
may refuse, revealing ownership. The dealer may ask again, keep or withdraw.

Low to high — Vraag / Meegaan, Abondance 9, Piccolo, Abondance 10, Miserie,
Abondance 11, Abondance 12, Troel / Troela, Miserie op tafel, Solo, Solo slim."""

PROMPT = """Review this Wiezen deal from seat 0. Start with the bids and plays
where a different choice looks most valuable. Reconstruct what was public
at each turn, keeping any Troel partner anonymous during bidding. Explain
which cards, voids, contract risks and scoring incentives matter. Discuss
uncertainty and suggest a practical rule of thumb for each close decision.
When a record ends early, keep unobserved cards unknown. Use a complete
deal only in a separate hindsight section."""


def _bid_turns(game):
    bids = game.get("bids") or []
    for i, bid in enumerate(bids):
        if bid["seat"] == 0:
            yield i, "auction"
    if bids and game.get("contract") == "Vraag alleen" and game.get("declarer") == 0:
        yield len(bids), "ask_alone"


def _declaration(game):
    if game.get("declaration"):
        return game["declaration"][:2]
    for seat, name in (game.get("declarations") or {}).items():
        if name.startswith("Troel"):
            return name.split()[0], int(seat)
    if game.get("contract") in ("Troel", "Troela"):
        return game["contract"], game["declarer"]
    return None, None


def deep_review(game, bid_seconds, move_seconds, progress):
    """Return a replacement record only after every requested simulation succeeds."""
    strategy.require_native()
    turns = list(_bid_turns(game))
    nplays = len(game.get("played_records", [])) // 4
    seed = 20261226
    auction = []
    remaining = strategy.review_remaining(game)
    known = remaining is not None or len(game["played_records"]) == 52
    if turns:
        dealer = game["dealer"]
        hand = game.get("pre_exchange_hand")
        if game.get("exchange") and not hand:
            raise ValueError("The original bidding hand is missing from this exchange.")
        if not game.get("turned_card"):
            raise ValueError("Auction review requires the dealer's turned card.")
        contract, caller = _declaration(game)
        fixed = strategy.review_hands(
            game["played_records"],
            remaining,
            0,
            dealer=dealer,
            undo_exchange=game.get("exchange"),
        )
        for done, (i, phase) in enumerate(turns):
            progress(
                done, len(turns) + nplays, f"Reviewing bid {done + 1} of {len(turns)}"
            )
            inputs = dict(
                dealer=dealer,
                turned_card=game["turned_card"],
                bids=game["bids"][:i],
                phase=phase,
                bid_order=[(dealer + n) % 4 for n in range(1, 5)],
                time_budget=bid_seconds,
                seed=seed + i,
                troel_overcall=bool(contract),
                base_contract=contract,
                base_declarer=caller,
                base_partner=None,
            )
            original = hand or game["hand"]
            advice = strategy.auction_tree_advice(original, **inputs)
            bid = dict(bid_index=i, phase=phase, advice=advice)
            if fixed is not None:
                bid["hindsight_ranking"] = strategy.auction_tree_advice(
                    original, **inputs, fixed_hands=fixed
                )
            auction.append(bid)

    def play_progress(done, total):
        progress(
            len(turns) + done, len(turns) + total, f"Reviewed {done} of {total} plays"
        )

    play_progress(0, nplays)
    plays = strategy.analyse_recorded_game(
        game, time_budget_per_move=move_seconds, seed=seed, progress=play_progress
    )
    return {
        **game,
        "posthoc_analysis": plays,
        "posthoc_perspective": "actor",
        "posthoc_auction": auction,
        "review_settings": dict(
            bid_seconds=bid_seconds,
            move_seconds=move_seconds,
            fixed_deal=known,
            seed=seed,
            completed_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
    }


def _text(value):
    if value is None:
        return "—"
    return re.sub(r"([\\|`*_<>\[\]])", r"\\\1", " ".join(str(value).split()))


def _table(headers, rows):
    def line(values):
        return "| " + " | ".join(map(_text, values)) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *map(line, rows)])


def _bid(item):
    action = item.get("action") or item.get("contract", "—")
    if action.startswith("Abondance") or action == "Solo":
        return f"{action} ({item.get('trump') or 'no trump'})"
    return action


def scoring_guide(game):
    """Derive payouts from the same table as the engine, including zero and sweeps."""
    contract = game["contract"]
    target = rules.TARGETS.get(contract)
    if target is None:
        return "No scoring guide is available for this recorded contract."
    if contract in rules.MULTI:
        stake = strategy.contract_utility(contract, target, target, target)
        return (
            f"Each {contract} declarer must take exactly {target} trick{'s' if target != 1 else ''}. "
            f"Success earns {stake} points from each other seat. Failure pays {stake} to each. "
            "Add all declarers' settlements, including transfers between declarers."
        )
    partnership = game.get("partner") is not None or len(game.get("side") or []) == 2
    subject = "The partners together" if partnership else "The declarer"
    goal = f"{subject} must take at least {target} tricks."
    if partnership:
        scale = (
            "Each partner scores the amount shown. Each defender scores the opposite."
        )
    else:
        scale = "The amounts are the declarer's total. Each defender scores the opposite divided by three."
    payouts = [
        _points(
            strategy.contract_utility(contract, target, t, t)
            * (1 if partnership else 3),
            0,
        )
        for t in range(14)
    ]
    if len(set(payouts)) == 2:
        return f"{goal} Success scores {payouts[-1]} and failure scores {payouts[0]}. {scale}"
    return f"{goal} {scale}\n\n" + _table(
        ["Tricks", *range(14)], [["Points", *payouts]]
    )


def _summary(game):
    names = game_history.player_names(game)
    declarers = game.get("miserie_players") or [game["declarer"]]
    side = ", ".join(_text(names[p]) for p in declarers)
    if game.get("partner") is not None:
        side += " + " + _text(names[game["partner"]])
    target = game.get("target", rules.TARGETS.get(game["contract"]))
    tricks = game.get("tricks_won") or [None] * 4
    changes = (
        strategy.cumulative_scores([game])
        if game.get("score_changes") or game.get("tricks_won")
        else [None] * 4
    )
    return (
        f"**{_text(game['contract'])}** · {side} · Target {_text(target)} · "
        f"Trump {_text(game.get('trump') or 'none')}\n\n"
        + (
            f"All payouts were fixed after {sum(tricks)} trick{'s' if sum(tricks) != 1 else ''}. "
            + (
                "The unplayed cards can be reconstructed for hindsight.\n\n"
                if game.get("review_settings", {}).get("fixed_deal")
                else "Full-deal hindsight is unavailable.\n\n"
            )
            if game.get("ended_early")
            else ""
        )
        + _table(
            ["Seat", "Player", "Tricks", "Points"],
            [[p, names[p], tricks[p], _points(changes[p], 0)] for p in range(4)],
        )
    )


def _deal(game):
    lines = [
        f"Dealer seat {_text(game.get('dealer'))} · Turned card {_text(game.get('turned_card'))} · Opening seat {_text(game.get('opening_leader'))}",
        "**Your bidding hand**  "
        + " ".join(game.get("pre_exchange_hand") or game.get("hand") or []),
    ]
    declaration, caller = _declaration(game)
    if declaration:
        lines.append(
            f"{declaration} announced by seat {caller}. The partner was anonymous during bidding."
        )
    elif game.get("declarations"):
        lines.append("All four players denied Troel.")
    bids = game.get("bids") or []
    if bids:
        lines.append(
            _table(
                ["Bid", "Seat", "Action"],
                [[i, bid["seat"], _bid(bid)] for i, bid in enumerate(bids, 1)],
            )
        )
    if game.get("contract") == "Vraag alleen":
        lines.append(f"Seat {game['declarer']} accepted the unjoined Vraag.")
    for seat, hand in (game.get("open_hands") or {}).items():
        lines.append(f"Exposed before play by seat {seat} · " + " ".join(hand))
    for card, seat in game.get("refused") or []:
        lines.append(f"Seat {seat} refused the request for {card}.")
    if game.get("dealer_withdrew"):
        lines.append("The dealer withdrew from closed Miserie.")
    if game.get("exchange"):
        turned, card, seat = game["exchange"]
        lines.append(f"The dealer gave {turned} to seat {seat} for {card}.")
        lines.append("**Your playing hand**  " + " ".join(game["hand"]))
    records = game.get("played_records") or []
    if records:
        rows = []
        for i in range(0, len(records), 4):
            trick = records[i : i + 4]
            winner = (
                strategy.trick_winner(trick, game.get("trump"))
                if len(trick) == 4
                else None
            )
            rows.append(
                [i // 4 + 1, " → ".join(f"{p} {card}" for p, card in trick), winner]
            )
        lines.append(_table(["Trick", "Plays by seat", "Winner"], rows))
    return "\n\n".join(lines)


def _points(value, digits=2):
    return f"{value:+.{digits}f}" if value is not None else None


def _pct(value):
    return f"{value:.1%}" if value is not None else None


@dataclass
class Comparison:
    title: str
    chosen: str | None
    top: str
    gap: float | None
    points: bool
    table: str
    explanation: str

    def summary(self):
        gap = f"{self.gap:.2f}" if self.gap is not None else None
        return [
            self.title,
            self.chosen,
            self.top,
            gap,
            "points" if self.points else "units",
        ]


def _compare(title, chosen, rows, kind, multi=False):
    bid = kind == "bid"
    # Older exports recorded one simulated outcome with tricks by seat.
    legacy_hindsight = kind == "hindsight" and "expected_score" not in rows[0]
    score = "score" if legacy_hindsight else "expected_score"
    personal = all(row.get(score) is not None for row in rows)
    if not personal:
        score = "utility" if legacy_hindsight else "expected_value"
    options = sorted(
        rows,
        key=lambda row: (row.get("confirmed") is not False, row.get(score) or 0),
        reverse=True,
    )
    values = {(_bid(r) if bid else r["card"]): r.get(score) for r in options}
    top = next(iter(values))
    if not bid and options[0].get("representative"):
        if any(
            r["card"] == chosen
            and r.get("representative") == options[0]["representative"]
            for r in options
        ):
            top = chosen
    gap = None
    explanation = "The record lacks an estimate for your choice."
    if bid and any(r.get("confirmed") is False and _bid(r) == chosen for r in options):
        explanation = "Your bid was evaluated only in the first round. Its estimate cannot be compared directly with the rechecked bids."
    elif values.get(chosen) is not None and values[top] is not None:
        gap = values[top] - values[chosen]
        if len(values) == 1:
            explanation = "Only one option was evaluated."
        elif gap < 0.005:
            explanation = "Your choice matched the top estimate to within 0.005."
        else:
            explanation = (
                f"The model favoured {_text(top)} over {_text(chosen)} by "
                f"{gap:.2f} {'points' if personal else 'units'}."
            )
            if not legacy_hindsight and personal:
                field = (
                    "success_probability"
                    if bid and "positive_probability" not in options[0]
                    else "positive_probability"
                )
                chosen_row = next(
                    r for r in options if (_bid(r) if bid else r["card"]) == chosen
                )
                if (
                    options[0].get(field) is not None
                    and chosen_row.get(field) is not None
                ):
                    explanation += (
                        f" The estimated chance of gaining points was {_pct(options[0][field])} "
                        f"versus {_pct(chosen_row[field])} for your choice."
                    )
                    if options[0][field] < chosen_row[field]:
                        explanation += " The higher average reflects the size of the wins or losses."
    headers = ["Bid" if bid else "Card", "Points" if personal else "Units"]
    if bid:
        headers.extend(
            [
                "Positive",
                "Stands",
                "Success if standing",
                "Points if standing",
                "Your tricks",
                "Search stage",
                "Trials",
                "Trials standing",
            ]
        )
    elif legacy_hindsight:
        headers.append("Tricks by seat")
    else:
        headers.extend(
            [
                "Positive",
                "Contract success",
                "Trials",
                "Effective",
                "Pruned",
                "Representative",
            ]
        )
    diagnostics = any("standard_error" in r or "tree_visits" in r for r in options)
    if diagnostics:
        headers.extend(["SE (points)", "Elapsed (ms)", "Tree visits"])
    data = []
    for r in options:
        option = _bid(r) if bid else r["card"]
        row = [option, _points(r.get(score))]
        success = _pct(r.get("success_probability"))
        if bid:
            row.extend(
                [
                    _pct(r.get("positive_probability", r.get("success_probability")))
                    if personal
                    else None,
                    _pct(r.get("stands_probability")),
                    _pct(r.get("contract_probability")),
                    _points(r.get("contract_expected_score")),
                    round(r["expected_tricks"], 2)
                    if r.get("expected_tricks") is not None
                    else None,
                    {True: "Rechecked", False: "Initial"}.get(
                        r.get("confirmed"), "Single"
                    ),
                    r.get("samples"),
                    r.get("contract_samples"),
                ]
            )
        elif legacy_hindsight:
            row.append(" / ".join(map(str, r.get("tricks_won") or [])))
        else:
            row.extend(
                [
                    _pct(r.get("positive_probability")) or (success if multi else None),
                    None if multi else success,
                    r.get("samples"),
                    r.get("effective_samples"),
                    r.get("pruned_early"),
                    r.get("representative"),
                ]
            )
        if diagnostics:
            error = r.get("standard_error")
            elapsed = r.get("elapsed_ms")
            row.extend(
                [
                    f"{error:.3f}" if error is not None else None,
                    round(elapsed, 1) if elapsed is not None else None,
                    r.get("tree_visits"),
                ]
            )
        data.append(row)
    return Comparison(
        title, chosen, top, gap, personal, _table(headers, data), explanation
    )


def _reviews(game):
    bids = game.get("bids") or []
    groups = {"Deep review": [], "Live estimates": [], "Full-deal hindsight": []}
    for heading, auction_key, plays_key in (
        ("Deep review", "posthoc_auction", "posthoc_analysis"),
        ("Live estimates", "auction_log", "decision_log"),
    ):
        group = groups[heading]
        for item in game.get(auction_key) or []:
            if not item.get("advice"):
                continue
            i = item["bid_index"]
            if item.get("phase") == "ask_alone":
                title, chosen = "Unjoined Vraag", "Vraag alleen"
            else:
                title = f"Bid {i + 1}"
                chosen = _bid(bids[i]) if i < len(bids) else None
            group.append(_compare(title, chosen, item["advice"], "bid"))
            if item.get("hindsight_ranking"):
                groups["Full-deal hindsight"].append(
                    _compare(title, chosen, item["hindsight_ranking"], "bid")
                )
        if heading == "Live estimates":
            for key, title in (("bid_advice", "Bid"), ("join_advice", "Join")):
                if game.get(key):
                    group.append(_compare(title, None, game[key], "bid"))
        for play in game.get(plays_key) or []:
            title = f"Trick {play['trick_number']}"
            chosen = play["chosen_card"]
            if play.get("recommendations"):
                group.append(
                    _compare(
                        title,
                        chosen,
                        play["recommendations"],
                        "play",
                        bool(game.get("miserie_players")),
                    )
                )
            if play.get("hindsight_ranking"):
                groups["Full-deal hindsight"].append(
                    _compare(
                        title,
                        chosen,
                        play["hindsight_ranking"],
                        "hindsight",
                        bool(game.get("miserie_players")),
                    )
                )
    return {heading: rows for heading, rows in groups.items() if rows}


def _overview(group):
    overview = _table(
        ["Decision", "Your choice", "Top estimate", "Gap", "Scale"],
        [d.summary() for d in group],
    )
    largest = max(
        (d for d in group if d.points and d.gap is not None and d.gap >= 0.005),
        key=lambda d: d.gap,
        default=None,
    )
    if largest:
        return f"**Largest estimated gap · {largest.title}**  \n{largest.explanation}\n\n{overview}"
    return overview


def _note(heading, game):
    settings = game.get("review_settings")
    if heading == "Full-deal hindsight":
        model = (
            "The search repeats continuations on the same deal."
            if settings and settings.get("fixed_deal")
            else "Each alternative shows one possible continuation."
        )
        return f"These estimates use everyone's actual cards, including cards hidden at the time. Each simulated player searches from their own hand and public evidence. {model}"
    if heading == "Deep review" and settings:
        return (
            f"Reviewed {settings['completed_utc']} with {settings['bid_seconds']} seconds per bid "
            f"and {settings['move_seconds']} seconds per play. Each estimate uses your hand and public information available at that turn."
        )
    return "Recorded estimates from the model available at the time."


def export_markdown(game):
    sections = [
        f"# Wiezen · Game {_text(game.get('game_no'))}",
        _summary(game),
        scoring_guide(game),
        "## Table rules",
        TABLE_RULES,
        "## Deal, auction and play",
        _deal(game),
        "## Reading the estimates",
        GUIDE,
    ]
    for heading, group in _reviews(game).items():
        sections.extend([f"## {heading}", _note(heading, game), _overview(group)])
        for d in group:
            sections.extend(
                [f"### {d.title} · You chose {_text(d.chosen)}", d.explanation, d.table]
            )
    sections.extend(["## Suggested follow-up prompt", PROMPT])
    return "\n\n".join(sections) + "\n"


def export_json(game):
    return json.dumps(
        {
            **game,
            "review_guide": GUIDE,
            "follow_up_prompt": PROMPT,
            "table_rules": TABLE_RULES,
            "contract_scoring": scoring_guide(game),
        },
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )


def _run_control(game, index, state, persist):
    st.subheader("Review settings")
    count = len(game.get("played_records") or [])
    nplays = count // 4
    if len(game.get("hand") or []) != 13 or not 0 < count <= 52 or count % 4:
        st.caption(
            "Review requires your 13 cards and complete tricks through settlement."
        )
        return game
    try:
        strategy.require_native()
    except RuntimeError as exc:
        st.caption(f"Simulation unavailable. {exc}")
        return game
    turns = len(list(_bid_turns(game)))
    left, right = st.columns(2)
    bid_seconds = left.slider(
        "Seconds per bid", 1, 120, 45, disabled=not turns, key="review_bid_seconds"
    )
    move_seconds = right.slider(
        "Seconds per play",
        1,
        30,
        strategy.REVIEW_CARD_SECONDS,
        key="review_play_seconds",
    )
    known = count == 52 or strategy.review_remaining(game) is not None
    minutes, seconds = divmod(
        (turns * bid_seconds + nplays * move_seconds) * (2 if known else 1), 60
    )
    st.caption(
        f"Bids {turns} · Plays {nplays} · About {minutes} min {seconds} s plus overhead. "
        + (
            "Each decision gets separate searches for your original perspective and the actual deal. "
            if known
            else ""
        )
        + "A completed review replaces any earlier deep estimates for this game. Live estimates stay intact."
    )
    if not st.button("Run deep review", type="primary", key=f"posthoc_{index}"):
        return game
    bar = st.progress(0)

    def progress(done, total, message):
        bar.progress(done / total, text=message)

    try:
        reviewed = deep_review(game, bid_seconds, move_seconds, progress)
    except Exception as exc:
        st.error(f"Review failed. No changes were saved. {exc}")
        return game
    finally:
        bar.empty()
    updated = list(state.game_history)
    updated[index] = reviewed
    if persist(updated):
        st.success(
            f"Saved the review of {turns} bidding decisions and {len(reviewed['posthoc_analysis'])} plays."
        )
        return reviewed
    return game


def manual_entries(history):
    """Match the original manual import IDs, including log position for repeated games."""
    for index in reversed(range(len(history))):
        game = history[index]
        if game_history.is_scoreboard_start(game):
            continue
        names = game_history.player_names(game)
        if (
            not names
            or not game.get("contract")
            or type(game.get("declarer")) is not int
            or game["declarer"] not in range(4)
        ):
            st.warning(f"Log entry {index + 1} is incomplete or invalid.")
            continue
        key = game.get("review_key")
        if not isinstance(key, str):
            key = None
        if not key and game.get("bids") and game.get("turned_card"):
            try:
                view = practice_review.manual_view(game)
                key = (
                    "import-"
                    + hashlib.sha256(
                        json.dumps([index, view], sort_keys=True).encode()
                    ).hexdigest()
                )
            except (KeyError, TypeError, IndexError, ValueError, AttributeError):
                pass  # Older logs can still have live advice and an export.
        label = f"Manual · Game {game.get('game_no', index + 1)} · {game['contract']} · {names[game['declarer']]} · Entry {index + 1}"
        yield key or f"log-{index}", index, label


def advanced(index, persist):
    state = st.session_state
    game = state.game_history[index]
    with st.expander("Advanced manual analysis"):
        game = _run_control(game, index, state, persist)
        for heading, group in _reviews(game).items():
            st.subheader(heading)
            st.caption(_note(heading, game))
            st.markdown(_overview(group))
            for d in group:
                with st.expander(
                    f"{d.title} · You chose {_text(d.chosen)} · Top estimate {_text(d.top)}"
                ):
                    st.markdown(d.explanation)
                    st.markdown(d.table)
        st.markdown(GUIDE)
    return game


def legacy(stem, record):
    try:
        st.markdown(_summary(record))
        st.markdown(_deal(record))
        downloads(stem, record)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
        st.warning(f"Incomplete manual entry. {exc}")


def archive_report(payload):
    names = payload["names"]
    events = payload["events"]
    lines = [
        f"# Wiezen · {_text(payload['contract'])}",
        f"Dealer seat {payload['dealer']} · Turned card {payload['turned']} · Trump {payload['trump'] or 'none'}",
        "Declaring seats · " + (", ".join(map(str, payload["side"])) or "none"),
        _table(
            ["Seat", "Player", "Tricks", "Points"],
            [
                [p, name, events[-1]["won"][p], _points(payload["scores"][p], 0)]
                for p, name in enumerate(names)
            ],
        ),
        scoring_guide(payload),
        "## Table rules",
        TABLE_RULES,
        "## Deal, auction and play",
        "Your hand after any exchange · " + " ".join(payload["hands"][0]),
        _table(
            ["Turn", "Seat", "Action", "Winner"],
            [
                [event["label"], event["seat"], event["action"], event.get("winner")]
                for event in events[:-1]
            ],
        ),
        "## Reading the estimates",
        GUIDE,
        "## Suggested follow-up prompt",
        PROMPT,
    ]
    return "\n\n".join(lines) + "\n"


def automatic_report(events, run=None):
    sections = [
        "## Selected review" if run else "## Automatic review",
        "Expected points belong to the acting seat. Only completed estimates are included. Revisit flags use player view alone.",
    ]
    if run:
        sections[1] += (
            f" Your decisions were reviewed {run['completed_utc']} with "
            f"{run['bid_seconds']} seconds per bid and {run['move_seconds']} seconds per play. "
            "Other seats retain their original estimates."
        )
    for field, heading in (
        ("analysis", "Player view"),
        ("fixed", "Actual deal · hindsight"),
    ):
        rows = []
        for event in events:
            estimate = event.get(field)
            if estimate:
                rows.append(
                    [
                        event["label"],
                        event["seat"],
                        event["action"],
                        _points(estimate.get("actual")),
                        estimate.get("best"),
                        _points(estimate.get("preferred")),
                        _points(estimate.get("gap")),
                        "Revisit"
                        if field == "analysis" and estimate.get("flag")
                        else "",
                    ]
                )
        if rows:
            sections.extend(
                [
                    f"### {heading}",
                    _table(
                        [
                            "Turn",
                            "Seat",
                            "Choice",
                            "Expected points",
                            "Top",
                            "Top points",
                            "Gap",
                            "Flag",
                        ],
                        rows,
                    ),
                ]
            )
    return "\n\n".join(sections) if len(sections) > 2 else ""


def personal_report(game, run, raw):
    """Project the selected personal run onto the existing manual export fields."""
    auction, plays = [], []
    for turn, saved in zip(practice_review.decisions(game), raw, strict=True):
        fixed = saved.get("fixed", [])
        if turn.card:
            row = strategy._review_decision(
                len(turn.inputs["played_records"]), turn.chosen, saved["rows"], fixed
            )
            plays.append(row)
        else:
            row = dict(
                bid_index=len(turn.inputs["bids"]),
                phase=turn.inputs["phase"],
                advice=saved["rows"],
            )
            if fixed:
                row["hindsight_ranking"] = fixed
            auction.append(row)
        row["seed"] = saved["seed"]
        if fixed:
            row["fixed_seed"] = saved["fixed_seed"]
    return dict(
        posthoc_analysis=plays,
        posthoc_perspective="actor",
        posthoc_auction=auction,
        review_settings=run,
    )


def downloads(stem, record, game=None, results=None, payload=None, *, run=None, raw=()):
    """Build the selected snapshot on demand, outside the polling loop."""

    def selected_record():
        if not run:
            return record
        return {**(record or {}), **personal_report(game, run, raw)}

    def markdown():
        report = (
            export_markdown(selected_record()) if record else archive_report(payload)
        )
        if payload:
            report += "\n" + automatic_report(payload["events"], run)
        return report

    def data():
        if not game:
            return export_json(record)
        snapshot = dict(game, results=results)
        if record:
            return export_json(dict(selected_record(), automatic_review=snapshot))
        return export_json({**snapshot, **(selected_record() or {})})

    st.caption(
        "Exports include names, cards and saved estimates. Check before sharing."
    )
    left, right = st.columns(2)
    left.download_button(
        "Download Markdown report",
        markdown,
        file_name=stem + ".md",
        mime="text/markdown",
        on_click="ignore",
    )
    right.download_button(
        "Download game JSON",
        data,
        file_name=stem + ".json",
        mime="application/json",
        on_click="ignore",
    )
