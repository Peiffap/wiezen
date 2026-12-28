"""Saved deals, interactive move replay and recurring decisions."""

from hashlib import sha256
from time import monotonic

import streamlit as st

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


def open_deal(key, label=None):
    state = st.session_state
    state.practice_page = "Deal review"
    state.review_key = key
    state.last_review_key = key
    state.review_revision = state.get("review_revision", 0) + 1
    state.pop("review_turn", None)
    if label:
        state.review_turn = label


def patterns(games):
    st.subheader("Patterns across deals")
    st.caption(
        "A pattern needs the same recommendation on two independent searches, each at least 0.50 points better, in three distinct deals. Each deal counts once per pattern."
    )
    found = review.patterns(games)
    if not found:
        st.info(
            "No recurring differences yet. Review more deals to compare similar bidding and play decisions."
        )
    numbers = {k: i for i, k in enumerate(reversed(games), 1)}
    for pattern in found:
        with st.container(border=True):
            st.caption(pattern["context"])
            lesson = {
                "Playing alone too often": "Playing alone when the engine preferred a redeal",
                "Declining playable Vraag hands": "Redealing when the engine preferred playing alone",
            }.get(pattern["lesson"], pattern["lesson"]).replace(" NT", " without trump")
            st.markdown(f"**{lesson}**")
            st.write(
                f"{pattern['count']} of {pattern['total']} reviewed deals with this decision · "
                f"{pattern['gap']:.2f} expected points per flagged deal on average."
            )
            st.caption(
                "The largest gap in each deal counts. Open an example to compare the two moves."
            )
            examples = sorted(pattern["examples"].items(), key=lambda item: -item[1][0])
            for key, (gap, label) in examples[:3]:
                game, results = games[key]
                turn, result = next(
                    (t, r)
                    for t, r in zip(review.decisions(game), results)
                    if t.label == label
                )
                if st.button(
                    f"#{numbers[key]} · {game['date'][:16].replace('T', ' ')} · {game['contract']} · {label} · "
                    f"{display(turn.chosen)} → {display(result['best'])} · {gap:.2f} pts",
                    key=f"example-{key}-{label}",
                ):
                    st.session_state.review_example = (key, label)
                    st.rerun()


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
    for seat in range(4 if available else 1):
        estimates = game.get("others", {}).get(seat, []) if seat else results
        turns = review.decisions(game, seat)
        moves = [
            e for e in events if e["seat"] == seat and e["kind"] in ("bid", "card")
        ]
        for i, (event, turn) in enumerate(zip(moves, turns, strict=True)):
            if (event["label"], event["action"]) != (turn.label, turn.chosen):
                raise ValueError("A saved analysis does not match the recorded move.")
            event.update(context=turn.context, forced=turn.forced)
            if i < len(estimates):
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


def _resume(keys):
    try:
        strategy.require_native()
        review.resume(review.HISTORY, keys)
    except (ValueError, RuntimeError, OSError) as exc:
        st.error(f"Could not start review. {exc}")


def render(page):
    state = st.session_state

    def active(status):
        return status in ("queued", "running")

    def poll():
        _poll(data=monotonic(), key="review_poll", on_tick_change=lambda: None)

    if page == "Patterns":
        games = {}
        jobs = None

        @st.fragment
        def pattern_list():
            nonlocal jobs, games
            latest = review.status(review.HISTORY)
            new_deals = latest.keys() - games.keys() if jobs is not None else set()
            if jobs is None:
                games = review.history(review.HISTORY, human_only=True)
            else:
                # The fragment keeps the other deals between ticks. Refresh a
                # job once more when it finishes so the last decision counts.
                for k, status in latest.items():
                    if status == "running" or status != jobs.get(k):
                        games[k] = review.load_deal(review.HISTORY, k, human_only=True)
            jobs = latest
            if not games:
                st.info(
                    "Finish a deal in practice or the manual assistant to review it here."
                )
                return
            if new_deals:
                # Match archive numbering even when several jobs arrive together.
                games = {
                    k: games[k] for k in review.summaries(review.HISTORY) if k in games
                }
            patterns(games)
            pending = [
                k
                for k, (g, r) in games.items()
                if not active(jobs.get(k)) and not review.complete(g, r)
            ][:10]
            if pending:
                st.button(
                    f"Review recent unfinished deals ({len(pending)})",
                    on_click=_resume,
                    args=(pending,),
                )
            if any(active(status) for status in jobs.values()):
                poll()

        pattern_list()
        return

    # Keep the selector out of the polling fragment. Its labels only depend
    # on the immutable deal, never on a background estimate.
    games = review.summaries(review.HISTORY)
    if not games:
        st.info("Finish a deal in practice or the manual assistant to review it here.")
        return
    numbers = {k: i for i, k in enumerate(reversed(games), 1)}

    def title(k):
        date, source, contract, score = games[k]
        stamp = date[:19].replace("T", " ")
        return (
            f"#{numbers[k]} · {stamp} · {source.title()} · {contract} · {score:+} pts"
        )

    if "review_key" not in state and state.get("last_review_key") in games:
        state.review_key = state.last_review_key
    key = st.selectbox("Saved deals", list(games), format_func=title, key="review_key")
    if key != state.get("last_review_key"):
        state.pop("review_turn", None)
    state.last_review_key = key

    @st.fragment
    def library():
        status = review.status(review.HISTORY, key).get(key, "")
        game, results = review.load_deal(review.HISTORY, key)
        payload = replay(game, results)
        if active(status):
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
        if not active(status) and not review.all_complete(game, results):
            st.button(
                "Resume review" if results or status else "Analyze this deal",
                on_click=_resume,
                args=([key],),
            )

        payload.update(
            key=sha256(key.encode()).hexdigest()[:20],
            focus=state.get("review_turn"),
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

        if active(status):
            poll()

    library()
