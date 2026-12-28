"""Streamlit controller for the local human-versus-bots table."""

import json
import secrets
import sqlite3
import time

import streamlit as st
from safetensors import SafetensorError

import data_paths
import live_advice
import manual_entry
import practice_coach
import practice_review
import rules
import strategy
from practice_coach import SEATS
from rl.player_names import LABELS
from table_ui import live_view, table_component

RUST_PLAYER = LABELS["rust_a"]


def checkpoints(root):
    """Offer one network, ranked by cumulative deals across resumed runs."""
    best = None
    for path in root.rglob("settings.json"):
        try:
            settings = json.loads(path.read_text())
            if settings.get("search") != "observer_puct_v1":
                continue
            batch = int(settings["games"])
            previous = int(settings.get("previous_deals", 0))
            if batch <= 0:
                continue
        except (OSError, KeyError, TypeError, ValueError):
            continue
        for file in path.parent.glob("*.safetensors"):
            if not file.stem.isdecimal():
                continue
            count = int(file.stem)
            if count % batch:
                continue
            # Prefer the trained round over its round-zero copy in a resumed run.
            candidate = (previous + count, count, file)
            if best is None or candidate > best:
                best = candidate
    if best is None:
        return {}
    total, _, file = best
    return {f"{LABELS['observer_puct_v1']} · {total:,} deals": file}


def weights(path):
    """Same CPU layout as rl.model.Net.export, without importing PyTorch."""
    from safetensors.numpy import load_file

    w = load_file(str(path))
    width = w["hidden.bias"].size
    if (
        w["hidden.weight"].shape != (width, 1024)
        or w["head.weight"].shape != (84, width)
        or w["head.bias"].shape != (84,)
    ):
        raise ValueError("This checkpoint does not match the Wiezen network.")
    return (
        w["hidden.weight"].T.ravel().tolist(),
        w["hidden.bias"].tolist(),
        w["head.weight"].ravel().tolist(),
        w["head.bias"].tolist(),
    )


def setup(native):
    state = st.session_state
    if "published_bots" not in state or len(state.published_bots) > 1:
        state.published_bots = checkpoints(data_paths.DATA_DIR / "tournament_results")
    published = state.published_bots
    options = [RUST_PLAYER, *published]
    st.header("Opponents")
    st.caption("Set each seat’s search time in seconds.")
    active = state.get("practice_match", {}).get("picks")
    picks = []
    with st.form("practice_settings", border=False):
        for i, seat in enumerate(SEATS[1:], 1):
            name, card_ms, bid_ms = (
                active[i - 1] if active else (RUST_PLAYER, 250, 2000)
            )
            player = st.selectbox(
                seat,
                options,
                index=options.index(name) if name in options else 0,
                key=f"opponent_{i}",
            )
            a, b = st.columns(2)
            card = a.number_input(
                "Card", 0.05, 30.0, card_ms / 1000, 0.05, key=f"card_{i}"
            )
            bid = b.number_input(
                "Bid", 0.25, 120.0, bid_ms / 1000, 0.25, key=f"bid_{i}"
            )
            picks.append((player, round(card * 1000), round(bid * 1000)))
        start = st.form_submit_button(
            "Deal a new table", type="primary", width="stretch"
        )
    st.caption(
        "**Deal a new table** starts Deal 1 with all Play scores at zero. "
        "**Next deal** keeps them. Assist has its own scoreboard."
    )
    if st.button("Refresh checkpoints", key="reload_networks"):
        state.published_bots = checkpoints(data_paths.DATA_DIR / "tournament_results")
        st.rerun()
    with st.expander("About the players"):
        st.write(
            "Full rollouts use the standard assistant search. Network-guided search uses a frozen model to prioritize moves and estimate points."
        )
        st.write(
            "Only the network with the most training deals is shown. Refreshing checkpoints leaves the current table unchanged."
        )
        st.caption(
            "Clocks are search budgets. Forced moves skip search. Rust exchanges use a fixed search."
        )
    if start or "practice_match" not in state:
        try:
            bots = [
                (
                    "rust_a" if name == RUST_PLAYER else "neural",
                    card,
                    bid,
                    None if name == RUST_PLAYER else weights(published[name]),
                )
                for name, card, bid in picks
            ]
            table = native.PracticeTable(secrets.randbits(64), 3, bots)
        except (OSError, KeyError, ValueError, RuntimeError, SafetensorError) as exc:
            st.error(f"Could not seat the players. {exc}")
        else:
            state.practice_match = dict(
                table=table,
                picks=picks,
                totals=[0] * 4,
                number=1,
                key=secrets.token_hex(8),
            )
    return state.get("practice_match")


def navigation():
    """Both tables share the archive without touching the other table's state."""
    if "checked_review_jobs" not in st.session_state:
        try:
            jobs = practice_review.status(practice_review.HISTORY)
            if any(state in ("queued", "running") for state in jobs.values()):
                strategy.require_native()
                practice_review.resume(practice_review.HISTORY, [])
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            st.warning(f"Couldn't resume automatic reviews. {exc}")
        st.session_state.checked_review_jobs = True
    initial = {"practice": "Play", "play": "Play", "review": "Review"}.get(
        st.query_params.get("mode"), "Assist"
    )
    state = st.session_state
    previous = state.setdefault("practice_page", initial)

    def keep_selection():
        if state.practice_page is None:
            state.practice_page = previous

    page = st.segmented_control(
        "Wiezen",
        ["Play", "Review", "Assist"],
        key="practice_page",
        on_change=keep_selection,
        label_visibility="collapsed",
    )
    # Restore a hidden widget on the first run back so Streamlit sends its
    # value to the browser. Normal phase changes still clear old inputs.
    hidden = ()
    if page != "Assist":
        hidden += (
            "draft_",
            "player_name_",
            "decl_",
            "bid_action_",
            "trump_bid_",
            "expose_",
            "auto_bids",
            "auto_cards",
        )
    if page != "Play":
        hidden += ("practice_help",)
    saved = state.setdefault("hidden_inputs", {})
    help_on = saved.get("practice_help", state.get("practice_help"))
    if page == "Review" or (page == "Play" and not help_on):
        hidden += ("bid_seconds", "play_seconds")
    for key in state:
        if key.startswith(hidden):
            saved.setdefault(key, state[key])
    for key in list(saved):
        if not key.startswith(hidden):
            state[key] = saved.pop(key)
    return page


def hints(view):
    """Offer optional help using the same private view as post-game review."""
    if view["actor"] != 0 or view["phase"] not in ("Auction", "Alone", "Play"):
        return
    if len(view["menu"]) == 1:
        st.caption("Only one legal move.")
        return
    card = view["phase"] == "Play"
    seconds = st.session_state.play_seconds if card else st.session_state.bid_seconds
    key = (view["token"], seconds)
    if st.button(f"Ask the assistant ({seconds}s)", key="practice_hint"):
        try:
            turn = practice_review.live_turn(view)
            with st.spinner(
                "Comparing your options using only your hand and public information…"
            ):
                rows = practice_review.search(
                    turn, bid_seconds=seconds, card_seconds=seconds
                )
            st.session_state.practice_advice = key, rows
        except (RuntimeError, ValueError) as exc:
            st.error(f"Could not analyse this turn. {exc}")
    saved = st.session_state.get("practice_advice")
    if saved and saved[0] == key:
        rows = saved[1]
        if card:
            live_advice.show_cards(rows, practice=True)
            return
        top = rows[0]
        st.success(
            f"Suggested move · **{practice_coach.display(top['name'])}** · {top['ev']:+.2f} expected points · {top['positive']:.1%} chance of gaining points"
        )
        with st.expander("Compare legal options"):
            st.dataframe(
                [
                    {
                        "Option": practice_coach.display(r["name"]),
                        "Your points": f"{r['ev']:+.2f}",
                        "Gain points": f"{r['positive']:.1%}",
                        "Samples": r["samples"],
                        "Stage": {True: "Rechecked", False: "Initial", None: "Direct"}[
                            r["confirmed"]
                        ],
                    }
                    for r in rows
                ],
                hide_index=True,
            )
            st.caption(
                "Rust ranks by expected points. When bids are rechecked only the finalists compete for the recommendation."
            )


def render():
    try:
        native = strategy.require_native()
        if not hasattr(native, "PracticeTable"):
            raise RuntimeError(
                "Rebuild the extension and restart Streamlit to enable practice."
            )
    except RuntimeError as exc:
        st.warning(str(exc))
        return
    with st.sidebar:
        assist = st.toggle("Play with assistant", key="practice_help")
        if assist:
            live_advice.search_controls(practice=True)
        match = setup(native)
    if not match:
        return
    table = match["table"]
    view = table.view()
    version = view["version"]
    token = f"{match['key']}-{version}"
    saved = False
    if "scores" in view:
        try:
            if match.get("saved") != token:
                practice_review.enqueue(
                    practice_review.HISTORY,
                    token,
                    dict(view, remaining=table.completed_hands()),
                    match["picks"],
                )
                match["saved"] = token
            saved = True
        except (OSError, sqlite3.Error) as exc:
            st.error(f"This deal could not be saved for review. {exc}")
    view.update(
        token=token,
        number=match["number"],
        totals=match["totals"],
        picks=match["picks"],
        names=SEATS,
    )
    result = board(
        data=live_view(view), key="practice_board", on_move_change=lambda: None
    )
    # Bot turns rerun before Streamlit clears stale elements. Replace the
    # whole hint immediately so the last private suggestion never lingers.
    hint = st.empty()
    if saved:
        st.button("Review this deal", on_click=practice_coach.open_deal, args=(token,))
        st.caption("Saved to Review. Analysis runs in the background while you play.")
    move = result.move
    if assist and not move and view["actor"] == 0:
        with hint.container():
            hints(view)
    try:
        if move and move.get("token") == token:
            if move["action"] == "next" and "scores" in view:
                table.next_deal(version)
                match["totals"] = [
                    a + b for a, b in zip(match["totals"], view["scores"], strict=True)
                ]
                match["number"] += 1
            else:
                table.act(version, int(move["action"]))
            st.session_state.pop("practice_advice", None)
            st.rerun()
        if view["actor"] not in (0, None):
            start = time.monotonic()
            table.advance(version)
            # Make even a forced play visible before the following one.
            time.sleep(max(0, 0.42 - (time.monotonic() - start)))
            st.rerun()
    except (ValueError, RuntimeError) as exc:
        st.error(f"Could not complete the move. {exc}")
        if st.button("Retry turn"):
            st.rerun()


board = table_component("wiezen_table", "practice", "table")


def remember_play(state, actor, card):
    """Checkpoint only mutable facts, after the proposed card passes validation."""
    state.undo_plays.append(
        dict(
            lead=state.lead,
            trump=state.trump,
            trick=list(state.trick),
            tricks_won=list(state.tricks_won),
            voids={p: set(suits) for p, suits in state.voids.items()},
            decisions=len(state.decision_log),
        )
    )
    if state.redo_cards and state.redo_cards[-1] == (actor, card):
        state.redo_cards.pop()
    else:
        state.redo_cards.clear()


def undo_play():
    state = st.session_state
    if not state.undo_plays or state.phase not in ("play", "score"):
        return
    before = state.undo_plays.pop()
    state.redo_cards.append(state.played_records.pop())
    state.played.pop()
    del state.decision_log[before.pop("decisions") :]
    state.update(**before, phase="play")
    state.play_revision += 1
    state.pop("pending_manual", None)
    for name in ("review_key", "last_review_key"):
        if state.get(name) == state.manual_key:
            state.pop(name)


def validate_manual_card(state, actor, card):
    """Apply the same public constraints to the picker and to typed input."""
    rules.validate_play(
        state.your_hand,
        state.played_records,
        actor,
        card,
        state.dealer,
        state.turned_card,
        state.contract,
        state.declarer,
        state.partner,
        declaration=state.declaration,
        open_hands=state.open_hands or None,
        exchange=state.exchange,
        refused=state.refused,
    )


def possible_cards(state, actor):
    """Offer only cards consistent with the recorded facts, never a guessed hand."""
    unavailable = set(state.your_hand) | set(state.played)
    for card in strategy.DECK:
        if card in unavailable:
            continue
        try:
            validate_manual_card(state, actor, card)
        except ValueError:
            continue
        yield card


def manual_table(state, actor, *, bids=None, cards=()):
    """Reuse the bot table. Accept clicks only from this exact manual position."""
    bidding = bids is not None
    alone = state.phase == "ask_alone"
    if alone:
        menu = [(80, "Play alone", None), (81, "Pass & redeal", None)]
    elif bidding:
        choices = [
            (bid, suit)
            for bid in bids
            for suit in rules.bid_suits(bid, state.bids, state.turned_card)
        ]
        menu = [(52 + i, b, s) for i, (b, s) in enumerate(choices)]
    else:
        if actor != 0:
            cards = possible_cards(state, actor)
        menu = [(strategy.DECK.index(c), c, None) for c in cards]
    token = f"{state.manual_key}-{state.phase}-{len(state.bids)}-{len(state.played)}-{state.play_revision}"
    view = dict(
        manual=True,
        token=token,
        number=state.game_no,
        names=state.players,
        totals=state.scores,
        actor=actor,
        dealer=state.dealer,
        turned=state.turned_card,
        declaration=(state.base_contract, state.troel_leader)
        if state.base_contract
        else None,
        phase="Alone" if alone else "Auction" if bidding else "Play",
        menu=menu,
        hand=sorted(set(state.your_hand) - set(state.played), key=strategy.DECK.index),
        bids=[(b["seat"], b["action"], b.get("trump")) for b in state.bids],
        records=state.played_records,
        won=state.tricks_won,
        leader=state.lead,
        refused=state.refused,
        exchange=state.exchange[1:] if state.exchange else None,
        known=manual_entry.known_hands(state),
        left=[
            13 - sum(p == seat for p, _ in state.played_records) for seat in range(4)
        ],
        contract=state.contract,
        trump=state.trump,
    )
    if not bidding and not alone:
        view["side"] = state.miserie_players or [
            p for p in (state.declarer, state.partner) if p is not None
        ]
    move = board(
        data=live_view(view), key="manual_board", on_move_change=lambda: None
    ).move
    if move and move.get("token") == token:
        for i, name, suit in menu:
            if str(i) == move.get("action"):
                return (name, suit) if bidding else name
    return None
