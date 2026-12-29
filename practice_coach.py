"""Saved deals and interactive move replay."""

import secrets
import sqlite3
from datetime import datetime
from hashlib import sha256
from html import escape
from time import monotonic

import streamlit as st

import game_review
import practice_review as review
import rules
import scoreboard
import strategy
from live_advice import SUIT_NAMES, card_name
from rl.player_names import LABELS
from table_ui import table_component

SEATS = ("You", "Left", "Across", "Right")
SKIPPED_PLAY = "paused: Previous automatic Play review"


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


def _events(game, *, index=None, read_only=False):
    """Keep declarations and exchanges in order alongside the rated moves."""
    index = index or review.DecisionIndex(game)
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
            turn=index.bids[i - 1][1],
            action=review.bid_label(bid),
            label=f"Bid {i}",
            round=f"Bidding {number}" if number else "Bidding",
        )
    dealer = game["dealer"]
    if index.response is not None:
        yield dict(
            kind="bid",
            seat=index.response[0],
            turn=index.response[1],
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
            turn=index.cards[i][1],
            label=f"Trick {i // 4 + 1}",
            winner=winner,
            won=won.copy(),
        )
    yield dict(kind="end", seat=None, action=game["contract"], label="Result", won=won)


def replay(game, results, *, index=None, read_only=None):
    """Prepare a finished deal for local navigation, including partial reviews."""
    # Saved hands contain cards left over when settlement ended play early.
    remaining = {int(p): cards for p, cards in (game.get("remaining") or {}).items()}
    public = {int(p): cards for p, cards in (game.get("open") or {}).items()}
    hands = [list(remaining.get(p, public.get(p, []))) for p in range(4)]
    hands[0] = list(game["hand"])
    for seat, card in game["records"]:
        hands[seat].append(card)
    if read_only is None:
        read_only = bool(game_review.engine_issue())
    events = list(_events(game, index=index, read_only=read_only))
    names = list(game.get("players") or SEATS)
    names[0] = "You"
    available = review.fixed_available(game)
    # The Rust-restored auction hand is already present on each bidder's turn.
    bidding_hands = (
        [[] for _ in range(4)] if game.get("exchange") and not read_only else None
    )
    complete = True
    for seat in range(4 if available else 1):
        estimates = game.get("others", {}).get(seat, []) if seat else results
        moves = [e for e in events if e["seat"] == seat and "turn" in e]
        required = seat in review.automatic_seats(game)
        if required and len(estimates) != len(moves):
            complete = False
        turns = [None] * len(moves) if read_only else review.decisions(game, seat)
        for event, turn in zip(moves, turns, strict=True):
            i = event["turn"]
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
                if bidding_hands is not None and i == 0 and not turn.card:
                    bidding_hands[seat] = turn.inputs["hand"]
                event.update(context=turn.context, forced=turn.forced)
                if required and any(review.missing_estimates(turn, saved, available)):
                    complete = False
            if game.get("source") != "manual":
                event["position"] = dict(
                    turn=i,
                    missing=turn is not None
                    and any(review.missing_estimates(turn, saved, available)),
                )
            if saved:
                personal = saved.copy()
                event["fixed"] = personal.pop("fixed", None)
                event["analysis"] = personal
                if seat == 0 and not event["forced"]:
                    if personal.get("flag"):
                        # Preserve the stored verdict. Only highlight it when
                        # both public comparisons retained paired evidence.
                        repeat = personal.get("repeat") or {}
                        confirmed = (
                            personal.get("best") == repeat.get("best")
                            and bool(personal.get("best"))
                            and all(
                                row.get("paired") and not row.get("unresolved")
                                for row in (personal, repeat)
                            )
                        )
                        event["coaching"] = "Revisit" if confirmed else "Earlier flag"
                    if (
                        turn
                        and personal.get("options")
                        and event.get("coaching") != "Earlier flag"
                    ):
                        event["note"] = describe(turn, personal, names)
    return dict(
        read_only=read_only,
        session_id=game.get("session_id"),
        source=game.get("source"),
        game_no=game.get("game_no"),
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
        bidding_hands=bidding_hands,
        exposed=game["side"] if game["contract"] == "Miserie op tafel" else [],
        hands=hands
        if read_only
        else [rules.codec.labels(rules.codec.mask(h)) for h in hands],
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


MODELS = {"rust_a": "Rust A", "ordered_outer_v2": "Ordered bids v2 · experimental"}
SCOPES = {"all": "Original", "personal": "My moves", "everyone": "All moves"}


def _when(value):
    if not value:
        return "Time unavailable"
    try:
        date = datetime.fromisoformat(value).astimezone()
    except (TypeError, ValueError):
        return "Time unavailable"
    return f"{date:%Y-%m-%d %H:%M:%S %Z}"


def _model(value):
    return MODELS.get(value, LABELS.get(value, value or "Model unavailable"))


def _run_label(run):
    model = _model(run.get("model"))
    clocks = f"{run['bid_seconds']}s bid · {run['move_seconds']}s play"
    if run["scope"] == "all" and run.get("all_seats"):
        other_bid = run.get("opponent_bid_seconds")
        other_play = run.get("opponent_move_seconds")
        clocks += (
            f" · Others {other_bid}s/{other_play}s"
            if other_bid and other_play
            else " · Other clocks unavailable"
        )
    return f"#{run['run']} · {SCOPES[run['scope']]} · {model} · {clocks} · {_when(run.get('completed_utc'))}"


def _origin(record, settings):
    engine = settings.get("engine")
    model = _model(engine if engine in MODELS else record.get("model"))
    seconds = settings.get("seconds")
    clock = f"{seconds:g}s" if seconds is not None else "Clock unavailable"
    generated = _when(record.get("generated_utc"))
    if not record.get("generated_utc") and record.get("completed_utc"):
        generated = f"Generation time unavailable · Run finished {_when(record['completed_utc'])}"
    return dict(
        model=model,
        clock=clock,
        time=generated,
        run=record.get("run"),
        build=settings.get("build"),
        policy=settings.get("policy"),
        checkpoint=settings.get("checkpoint"),
    )


def _sources(payload, snapshot):
    """Match the stored estimate origin to the exact seat, turn and perspective."""
    positions = {}
    for event in payload["events"]:
        if "turn" not in event:
            continue
        seat = event["seat"]
        pair = seat, event["turn"]
        for fixed, field in enumerate(("analysis", "fixed")):
            if event.get(field):
                origin = snapshot["provenance"].get((*pair, fixed)) or {}
                event[field + "_origin"] = _origin(origin, origin)
        live = snapshot["at_play"].get(pair)
        if live:
            event["live"] = dict(live, origin=_origin(live, live["settings"]))
        for row in snapshot["positions"].get(pair, {}).get("saved", []):
            clock = snapshot["index"].clock(*pair)
            label = (
                f"#{row['run']} · {payload['names'][seat]} · {event['label']} · "
                f"{_model(row.get('model'))} · {row[clock]}s · {_when(row.get('completed_utc'))}"
            )
            positions[row["run"]] = pair, label
    return positions


def _position_picker(key, saved):
    if not saved:
        return
    state = st.session_state
    widget = f"position_history_{key}"
    labels = {-1: "Latest individual reviews", 0: "No individual reviews"}
    labels.update({i: saved[i][1] for i in sorted(saved, reverse=True)})
    state[widget] = state.position_choices.get(key, (None, -1))[1]

    def select():
        i = state[widget]
        state.position_choices[key] = saved[i][0] if i > 0 else None, i

    st.selectbox(
        "Individual moves",
        list(labels),
        format_func=labels.get,
        key=widget,
        on_change=select,
        help="Show the latest saved moves, the game review alone or one earlier move over that review. The replay stays on your current turn.",
    )


def _saved_reviews(key, snapshot, choices):
    """Selecting a saved version never requests analysis."""
    runs = {run["run"]: run for run in snapshot["runs"]}
    original = next((i for i, run in runs.items() if run["scope"] == "all"), 0)
    labels = {original: "Original review" if original else "Recorded deal"}
    for i, run in runs.items():
        if run["state"] == "done":
            labels[i] = _run_label(run)
    selected = snapshot["selected"]
    requested = st.session_state.setdefault("requested_reviews", {})
    target = requested.get(key)
    if target in runs and runs[target]["state"] == "done":
        choices[key] = requested.pop(key)
        if selected != target:
            st.rerun()
    if len(labels) > 1:
        widget = f"saved_review_{key}"

        def select():
            requested.pop(key, None)
            choices[key] = st.session_state[widget]
            st.session_state.position_choices[key] = None, 0

        st.session_state[widget] = selected
        st.selectbox(
            "Review history",
            list(labels),
            format_func=labels.get,
            key=widget,
            on_change=select,
        )
    elif selected in runs and runs[selected]["state"] == "done":
        st.caption(labels[selected])
    return runs.get(selected), runs.get(snapshot["active"])


def _request(key, scope, bid, play, model):
    run = review.request_review(
        review.HISTORY, key, bid, play, scope=scope, model=model
    )
    st.session_state.setdefault("requested_reviews", {})[key] = run


def _notice(status, detail=""):
    """Match the library and position colors while keeping a readable label."""
    state, _, reason = status.partition(":")
    label = {
        "done": "Complete",
        "none": "No review requested",
        "requested": "Review requested",
    }.get(state, state.capitalize())
    text = " · ".join(filter(None, (reason.strip(), detail)))
    st.html(
        '<div class="wiezen-notice" role="status">'
        f'<span data-review-state="{escape(state)}">{escape(label)}</span>'
        + (f" · {escape(text)}" if text else "")
        + "</div>"
    )


def after_play(key, match):
    """A completed Play deal is saved even if the player skips analysis."""
    if match.get("requested"):
        # The table does not poll. A receipt stays true when the worker finishes.
        _notice(
            "requested", f"{SCOPES[match['requested']]} · Open Review for progress."
        )
    else:
        st.caption(
            "Saved. Next deal starts without requesting a review. Choose Rust A here or open Review for more settings."
        )
    with st.container(horizontal=True):
        if not match.get("requested"):
            for scope, label in (
                ("personal", "Review my moves"),
                ("everyone", "Review all moves"),
            ):
                if st.button(
                    label,
                    key=f"{key}_{scope}",
                    help=(
                        f"Rust A · up to {review.BID_SECONDS}s per bid and {review.CARD_SECONDS}s per play, per view. "
                        + (
                            "Includes the three bots."
                            if scope == "everyone"
                            else "Your decisions only."
                        )
                    ),
                ):
                    try:
                        _request(
                            key,
                            scope,
                            review.BID_SECONDS,
                            review.CARD_SECONDS,
                            "rust_a",
                        )
                    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                        st.error(f"Could not start review. {exc}")
                    else:
                        match["requested"] = scope
                        st.rerun()
        st.button(
            "Review this deal", key=f"open_{key}", on_click=open_deal, args=(key,)
        )


def _settings(key, snapshot, payload, selected, choices, busy):
    state = st.session_state
    models = ["rust_a"]
    if (
        getattr(strategy.require_native(), "ORDERED_AUCTION", None)
        == "ordered_outer_v2"
    ):
        models.append("ordered_outer_v2")
    identity = key, snapshot["selected"]
    if (
        state.get("review_settings_for") != identity
        or "review_bid_seconds" not in state
    ):
        state.review_settings_for = identity
        saved = selected or {}
        state.review_bid_seconds = saved.get("bid_seconds", review.BID_SECONDS)
        state.review_play_seconds = saved.get("move_seconds", review.CARD_SECONDS)
        state.review_model = (
            saved.get("model") if saved.get("model") in models else "rust_a"
        )
    practice = snapshot["game"]["source"] != "manual"
    with st.expander(
        "Review settings",
        expanded=practice and not snapshot["runs"] and not snapshot["positions"],
    ):
        model = st.selectbox(
            "Model", models, format_func=MODELS.get, key="review_model"
        )
        if model == "ordered_outer_v2":
            st.caption(
                "Experimental. Uses earlier bids as evidence about unknown hands. Actual-deal hindsight already fixes all four hands."
            )
        left, right = st.columns(2)
        bid = left.slider("Seconds per bid", 1, 120, key="review_bid_seconds")
        play = right.slider("Seconds per play", 1, 30, key="review_play_seconds")
        views = (
            "Player view and actual deal"
            if payload["available"]
            else "Player view only · Other hands unavailable"
        )
        st.caption(
            f"{views}. Clocks apply per move, per view. Matching estimates are reused. Other versions remain available."
        )
        if busy:
            return
        with st.container(horizontal=True):
            for scope, label in (
                ("personal", "Review my moves"),
                ("everyone", "Review all moves"),
            ):
                if scope == "everyone" and not payload["available"]:
                    continue
                if scope == "personal" and not any(
                    e["seat"] == 0 and e.get("context") for e in payload["events"]
                ):
                    continue
                match = review.matching_run(
                    snapshot, bid, play, scope=scope, model=model
                )
                completed = any(
                    r["run"] == match and r["state"] == "done" for r in snapshot["runs"]
                )
                if completed:
                    if match == snapshot["selected"]:
                        _notice("done", f"{SCOPES[scope]} · Showing saved results")
                    elif st.button(
                        "Show saved review"
                        if scope == "personal"
                        else "Show saved all moves",
                        key=f"show_{key}_{scope}_{match}",
                    ):
                        state.requested_reviews.pop(key, None)
                        choices[key] = match
                        state.position_choices[key] = None, 0
                        st.rerun()
                elif st.button(label, key=f"run_{key}_{scope}_{model}_{bid}_{play}"):
                    _request(key, scope, bid, play, model)
                    st.rerun()


def _controls(key, snapshot, game, payload, choices):
    status = snapshot["status"]
    with st.container(horizontal=True):
        selected, job = _saved_reviews(key, snapshot, choices)
        _position_picker(key, _sources(payload, snapshot))
    manual = game["source"] == "manual"
    busy = status in ("queued", "running")
    payload["pending"] = busy and snapshot["selected"] == snapshot["active"]
    interrupted = status.startswith(("error", "paused"))
    if busy:
        if job:
            count = f"{job['done']} of {job['total']} estimates"
            scope = "All seats" if job["all_seats"] else "My decisions"
        else:
            moves = [
                e
                for e in payload["events"]
                if e.get("context") and e["seat"] in review.automatic_seats(game)
            ]
            done = sum(bool(e.get("analysis")) + bool(e.get("fixed")) for e in moves)
            count = f"{done} of {len(moves) * (1 + payload['available'])} estimates"
            scope = "Original review"
        _notice(status, f"{scope} · {count} · You can keep playing")
    elif status == SKIPPED_PLAY:
        _notice(
            "incomplete" if snapshot["results"] else "none",
            "Play reviews are now optional. Any earlier results are saved.",
        )
    elif interrupted:
        _notice(status)
    elif selected and selected["state"] == "done":
        _notice("done", SCOPES[selected["scope"]])
    elif manual or (
        not snapshot["positions"] and any(e.get("analysis") for e in payload["events"])
    ):
        _notice("done" if payload["complete"] else "incomplete", "Original review")
    elif not snapshot["positions"]:
        _notice("none")
    if payload["read_only"]:
        return selected
    try:
        if interrupted or (manual and not status and not payload["complete"]):
            resume = interrupted or snapshot["results"]
            if st.button("Resume review" if resume else "Analyze this deal"):
                review.resume(review.HISTORY, [key])
                if job and job["scope"] != "all":
                    st.session_state.requested_reviews[key] = job["run"]
                st.rerun()
        _settings(key, snapshot, payload, selected, choices, busy)
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        st.error(f"Could not start review. {exc}")
    return selected


def _viewer(key, snapshot, payload):
    """Navigation stays local. Resolve clicks only against this saved replay."""
    state = st.session_state
    events = payload["events"]
    pending = False
    if payload["read_only"] or not any("position" in e for e in events):
        state.pop("position_ticket", None)
        viewer(data=payload, key="deal_replay")
        return False

    bid, play, model = (
        state.review_bid_seconds,
        state.review_play_seconds,
        state.review_model,
    )
    identity = (
        key,
        payload["revision"],
        snapshot["selected"],
        bid,
        play,
        model,
        state.position_choices.get(key),
    )
    if state.get("position_ticket", (None,))[0] != identity:
        state.position_ticket = identity, secrets.token_hex(12)
    payload["token"] = state.position_ticket[1]
    build = review.engine_build()
    matches = review.matching_positions(snapshot, bid, play, model=model)
    selected = next(
        (r for r in snapshot["runs"] if r["run"] == snapshot["selected"]), None
    )
    for event in events:
        if "position" not in event:
            continue
        p = event["position"]
        pair = event["seat"], p["turn"]
        job = snapshot["positions"].get(pair, {})
        clock = "bid_seconds" if event["kind"] == "bid" else "move_seconds"
        status = job.get("state", "")
        active = status in ("queued", "running")
        pending |= active
        seconds = bid if clock == "bid_seconds" else play
        saved = job.get("published")
        if (
            not saved
            and selected
            and (event["seat"] == 0 or selected["scope"] == "everyone")
            and not p["missing"]
        ):
            saved = selected
        compatible = pair in matches
        shown = (
            compatible
            and saved
            and saved.get("model") == model
            and saved[clock] == seconds
            and saved["build"] == build
        )
        p.update(
            state=status,
            done=job.get("done", 0),
            total=2 if payload["available"] else 1,
            seconds=job[clock] if active else seconds,
            model=MODELS.get(job.get("model") if active else model, "Earlier model"),
            saved=saved[clock] if saved else None,
            saved_model=_model(saved.get("model")) if saved else None,
            reuse=compatible,
            requestable=not shown
            and not active
            and snapshot["status"] not in ("queued", "running"),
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
                        model=model,
                    )
                    state.reveal_position = key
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


@st.fragment
def _catalog():
    state = st.session_state
    if state.get("practice_page", "Review") != "Review" or "review_key" in state:
        return
    games = review.cards(review.HISTORY)
    for game in games.values():
        if game["status"] == SKIPPED_PLAY:
            game["status"] = ""
            if not game["done"]:
                game.update(scope=None, total=0)
    numbers = {k: i for i, k in enumerate(reversed(games), 1)}
    if not games:
        st.info("Finish a deal in Play or Assist to review it here.")
        return
    token = state.setdefault("archive_ticket", secrets.token_hex(12))
    result = archive(
        data=dict(
            games=[dict(game, key=k, number=numbers[k]) for k, game in games.items()],
            place=state.get("archive_place", {}),
            token=token,
        ),
        key="review_archive",
        on_select_change=lambda: None,
    )
    click = result.select
    if isinstance(click, dict) and click.get("token") == token:
        target = click.get("key")
        if isinstance(target, str) and target in games:
            state.archive_place = dict(
                key=target,
                search=click.get("search"),
                session=click.get("session"),
                offset=click.get("offset"),
            )
            state.review_key = target
            state.pop("archive_ticket", None)
            st.rerun()
    if (
        any(c["status"] in ("queued", "running") for c in games.values())
        and not game_review.engine_issue()
    ):
        _poll(data=monotonic(), key="archive_poll", on_tick_change=lambda: None)


def _standings():
    history = st.expander("Session standings", on_change="rerun")
    if history.open:
        rows = []
        for board in scoreboard.sessions(review.HISTORY):
            scores = board.scores(board.players)
            rows.append(
                {
                    "Session": board.session_id,
                    "Table": "Play" if board.source == "practice" else "Assist",
                    "Started (UTC)": board.started_utc[:16].replace("T", " "),
                    "Deals": board.games,
                    "Standings": " · ".join(
                        f"{name} {score:+d}"
                        for name, score in zip(board.players, scores, strict=True)
                    ),
                }
            )
        if rows:
            history.dataframe(rows, hide_index=True)
        else:
            history.caption("No sessions yet. Earlier games are unassigned.")


def _back_to_games():
    st.session_state.pop("review_key", None)
    st.session_state.pop("position_ticket", None)


def render():
    state = st.session_state
    # Keep both polling fragments under dedicated blocks. A delayed update
    # from the other screen must never land on a button or a different poll.
    home = st.container()
    detail = st.container()
    key = state.get("review_key")
    if key is not None:
        games = review.cards(review.HISTORY)
        if key not in games:
            _back_to_games()
            key = None
    if key is None:
        with home:
            _catalog()
            _standings()
        return
    state.pop("archive_ticket", None)
    number = list(reversed(games)).index(key) + 1
    choices = state.setdefault("saved_review_choices", {})

    @st.fragment
    def selected_game():
        # A timer queued before navigation can still reach this old callback.
        if (
            state.get("practice_page", "Review") != "Review"
            or state.get("review_key") != key
        ):
            return
        issue = game_review.engine_issue()
        if issue:
            st.caption(
                f"Read-only review. Dashes mark unavailable trick counts and winners. {issue}"
            )
        positions = state.setdefault("position_choices", {})
        if state.pop("reveal_position", None) == key:
            positions.pop(key, None)
        pair, version = positions.get(key, (None, -1))
        filters = {} if version == -1 else dict(include_positions=False)
        if pair is not None:
            filters["position_runs"] = {pair: version}
        snapshot = review.selected(review.HISTORY, key, choices.get(key), **filters)
        game, results = snapshot["game"], snapshot["results"]
        overlays = [
            dict(
                seat=seat,
                turn=turn,
                **{
                    k: p["published"].get(k)
                    for k in ("model", "build", "bid_seconds", "move_seconds", "run")
                },
            )
            for (seat, turn), p in snapshot["positions"].items()
            if p.get("published")
        ]
        if overlays:
            game["individual_reviews"] = overlays
        payload = replay(game, results, index=snapshot["index"], read_only=bool(issue))
        if issue and game.get("tricks_won"):
            payload["events"][-1]["won"] = game["tricks_won"]
        run = _controls(key, snapshot, game, payload, choices)
        personal = (
            run
            if run
            and run["scope"] in ("personal", "everyone")
            and run["state"] == "done"
            else None
        )
        payload.update(
            key=sha256(key.encode()).hexdigest()[:20],
            revision=state.get("review_revision", 0),
        )

        pending_position = _viewer(key, snapshot, payload)
        if game.get("opponents"):
            with st.expander("Practice opponents"):
                for seat, (name, card, bid) in enumerate(game["opponents"], 1):
                    st.write(
                        f"{SEATS[seat]} · {name} · {bid / 1000:g} s per bid · {card / 1000:g} s per card"
                    )
        game_review.downloads(
            f"wiezen-deal-{number}",
            game,
            results,
            payload,
            run=personal,
            raw=snapshot["raw"] if personal else (),
        )
        if not issue and (
            pending_position or snapshot["status"] in ("queued", "running")
        ):
            _poll(data=monotonic(), key="review_poll", on_tick_change=lambda: None)

    with detail:
        st.button(
            "Back to games", icon=":material/arrow_back:", on_click=_back_to_games
        )
        selected_game()
