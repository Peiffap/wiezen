"""Saved deals and interactive move replay."""

import json
import secrets
import sqlite3
from datetime import datetime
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
        if repeat and (repeat.get("unresolved") or repeat.get("paired") is False):
            return "The second search could not resolve the difference."
        if repeat:
            return "The same alternative led again, but its advantage fell below the review threshold on the second search."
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
    state.review_revision = state.get("review_revision", 0) + 1


def _events(game, *, read_only=False):
    """Keep declarations and exchanges in order alongside the rated moves."""
    declaration = game.get("declaration")
    if declaration:
        name, seat = declaration
        yield dict(kind="declare", seat=seat, action=name, label="Declaration")
    bids = [
        dict(seat=seat, action=name, trump=suit) for seat, name, suit in game["bids"]
    ]
    rounds = ((None, bid) for bid in bids) if read_only else rules.bidding_rounds(bids)
    for i, (number, bid) in enumerate(rounds, 1):
        yield dict(
            kind="bid",
            seat=bid["seat"],
            action=review.bid_label(bid),
            label=f"Bid {i}",
            round=f"Bidding {number}" if number else "Bidding",
        )
    dealer = game["dealer"]
    asker = review.unjoined_asker(game)
    if asker is not None:
        yield dict(
            kind="bid",
            seat=asker,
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

    won = [None if read_only else 0] * 4
    records = game["records"]
    for i, (seat, card) in enumerate(records):
        winner = None
        if not read_only and i % 4 == 3:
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


def replay(game, results, *, read_only=None):
    """Prepare a finished deal for local navigation, including partial reviews."""
    # Saved hands contain cards left over when settlement ended play early.
    remaining = {int(p): cards for p, cards in (game.get("remaining") or {}).items()}
    public = {int(p): cards for p, cards in (game.get("open") or {}).items()}
    hands = [set(remaining.get(p, public.get(p, []))) for p in range(4)]
    hands[0].update(game["hand"])
    for seat, card in game["records"]:
        hands[seat].add(card)
    if read_only is None:
        read_only = bool(game_review.engine_issue())
    events = list(_events(game, read_only=read_only))
    names = list(game.get("players") or SEATS)
    names[0] = "You"
    available = review.fixed_available(game)
    complete = True
    for seat in range(4 if available else 1):
        estimates = game.get("others", {}).get(seat, []) if seat else results
        moves = [
            e for e in events if e["seat"] == seat and e["kind"] in ("bid", "card")
        ]
        required = seat in review.automatic_seats(game)
        if required and len(estimates) != len(moves):
            complete = False
        turns = [None] * len(moves) if read_only else review.decisions(game, seat)
        for i, (event, turn) in enumerate(zip(moves, turns, strict=True)):
            saved = estimates[i] if i < len(estimates) else {}
            if turn is None:
                event.update(
                    context="Recorded decision", forced=saved.get("forced", False)
                )
            else:
                if (event["label"], event["action"]) != (turn.label, turn.chosen):
                    raise ValueError(
                        "A saved analysis does not match the recorded move."
                    )
                event.update(context=turn.context, forced=turn.forced)
                if required and any(review.missing_estimates(turn, saved, available)):
                    complete = False
            if seat and not required:
                event["position"] = dict(
                    turn=i,
                    missing=turn is not None
                    and any(review.missing_estimates(turn, saved, available)),
                )
            if saved:
                personal = saved.copy()
                event["fixed"] = personal.pop("fixed", None)
                event["analysis"] = personal
                if turn and seat == 0 and not turn.forced and personal.get("options"):
                    event["note"] = describe(turn, personal, names)
    return dict(
        read_only=read_only,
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


def _run_label(run):
    scope = "Mine" if run["scope"] == "personal" else "Original"
    # Match the saved deal's local clock and leave room for the time on phones.
    date = datetime.fromisoformat(run["completed_utc"]).astimezone()
    return f"{scope} · {run['bid_seconds']}s bid · {run['move_seconds']}s play · {date:%Y-%m-%d %H:%M:%S}"


def _saved_reviews(key, snapshot, choices):
    """Offer the original and completed personal results without changing the replay cursor."""
    runs = {run["run"]: run for run in snapshot["runs"]}
    original = next((i for i, run in runs.items() if run["scope"] == "all"), 0)
    labels = {original: "Original review"}
    for i, run in runs.items():
        if run["state"] == "done":
            labels[i] = _run_label(run)
    selected = snapshot["selected"]
    # Keep the displayed report until a new request has finished. An explicit
    # selection during the search takes precedence over following that request.
    requested = st.session_state.setdefault("requested_reviews", {})
    target = requested.get(key)
    if target in labels and runs[target]["state"] == "done":
        choices[key] = requested.pop(key)
        if selected != target:
            st.rerun()
    if len(labels) > 1:
        widget = f"saved_review_{key}"

        def select():
            requested.pop(key, None)
            choices[key] = st.session_state[widget]

        st.session_state[widget] = selected
        st.selectbox(
            "Saved review",
            list(labels),
            format_func=labels.get,
            key=widget,
            on_change=select,
        )
    elif selected in runs and runs[selected]["state"] == "done":
        st.caption(labels[selected])
    return runs.get(selected), runs.get(snapshot["active"])


def _personal_controls(key, snapshot, game, payload, choices, *, busy=False):
    bids = sum(e["kind"] == "bid" and e["seat"] == 0 for e in payload["events"])
    cards = sum(e["kind"] == "card" and e["seat"] == 0 for e in payload["events"])
    bots = any("position" in e for e in payload["events"])
    if not bots and not bids + cards:
        return
    with st.expander(
        "Review clocks and personal analysis" if bots else "Recalculate my decisions"
    ):
        left, right = st.columns(2)
        bid = left.slider(
            "Seconds per bid",
            1,
            120,
            review.BID_SECONDS,
            disabled=not bids and not bots,
            key="review_bid_seconds",
        )
        play = right.slider(
            "Seconds per play",
            1,
            30,
            review.CARD_SECONDS,
            disabled=not cards and not bots,
            key="review_play_seconds",
        )
        if bots:
            st.caption(
                "These clocks also apply to individual bot requests, once per view."
            )
        if busy or not bids + cards:
            return
        cost = (bid * bids + play * cards) * (2 if payload["available"] else 1)
        minutes, seconds = divmod(cost, 60)
        scope = (
            "Player view and actual deal"
            if payload["available"]
            else "Player view only"
        )
        st.caption(
            f"{scope} · About {minutes} min {seconds} s before rechecks. "
            "Your previous reviews stay available. This leaves other seats unchanged."
        )
        match = review.matching_run(snapshot, bid, play) if snapshot else None
        if match is not None and any(
            r["run"] == match and r["state"] == "done" for r in snapshot["runs"]
        ):
            if match == snapshot["selected"]:
                st.caption(
                    "Already showing this review. Change a time to calculate another."
                )
            elif st.button("Show saved review"):
                st.session_state.requested_reviews.pop(key, None)
                choices[key] = match
                st.rerun()
        elif st.button("Start personal review", type="primary"):
            requested = review.request_review(
                review.HISTORY, key, bid, play, view=None if snapshot else game
            )
            st.session_state.setdefault("requested_reviews", {})[key] = requested
            st.rerun()


def _controls(key, snapshot, game, payload, choices):
    status = snapshot["status"] if snapshot else ""
    selected, job = _saved_reviews(key, snapshot, choices) if snapshot else (None, None)
    if payload["read_only"]:
        return selected
    busy = status in ("queued", "running")
    if busy:
        label = "In queue" if status == "queued" else "Reviewing"
        if job:
            count = f"{job['done']} of {job['total']} estimates"
            label += " · All seats" if job["all_seats"] else " · My decisions"
        else:
            moves = [
                e
                for e in payload["events"]
                if e.get("context") and e["seat"] in review.automatic_seats(game)
            ]
            done = sum(bool(e.get("analysis")) + bool(e.get("fixed")) for e in moves)
            count = f"{done} of {len(moves) * (1 + payload['available'])} estimates"
        st.caption(f"{label} · {count} · You can keep playing")
    interrupted = status.startswith(("error", "paused"))
    if interrupted:
        st.warning(
            f"Review paused. {status.partition(':')[2].strip() or 'Please retry.'}"
        )
    try:
        if interrupted or (not status and not payload["complete"]):
            resume = interrupted or (snapshot and snapshot["results"])
            if st.button("Resume review" if resume else "Analyze this deal"):
                if snapshot:
                    review.resume(review.HISTORY, [key])
                else:
                    review.enqueue(review.HISTORY, key, game)
                if job and job["scope"] == "personal":
                    st.session_state.requested_reviews[key] = job["run"]
                st.rerun()
        _personal_controls(key, snapshot, game, payload, choices, busy=busy)
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        st.error(f"Could not start review. {exc}")
    return selected


def _viewer(key, snapshot, payload):
    """Navigation stays local. Resolve clicks only against this saved replay."""
    state = st.session_state
    events = payload["events"]
    pending = False
    if not snapshot or payload["read_only"] or not any("position" in e for e in events):
        state.pop("position_ticket", None)
        viewer(data=payload, key="deal_replay")
        return False

    bid, play = state.review_bid_seconds, state.review_play_seconds
    identity = key, payload["revision"], snapshot["selected"], bid, play
    if state.get("position_ticket", (None,))[0] != identity:
        state.position_ticket = identity, secrets.token_hex(12)
    payload["token"] = state.position_ticket[1]
    for event in events:
        if "position" not in event:
            continue
        p = event["position"]
        job = snapshot["positions"].get((event["seat"], p["turn"]), {})
        clock = "bid_seconds" if event["kind"] == "bid" else "move_seconds"
        status = job.get("state", "")
        active = status in ("queued", "running")
        pending |= active
        p.update(
            state=status,
            done=job.get("done", 0),
            seconds=job[clock] if active else bid if clock == "bid_seconds" else play,
            saved=(job.get("published") or {}).get(clock),
            requestable=p["missing"] and not active,
        )
        if status.startswith(("paused", "error")):
            p["error"] = status.partition(":")[2].strip() or "Try again."

    click = viewer(
        data=payload, key="deal_replay", on_position_change=lambda: None
    ).position
    if isinstance(click, dict) and click.get("token") == payload["token"]:
        index = click.get("index")
        if type(index) is int and 0 <= index < len(events):
            event = events[index]
            if event.get("position", {}).get("requestable"):
                state.pop("position_ticket")
                try:
                    review.request_position(
                        review.HISTORY,
                        key,
                        event["seat"],
                        event["position"]["turn"],
                        bid_seconds=bid,
                        move_seconds=play,
                    )
                except (
                    KeyError,
                    ValueError,
                    RuntimeError,
                    OSError,
                    sqlite3.Error,
                ) as exc:
                    state.position_error = str(exc)
                st.rerun()
    if "position_error" in state:
        st.error(f"Could not start position analysis. {state.pop('position_error')}")
    return pending


archive = table_component("wiezen_archive", "archive", "archive")


def _manual_card(record, *, pending=False):
    """Metadata for JSON-only and unconfirmed games. No native replay needed."""
    scores = record.get("score_changes")
    card = dict(
        source="manual",
        game_no=record.get("game_no"),
        date=record.get("date"),
        players=record["players"],
        contract=record["contract"],
        trump=record.get("trump"),
        target=record.get("target", rules.TARGETS.get(record["contract"])),
        score=scores[0] if isinstance(scores, (list, tuple)) and scores else None,
        status="pending" if pending else "",
        done=0,
        total=None,
    )
    if not pending:
        try:
            view = review.manual_view(record)
            card.update(
                total=review.automatic_turns(view),
                fixed_available=review.fixed_available(view),
                all_seats=len(review.automatic_seats(view)) == 4,
            )
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            pass  # An old score without a replay still has a downloadable log.
    return card


@st.fragment
def _catalog():
    state = st.session_state
    if state.get("practice_page", "Review") != "Review":
        return
    games = review.cards(review.HISTORY)
    numbers = {k: i for i, k in enumerate(reversed(games), 1)}
    pending = state.get("pending_manual")
    cards = (
        {pending["review_key"]: _manual_card(pending, pending=True)} if pending else {}
    )
    cards.update(games)
    history = state.get("game_history", [])
    linked = dict(game_review.manual_entries(history))
    aliases = game_review.superseded_logs(history, linked, games)
    historical = {key: linked.pop(log) for log, key in aliases.items()}
    for k, index in linked.items():
        if k not in cards:
            cards[k] = _manual_card(state.game_history[index])
        cards[k]["entry"] = index + 1
    if not cards:
        st.info("Finish a deal in Play or Assist to review it here.")
        return
    key = state.get("review_key")
    if key in aliases:
        key = state.review_key = aliases[key]
    if key not in cards:
        key = state.review_key = next(iter(cards))
    revision = state.get("review_revision", 0)
    identity = key, revision
    if state.get("archive_ticket", (None,))[0] != identity:
        state.archive_ticket = identity, secrets.token_hex(12)
    token = state.archive_ticket[1]
    result = archive(
        data=dict(
            games=[
                dict(game, key=k, number=numbers.get(k)) for k, game in cards.items()
            ],
            selected=key,
            revision=revision,
            token=token,
        ),
        key="review_archive",
        on_select_change=lambda: None,
    )
    click = result.select
    if isinstance(click, dict) and click.get("token") == token:
        target = click.get("key")
        if isinstance(target, str) and target in cards and target != key:
            state.review_key = target
            st.rerun()
    if (
        any(c["status"] in ("queued", "running") for c in games.values())
        and not game_review.engine_issue()
    ):
        _poll(data=monotonic(), key="archive_poll", on_tick_change=lambda: None)
    return key, numbers, linked, historical.get(key)


def render():
    state = st.session_state
    choices = state.setdefault("saved_review_choices", {})
    catalog = _catalog()
    if not catalog:
        return
    key, numbers, linked, historical = catalog
    pending = state.get("pending_manual")
    preview = pending is not None and key == pending["review_key"]
    record = pending if preview else None
    if key in linked:
        record = state.game_history[linked[key]]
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
        # A timer queued before navigation can still reach this old callback.
        if (
            state.get("practice_page", "Review") != "Review"
            or state.get("review_key") != key
        ):
            return
        snapshot = None
        personal = None
        issue = game_review.engine_issue()
        if issue:
            st.caption(
                f"Read-only review. Dashes mark unavailable trick counts and winners. {issue}"
            )
        if key in numbers:
            snapshot = review.selected(review.HISTORY, key, choices.get(key))
            game, results = snapshot["game"], snapshot["results"]
            payload = replay(game, results, read_only=bool(issue))
        else:
            # Preview an old entry without changing either archive.
            if issue:
                game_review.legacy(stem, record)
                return
            try:
                game = game_review.replay_view(record)
                results = []
                payload = replay(game, results, read_only=False)
            except (
                KeyError,
                TypeError,
                IndexError,
                ValueError,
                AttributeError,
                RuntimeError,
            ):
                st.caption(
                    "This manual log lacks the details needed for interactive replay."
                )
                game_review.legacy(stem, record)
                return
        if issue and record and record.get("tricks_won"):
            payload["events"][-1]["won"] = record["tricks_won"]
        if preview:
            st.caption(
                "Pending score · Return to Assist to correct a card or apply the score and start analysis."
            )
        else:
            run = _controls(key, snapshot, game, payload, choices)
            if run and run["scope"] == "personal" and run["state"] == "done":
                personal = run

        payload.update(
            key=sha256(key.encode()).hexdigest()[:20],
            revision=state.get("review_revision", 0),
        )
        if not preview and game.get("source") != "manual" and payload["available"]:
            st.caption(
                "Automatic review covers your decisions. Select a bot bid or card for individual analysis."
            )
        pending_position = _viewer(key, snapshot, payload)
        if game.get("opponents"):
            with st.expander("Practice opponents"):
                for seat, (name, card, bid) in enumerate(game["opponents"], 1):
                    st.write(
                        f"{SEATS[seat]} · {name} · {bid / 1000:g} s per bid · {card / 1000:g} s per card"
                    )
        st.caption(
            "Revisit marks personal choices with the same better alternative on two searches. "
            "Gaps are estimates for overlapping decisions and cannot be added."
        )

        game_review.downloads(
            stem,
            record,
            game,
            results,
            payload,
            run=personal,
            raw=snapshot["raw"] if personal else (),
        )
        if (
            not issue
            and snapshot
            and (pending_position or snapshot["status"] in ("queued", "running"))
        ):
            _poll(data=monotonic(), key="review_poll", on_tick_change=lambda: None)

    library()
    if historical is not None:
        with st.expander(f"Earlier manual log · Entry {historical + 1}"):
            st.caption(
                "This older record may have different bids or scores. "
                "The replay and reports above use the saved review."
            )
            st.download_button(
                "Download earlier log JSON",
                json.dumps(
                    state.game_history[historical], ensure_ascii=False, indent=2
                ),
                file_name=f"wiezen-log-{historical + 1}.json",
                mime="application/json",
                on_click="ignore",
            )
    if record and not preview:
        try:
            game_review.saved_estimates(record)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            st.warning(f"Could not display the original manual estimates. {exc}")
