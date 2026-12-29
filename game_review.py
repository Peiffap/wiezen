"""Saved manual estimates and portable exports for a selected replay."""

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass

import streamlit as st

import game_history
import live_advice
import practice_review
import review_store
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
and points if standing are conditional on that outcome. Search draws show
the initial and recheck counts. A played bid can receive extra comparisons
even outside the shortlist. Trials count the deals behind the displayed
estimate. For card play, contract success refers to the declaring side.
Effective samples account for unequal weights. Each option has its own
sample count. The search can stop spending time on less promising choices.
A paired gap is the engine choice minus the alternative on shared deals.
It can differ from the difference between the two displayed averages.
An unresolved comparison does not establish a clear winner.
Private cards in one suit share an estimate if every intervening rank
is also private in your hand or was played in a completed trick. A public
card in hand breaks the run. Shared trial counts describe the same work.
Hindsight repeats the search on the actual deal when all four hands can be
reconstructed. SE estimates sampling error in points. It does not account
for model bias or prove that a choice is better. Zero samples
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


def _declaration(game):
    if game.get("declaration"):
        return game["declaration"][:2]
    for seat, name in (game.get("declarations") or {}).items():
        if name.startswith("Troel"):
            return name.split()[0], int(seat)
    if game.get("contract") in ("Troel", "Troela"):
        return game["contract"], game["declarer"]
    return None, None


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


def engine_issue():
    """Recorded fields are still usable while the local engine is unavailable."""
    try:
        strategy.require_native()
    except RuntimeError as exc:
        return str(exc)
    return None


def scoring_guide(game):
    """Derive payouts from the same table as the engine, including zero and sweeps."""
    contract = game["contract"]
    target = rules.TARGETS.get(contract)
    if target is None:
        return "No scoring guide is available for this recorded contract."
    if engine_issue():
        return "Rebuild the Rust extension to calculate the scoring guide."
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
    changes = [None] * 4
    if game.get("score_changes") or game.get("tricks_won"):
        try:
            changes = strategy.cumulative_scores([game])
        except RuntimeError:
            pass  # The log has no recorded deltas and Rust cannot reconstruct them.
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
        can_resolve = not engine_issue()
        for i in range(0, len(records), 4):
            trick = records[i : i + 4]
            winner = (
                strategy.trick_winner(trick, game.get("trump"))
                if can_resolve and len(trick) == 4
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
    adaptive = any("paired_gap" in r or "confirmation_samples" in r for r in rows)
    options = (
        rows
        if adaptive
        else sorted(
            rows,
            key=lambda row: (row.get("confirmed") is not False, row.get(score) or 0),
            reverse=True,
        )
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
    if adaptive and chosen in values:
        # Keep the engine order and the same comparison as interactive replay.
        normalized = practice_review._options(options)
        index = list(values).index(chosen)
        result = practice_review.compare(normalized, normalized[index]["name"])
        if result["best"] == normalized[index]["name"]:
            gap = 0
            explanation = "Your choice shared the top estimate."
            if any(
                row["paired"] and row["contender"] and row["unresolved"]
                for row in normalized
            ):
                explanation += " Other choices remain in contention."
        elif not result["paired"]:
            explanation = (
                "Unpaired estimates. There is no shared comparison for this choice."
            )
        else:
            explanation = f"Gap to {_text(top)} in points · {_reported_gap(result)}."
            if not result["unresolved"]:
                gap = result["gap"]
    elif bid and any(
        r.get("confirmed") is False and _bid(r) == chosen for r in options
    ):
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
                "Search draws",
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
    if adaptive:
        headers.extend(["Paired gap", "Paired SE", "Shared deals"])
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
                    live_advice.bid_stage(r),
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
        if adaptive:
            pair = live_advice.precision(r, options[0])
            error = pair.get("Paired SE")
            row.extend(
                [
                    pair.get("Paired gap"),
                    f"{error:.3f}" if error is not None else None,
                    pair.get("Shared deals"),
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
                title, chosen = "Unjoined Vraag", game["contract"]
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


def replay_view(record):
    """Recover earlier declaration fields without changing the historical import ID."""
    if not record.get("declaration"):
        declaration = _declaration(record)
        if declaration[0]:
            record = dict(record, declaration=declaration)
    if record.get("contract") != "Redeal":
        strategy.validate_recorded_game(record)
    return practice_review.manual_view(record)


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
        yield key or f"log-{index}", index


def _same_play(records, saved):
    """An early settlement omits a suffix whose ownership must be known exactly."""
    prefix = saved["records"]
    if (
        not isinstance(prefix, list)
        or not prefix
        or len(prefix) % 4
        or records[: len(prefix)] != prefix
    ):
        return False
    if len(prefix) == 52:
        return True
    remaining = saved["remaining"]
    return (
        isinstance(remaining, dict)
        and set(remaining) == {"0", "1", "2", "3"}
        and all(
            isinstance(remaining[str(p)], list)
            and all(isinstance(card, str) for card in remaining[str(p)])
            and sorted(remaining[str(p)])
            == sorted(c for seat, c in records[len(prefix) :] if seat == p)
            for p in range(4)
        )
    )


def superseded_logs(history, linked, games):
    """Resolve unkeyed pre-turned-card logs only when the pairing is unique both ways."""

    def table(game):
        return game["players"], game["game_no"], game["contract"], game.get("trump")

    candidates = {}
    for log, index in linked.items():
        record = history[index]
        if (
            log in games
            or record.get("review_key")
            or record.get("turned_card")
            or type(record.get("game_no")) is not int
            or type(record.get("dealer")) is not int
        ):
            continue
        try:
            plays = [[p, c] for p, c in record["played_records"]]
            if (
                len(plays) != 52
                or len({c for _, c in plays}) != 52
                or any(
                    type(p) is not int or p not in range(4) or not isinstance(c, str)
                    for p, c in plays
                )
            ):
                continue
            side = practice_review.manual_view(record)["side"]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        for key, game in games.items():
            if (
                key not in linked
                and game["source"] == "manual"
                and table(game) == table(record)
            ):
                candidates.setdefault(key, []).append(
                    (log, record["dealer"], side, plays)
                )

    matches = [
        (log, key)
        for key, saved in review_store.manual_identities(
            practice_review.HISTORY, candidates
        ).items()
        for log, dealer, side, plays in candidates[key]
        if saved["dealer"] == dealer
        and saved["side"] == side
        and _same_play(plays, saved)
    ]
    logs = Counter(log for log, _ in matches)
    targets = Counter(key for _, key in matches)
    return {log: key for log, key in matches if logs[log] == targets[key] == 1}


def saved_estimates(game):
    groups = _reviews(game)
    if not groups:
        return
    with st.expander("Original manual estimates"):
        st.caption(
            "Saved at the table or in an earlier manual review. Selecting a replay leaves these estimates unchanged."
        )
        for heading, group in groups.items():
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


def _reported_gap(result):
    if result.get("paired") is False:
        return "Unpaired"
    gap = _points(result.get("gap"))
    if not result.get("paired") or not result.get("paired_samples"):
        return gap
    status = " · unresolved" if result.get("unresolved") else ""
    se = result.get("paired_se")
    error = f"{se:.3f}" if se is not None else "—"
    stage = {"screen": " initial", "confirm": " recheck"}.get(
        result.get("paired_stage"), ""
    )
    return f"{gap} · {result['paired_samples']} shared{stage} · SE {error}{status}"


def automatic_report(events, run=None):
    sections = [
        "## Selected review" if run else "## Automatic review",
        "Expected points belong to the acting seat. Only completed estimates are included. Revisit flags use player view alone.",
    ]
    if run:
        sections[1] += (
            f" Your decisions were reviewed {run['completed_utc']} with "
            f"{run['bid_seconds']} seconds per bid and {run['move_seconds']} seconds per play. "
            "Personal recalculation leaves other seats unchanged."
        )
    if any("position" in event for event in events):
        sections[1] += (
            " In Play, automatic review covers your decisions. "
            "Bot estimates come from individual requests or earlier reviews."
        )
    for field, heading in (
        ("analysis", "Player view"),
        ("fixed", "Actual deal · hindsight"),
    ):
        rows = []
        for event in events:
            estimate = event.get(field)
            if estimate and estimate.get("actual") is not None:
                rows.append(
                    [
                        event["label"],
                        event["seat"],
                        event["action"],
                        _points(estimate.get("actual")),
                        estimate.get("best"),
                        _points(estimate.get("preferred")),
                        "Top"
                        if estimate.get("paired")
                        and estimate.get("best") == event["action"]
                        else _reported_gap(estimate),
                        "Revisit"
                        if field == "analysis"
                        and event["seat"] == 0
                        and estimate.get("flag")
                        and not estimate.get("unresolved")
                        and estimate.get("paired") is not False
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
    # Saved rows follow recorded actions. Reconstructing legal choices here
    # would make an existing report depend on the currently installed engine.
    moves = [("auction", i, None) for i, (p, *_) in enumerate(game["bids"]) if p == 0]
    if practice_review.unjoined_asker(game) == 0:
        moves.append(("ask_alone", len(game["bids"]), None))
    moves.extend(("play", i, c) for i, (p, c) in enumerate(game["records"]) if p == 0)
    for (phase, index, card), saved in zip(moves, raw, strict=True):
        fixed = saved.get("fixed") or []
        if phase == "play":
            row = strategy._review_decision(index, card, saved["rows"], fixed)
            plays.append(row)
        else:
            row = dict(bid_index=index, phase=phase, advice=saved["rows"])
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
