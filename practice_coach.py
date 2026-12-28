"""Saved deals and interactive move replay."""

import sqlite3
from hashlib import sha256
from time import monotonic

import streamlit as st

import game_review
import practice_review as review
import rules
import strategy
from live_advice import SUIT_NAMES, card_name
from table_ui import table_component

SEATS = ("You", "Left", "Across", "Right")


def display(action):
    if action in rules.DECK:
        return card_name(action)
    name, _, suit = action.rpartition(" ")
    if suit in SUIT_NAMES or suit == "NT":
        return f"{name} · {SUIT_NAMES.get(suit, 'No trump')}"
    return action


def describe(turn, result, names=SEATS):
    chosen, best = turn.chosen, result["best"]
    if chosen == best:
        return "Your choice had the highest estimated return."
    if not result.get("flag"):
        repeat = result.get("repeat")
        if repeat and repeat["best"] != best:
            return "The two searches preferred different moves. There is no consistent recommendation."
        if repeat:
            return "The same alternative led again, but its advantage fell below 0.50 points on the second search."
        if result.get("gap") == 0:
            return "These options tied on expected points. A tie alone does not establish that the moves are equivalent."
        return "This difference has no independent confirmation. Small gaps can reflect sampling noise."
    if not turn.card:
        if turn.label == "Unjoined Vraag":
            return "A redeal earns exactly zero. Compare that with the expected score for playing alone after three passes."
        if "Pass" in (chosen, best):
            return "Passing can still earn or cost points through later bids and defense. Compare the bid’s overall return with its return when it stands."
        if "Solo slim" in (chosen, best) and all(
            action.startswith("Solo ") for action in (chosen, best)
        ):
            return "Both bids require all 13 tricks. Solo slim fixes the turned suit and puts 90 points at stake, compared with 75 for Solo."
        if chosen.rsplit(" ", 1)[0] == best.rsplit(" ", 1)[0] and chosen.startswith(
            ("Abondance", "Solo ")
        ):
            return "Compare your trump length and high cards in each suit. The same trick target can carry different risk with another trump."
        return "Compare each bid’s chance of standing and its expected return. An overcall can change your eventual role and payout."
    t = turn.inputs
    trick = t["trick"]
    if trick:

        def winner(c):
            return strategy.trick_winner([*trick, (0, c)], t["trump"])

        if winner(chosen) != winner(best):
            take, leave = (chosen, best) if winner(chosen) == 0 else (best, chosen)
            return (
                f"{display(take)} puts you ahead in this trick. {display(leave)} leaves {names[winner(leave)]} ahead. "
                "Consider who you want on lead next and how many tricks your contract needs."
            )
        if chosen[0] == best[0]:
            high, low = sorted((chosen, best), key=strategy.CARD_RANK.get, reverse=True)
            return (
                f"Both cards leave the same player ahead for now. {display(low)} keeps {display(high)} available for a later trick. "
                "Consider whether that high card will help you or force you to take an unwanted trick."
            )
    if chosen[0] != best[0] and t["trump"] in (chosen[0], best[0]):
        return "Compare spending a trump now with keeping it to take control later. Look at the suits already played and your remaining entries."
    if chosen[0] != best[0]:
        return "Compare the suits you would have left after each choice. Shortening a suit can create a future discard or trump opportunity."
    return "Compare the ranks left in this suit. Think about which card you want available the next time it is led."


def open_deal(key):
    state = st.session_state
    state.practice_page = "Review"
    state.review_key = key
    state.last_review_key = key
    state.review_revision = state.get("review_revision", 0) + 1


def _events(game):
    """Keep declarations and exchanges in order alongside the rated moves."""
    declaration = game.get("declaration")
    if declaration:
        name, seat = declaration
        yield dict(kind="declare", seat=seat, action=name, label="Declaration")
    bids = [
        dict(seat=seat, action=name, trump=suit) for seat, name, suit in game["bids"]
    ]
    for i, (number, bid) in enumerate(rules.bidding_rounds(bids), 1):
        yield dict(
            kind="bid",
            seat=bid["seat"],
            action=review.bid_label(bid),
            label=f"Bid {i}",
            round=f"Bidding {number}",
        )
    dealer = game["dealer"]
    standing = rules.standing_contract(bids, dealer, game["turned"])
    if standing and standing["contract"] == "Vraag alleen":
        yield dict(
            kind="bid",
            seat=standing["declarer"],
            action=game["contract"],
            label="Unjoined Vraag",
        )
    for card, seat in game.get("refused", []):
        yield dict(
            kind="exchange",
            seat=dealer,
            action=f"Request {card_name(card)}",
            label="Exchange",
        )
        yield dict(
            kind="exchange",
            seat=seat,
            action=f"Refuse {card_name(card)}",
            label="Exchange",
        )
    if game.get("exchange"):
        card, seat = game["exchange"]
        yield dict(
            kind="exchange",
            seat=dealer,
            action=f"Request {card_name(card)}",
            label="Exchange",
        )
        yield dict(
            kind="exchange",
            seat=seat,
            action=f"Swap {card_name(card)} for {card_name(game['turned'])}",
            label="Exchange",
        )
    elif game["contract"] == "Miserie" and any(
        b["seat"] == dealer and b["action"] == "Miserie" for b in bids
    ):
        action = "Keep turned card" if dealer in game.get("side", []) else "Withdraw"
        yield dict(kind="exchange", seat=dealer, action=action, label="Exchange")

    won = [0] * 4
    records = game["records"]
    for i, (seat, card) in enumerate(records):
        winner = None
        if i % 4 == 3:
            winner = strategy.trick_winner(records[i - 3 : i + 1], game.get("trump"))
            won[winner] += 1
        yield dict(
            kind="card",
            seat=seat,
            action=card,
            label=f"Trick {i // 4 + 1}",
            winner=winner,
            won=won.copy(),
        )
    yield dict(kind="end", seat=None, action=game["contract"], label="Result", won=won)


def replay(game, results):
    """Prepare a finished deal for local navigation, including partial reviews."""
    # Saved hands contain cards left over when settlement ended play early.
    remaining = {int(p): cards for p, cards in (game.get("remaining") or {}).items()}
    public = {int(p): cards for p, cards in (game.get("open") or {}).items()}
    hands = [set(remaining.get(p, public.get(p, []))) for p in range(4)]
    hands[0].update(game["hand"])
    for seat, card in game["records"]:
        hands[seat].add(card)
    events = list(_events(game))
    names = list(game.get("players") or SEATS)
    names[0] = "You"
    available = review.fixed_available(game)
    complete = True
    for seat in range(4 if available else 1):
        estimates = game.get("others", {}).get(seat, []) if seat else results
        turns = review.decisions(game, seat)
        moves = [
            e for e in events if e["seat"] == seat and e["kind"] in ("bid", "card")
        ]
        if len(estimates) != len(moves):
            complete = False
        for i, (event, turn) in enumerate(zip(moves, turns, strict=True)):
            if (event["label"], event["action"]) != (turn.label, turn.chosen):
                raise ValueError("A saved analysis does not match the recorded move.")
            event.update(context=turn.context, forced=turn.forced)
            if i < len(estimates):
                if any(review.missing_estimates(turn, estimates[i], available)):
                    complete = False
                personal = estimates[i].copy()
                event["fixed"] = personal.pop("fixed", None)
                event["analysis"] = personal
                if seat == 0 and not turn.forced and personal.get("options"):
                    event["note"] = describe(turn, personal, names)
    return dict(
        events=events,
        names=names,
        scores=game["scores"],
        contract=game["contract"],
        target=rules.TARGETS.get(game["contract"]),
        side=game.get("side") or [],
        trump=game.get("trump"),
        turned=game["turned"],
        dealer=game["dealer"],
        exchange=game.get("exchange"),
        exposed=game["side"] if game["contract"] == "Miserie op tafel" else [],
        hands=[
            [s + r for s in rules.SUITS for r in rules.RANKS if s + r in cards]
            for cards in hands
        ],
        available=available,
        complete=complete,
        turns=sum("context" in e for e in events),
    )


viewer = table_component("wiezen_review", "review", "review")


# Mounted only while work is pending. A single tick reruns the enclosing
# fragment, which can then stop polling without restarting the whole app.
_poll = st.components.v2.component(
    "wiezen_review_tick",
    js="""export default function ({setTriggerValue}) {
        const timer = setTimeout(() => setTriggerValue("tick", true), 4000);
        return () => clearTimeout(timer);
    }""",
)


def render(persist=None):
    state = st.session_state

    def active(status):
        return status in ("queued", "running")

    def poll():
        _poll(data=monotonic(), key="review_poll", on_tick_change=lambda: None)

    # Keep the selector out of the polling fragment. Its labels only depend
    # on the immutable deal, never on a background estimate.
    games = review.summaries(review.HISTORY)
    labels = {}
    numbers = {k: i for i, k in enumerate(reversed(games), 1)}
    for k, (date, source, contract, score) in games.items():
        stamp = date[:19].replace("T", " ")
        labels[k] = (
            f"#{numbers[k]} · {stamp} · {source.title()} · {contract} · {score:+} pts"
        )
    linked = {}
    for k, index, label in game_review.manual_entries(state.get("game_history", [])):
        linked[k] = index
        labels.setdefault(k, label)
    pending = state.get("pending_manual")
    if pending:
        labels = {
            pending[
                "review_key"
            ]: f"Pending · Manual · Game {pending['game_no']} · {pending['contract']}",
            **labels,
        }
    if not labels:
        st.info("Finish a deal in Play or Assist to review it here.")
        return
    if "review_key" not in state and state.get("last_review_key") in labels:
        state.review_key = state.last_review_key
    key = st.selectbox(
        "Saved deals", list(labels), format_func=labels.get, key="review_key"
    )
    state.last_review_key = key
    # Resolve any deep run before exporting, but show replay first.
    area = st.container()
    preview = pending is not None and key == pending["review_key"]
    record = pending if preview else None
    if key in linked:
        index = linked[key]
        try:
            record = game_review.advanced(index, persist)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            st.warning(f"Log entry {index + 1} is incomplete or invalid. {exc}")
            if key not in games:
                return
    if preview:
        stem = "wiezen-pending"
    else:
        stem = (
            f"wiezen-game-{linked[key] + 1}"
            if record
            else f"wiezen-deal-{numbers[key]}"
        )

    @st.fragment
    def library():
        status = ""
        if key in games:
            status = review.status(review.HISTORY, key).get(key, "")
            game, results = review.load_deal(review.HISTORY, key)
            payload = replay(game, results)
        else:
            # Preview an old entry without changing either archive.
            try:
                game = review.manual_view(record)
                results = []
                payload = replay(game, results)
            except (KeyError, TypeError, IndexError, ValueError, AttributeError):
                st.caption(
                    "This manual log lacks the details needed for interactive replay."
                )
                game_review.legacy(stem, record)
                return
        if preview:
            st.caption(
                "Pending score · Return to Assist to correct a card or apply the score and start analysis."
            )
        elif active(status):
            label = "In queue" if status == "queued" else "Reviewing"
            done = sum("analysis" in e for e in payload["events"])
            count = f"{done} of {payload['turns']} seat estimates"
            if payload["available"]:
                count += f" · {sum(bool(e.get('fixed')) for e in payload['events'])} using the actual deal"
            st.caption(f"{label} · {count} · You can keep playing")
        elif status.startswith("error"):
            st.error(
                f"Review paused. {status.partition(':')[2].strip() or 'Please retry.'}"
            )
        if not preview and not active(status) and not payload["complete"]:
            if st.button("Resume review" if results or status else "Analyze this deal"):
                try:
                    strategy.require_native()
                    if key in games:
                        review.resume(review.HISTORY, [key])
                    else:
                        review.enqueue(review.HISTORY, key, game)
                    st.rerun()  # Refresh the selector too after a manual import.
                except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                    st.error(f"Could not start review. {exc}")

        payload.update(
            key=sha256(key.encode()).hexdigest()[:20],
            revision=state.get("review_revision", 0),
        )
        viewer(data=payload, key="deal_replay")
        if game.get("opponents"):
            with st.expander("Practice opponents"):
                for seat, (name, card, bid) in enumerate(game["opponents"], 1):
                    st.write(
                        f"{SEATS[seat]} · {name} · {bid / 1000:g} s per bid · {card / 1000:g} s per card"
                    )
        st.caption(
            f"Rust review budgets · You {review.BID_SECONDS} s per bid and {review.CARD_SECONDS} s per card · "
            f"Others {review.OPPONENT_BID_SECONDS} s per bid and {review.OPPONENT_CARD_SECONDS} s per card. "
            "Revisit marks personal choices with the same better alternative on two searches. "
            "Gaps are estimates for overlapping decisions and cannot be added."
        )

        game_review.downloads(stem, record, game, results, payload)
        if active(status):
            poll()

    with area:
        library()
