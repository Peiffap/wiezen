"""Streamlit controller for the local human-versus-bots table."""

import json
import secrets
import sqlite3
import time
from hashlib import sha256

import streamlit as st
from safetensors import SafetensorError

import data_paths
import live_advice
import manual_entry
import practice_coach
import practice_review
import rules
import session_ui
import strategy
from practice_coach import SEATS
from rl.player_names import DESCRIPTIONS, LABELS
from table_ui import MODE_STYLE, live_view, table_component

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
    return _weights(path.read_bytes())


def _weights(content):
    from safetensors.numpy import load

    w = load(content)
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


def _players(picks, published, expected):
    networks = {}
    bots, identities = [], []
    for i, (name, card, bid) in enumerate(picks):
        if name == RUST_PLAYER:
            bots.append(("rust_a", card, bid, None))
            identities.append(None)
            continue
        if name not in published:
            raise ValueError(
                f"{name} is unavailable. Select and save opponents to continue."
            )
        if name not in networks:
            content = published[name].read_bytes()
            networks[name] = sha256(content).hexdigest(), _weights(content)
        digest, model = networks[name]
        if expected is not None and digest != expected[i]:
            raise ValueError(
                f"{name} has changed. Check and save opponents to continue."
            )
        bots.append(("neural", card, bid, model))
        identities.append(digest)
    return bots, identities


def _settings():
    state = st.session_state
    if not session_ui.controls("practice"):
        return
    session_ui.analysis(practice=True)
    session = state.play_board
    if "published_bots" not in state:
        state.published_bots = checkpoints(data_paths.DATA_DIR / "tournament_results")
    published = state.published_bots
    options = [RUST_PLAYER, *published]
    match = state.get("practice_match")
    active = session.setup.get("picks") or (match and match["picks"])
    if active:
        # Older Play sessions stored the display name in the seat configuration.
        active = [
            (RUST_PLAYER if name == "Rust · full rollouts" else name, card, bid)
            for name, card, bid in active
        ]
    # Before the first action a change can reuse exactly the same deal.
    locked = bool(
        match
        and not match.get("saved")
        and (match.get("started") or match.get("discard"))
    )
    st.header("Players")
    st.caption(
        "Finish this hand to change opponents."
        if locked
        else "Set each seat’s search time in seconds."
    )
    picks = []
    with st.form("practice_settings", border=False):
        human = st.text_input(
            "Your name", value=session.players[0], key="practice_name", disabled=locked
        ).strip()
        for i, seat in enumerate(SEATS[1:], 1):
            name, card_ms, bid_ms = (
                active[i - 1] if active else (RUST_PLAYER, 250, 2000)
            )
            if name not in options:
                st.warning(
                    f"{seat} used {name}. Choose an available player before saving."
                )
            player = st.selectbox(
                seat,
                options,
                index=options.index(name) if name in options else None,
                key=f"opponent_{i}",
                disabled=locked,
            )
            a, b = st.columns(2)
            card = a.number_input(
                "Card",
                0.05,
                30.0,
                card_ms / 1000,
                0.05,
                key=f"card_{i}",
                disabled=locked,
            )
            bid = b.number_input(
                "Bid", 0.25, 120.0, bid_ms / 1000, 0.25, key=f"bid_{i}", disabled=locked
            )
            picks.append((player, round(card * 1000), round(bid * 1000)))
        save = st.form_submit_button(
            "Save table settings", type="primary", width="stretch", disabled=locked
        )
    if st.button("Refresh checkpoints", key="reload_networks"):
        state.published_bots = checkpoints(data_paths.DATA_DIR / "tournament_results")
        st.rerun()
    with st.expander("About the players"):
        st.write(
            RUST_PLAYER
            + ". "
            + DESCRIPTIONS["rust_a"]
            + " Assist uses the same search. Vraag suggests a stronger hand even after passes, "
            "and the asker expects others to take that into account. "
            "Network-guided search uses a frozen model to prioritize moves and estimate points."
        )
        st.write(
            "Only the network with the most training deals is shown. Refreshing checkpoints leaves the current table unchanged."
        )
        st.caption(
            "Clocks are search budgets. Forced moves skip search. Rust exchanges use a fixed search."
        )
    if locked:
        save = False
    if not save and active:
        picks = [tuple(pick) for pick in active]
    return save, human, picks


def setup(native):
    state = st.session_state
    with st.sidebar:
        settings = _settings()
    if not settings:
        return
    if state.get("confirm_session") == "practice":
        st.info("Confirm the new session or cancel in the sidebar.")
        return
    save, human, picks = settings
    session = state.play_board
    match = state.get("practice_match")
    if match is None:
        st.subheader(f"Ready for Game {session.game_no}?")
        if session.games:
            st.caption(
                f"Your session score · {session.scores(session.players)[0]:+d} points"
            )
        st.write(
            "Play against three bots. Save any changes to players and clocks in the sidebar before dealing."
        )
        deal = st.button("Deal cards", type="primary", key="deal_practice")
    else:
        deal = match.pop("next", False)
    if not deal and not save:
        return match
    if save and (not human or any(not name for name, *_ in picks)):
        st.error("Enter your name and select all three opponents.")
        return match
    try:
        bots, identities = _players(
            picks,
            state.published_bots,
            None if save else session.setup.get("checkpoints"),
        )
        if deal or (match and not match.get("saved")):
            seed = secrets.randbits(64) if deal else match["seed"]
            table = native.PracticeTable(seed, session.dealer, bots)
    except (OSError, KeyError, ValueError, RuntimeError, SafetensorError) as exc:
        st.error(f"Could not seat the players. {exc}")
        return match
    if save:
        if not session_ui.configure(
            "practice",
            players=[human, *SEATS[1:]],
            dealer=session.dealer,
            picks=[list(pick) for pick in picks],
            checkpoints=identities,
        ):
            return match
        session = state.play_board
        if not match or match.get("saved"):
            st.success("Settings saved for the next deal.")
            return match
    state.pop("practice_advice", None)
    state.practice_match = dict(
        table=table,
        picks=picks,
        seed=seed,
        names=session.players,
        totals=session.scores(session.players),
        number=session.game_no,
        key=secrets.token_hex(8),
    )
    if match is None:
        st.rerun()  # Remove the start screen before rendering the table.
    return state.practice_match


def navigation():
    """Both tables share the archive without touching the other table's state."""
    if "checked_review_jobs" not in st.session_state:
        try:
            if practice_review.pending(practice_review.HISTORY):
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

    st.html(MODE_STYLE)
    page = st.segmented_control(
        "Wiezen",
        ["Play", "Review", "Assist"],
        key="practice_page",
        on_change=keep_selection,
        label_visibility="collapsed",
    )
    # Restore a hidden widget on the first run back so Streamlit sends its
    # value to the browser. Normal phase changes still clear old inputs.
    if state.get("confirm_session") != {"Play": "practice", "Assist": "manual"}.get(
        page
    ):
        state.pop("confirm_session", None)
    hidden = (
        ()
        if page == "Assist"
        else session_ui.ASSIST_INPUTS + tuple(session_ui.ASSIST_SETTINGS)
    )
    saved = state.setdefault("hidden_inputs", {})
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
    seconds = (
        st.session_state.practice_play_seconds
        if card
        else st.session_state.practice_bid_seconds
    )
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
            st.session_state.practice_advice = (
                key,
                dict(
                    actor=0,
                    phase="play" if card else turn.inputs["phase"],
                    index=len(view["records"] if card else view["bids"]),
                    options=rows,
                    **live_advice.provenance(seconds),
                ),
            )
        except (RuntimeError, ValueError) as exc:
            st.error(f"Could not analyse this turn. {exc}")
    saved = st.session_state.get("practice_advice")
    if saved and saved[0] == key:
        rows = saved[1]["options"]
        if card:
            live_advice.show_cards(rows, practice=True)
            return
        top = live_advice.suggested_bid(rows)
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
                        **live_advice.precision(r, rows[0]),
                        "Search draws": live_advice.bid_stage(r),
                    }
                    for r in rows
                ],
                hide_index=True,
            )
            live_advice.estimate_help(bids=True)


def _restore_turn(match, version, back):
    table = match["table"]
    if back:
        table.undo(version)
        match.setdefault("redo_hints", []).append(match["turn_hints"].pop())
    else:
        table.redo(version)
        match["turn_hints"].append(match["redo_hints"].pop())
    st.session_state.pop("practice_advice", None)
    st.rerun()


def render(native):
    if not hasattr(native, "PracticeTable") or not hasattr(
        native.PracticeTable, "undo"
    ):
        st.error("Rebuild the extension and restart Streamlit to enable practice.")
        return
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
                st.session_state.play_board = practice_review.archive_play(
                    token,
                    dict(
                        view,
                        game_no=match["number"],
                        remaining=table.completed_hands(),
                        at_play=[h for h in match.get("turn_hints", []) if h],
                        players=match.get("names", SEATS),
                    ),
                    st.session_state.play_board,
                    match["picks"],
                )
                match["saved"] = token
            saved = True
        except (OSError, sqlite3.Error, ValueError) as exc:
            st.error(f"This deal could not be saved for review. {exc}")
    elif match.get("discard"):
        st.warning(
            "Discard this hand without saving it? Your scores, dealer and table settings will stay the same."
        )
        if st.button("Keep playing", type="primary"):
            match.pop("discard")
            st.rerun()
        if st.button("Confirm discard", key=f"discard_{token}"):
            st.session_state.pop("practice_match")
            st.session_state.pop("practice_advice", None)
            st.rerun()
        return
    if "scores" not in view and (table.can_undo() or table.can_redo()):
        left, right = st.columns(2)
        if table.can_undo() and left.button(
            "Undo my move",
            key=f"undo_{token}",
            shortcut="ArrowLeft",
            help="Return to your last decision, including before any bot replies.",
        ):
            _restore_turn(match, version, True)
        if table.can_redo() and right.button(
            "Redo my move",
            key=f"redo_{token}",
            shortcut="ArrowRight",
            help="Restore your move and the same bot replies.",
        ):
            _restore_turn(match, version, False)
    view.update(
        token=token,
        number=match["number"],
        session_id=st.session_state.play_board.session_id,
        totals=match["totals"],
        picks=match["picks"],
        names=match.get("names", SEATS),
    )
    result = board(
        data=live_view(view), key="practice_board", on_move_change=lambda: None
    )
    # Bot turns rerun before Streamlit clears stale elements. Replace the
    # whole hint immediately so the last private suggestion never lingers.
    hint = st.empty()
    if saved:
        practice_coach.after_play(token, match)
    elif "scores" not in view and st.button("Discard hand", key=f"leave_{token}"):
        match["discard"] = True
        st.rerun()
    move = result.move
    if st.session_state.practice_help and not move and view["actor"] == 0:
        with hint.container():
            hints(view)
    try:
        if move and move.get("token") == token:
            if move["action"] == "next" and "scores" in view:
                if not saved:
                    return
                match["next"] = True
            else:
                table.act(version, int(move["action"]))
                hint = st.session_state.get("practice_advice")
                match.setdefault("turn_hints", []).append(
                    hint[1] if hint and hint[0][0] == token else None
                )
                match.pop("redo_hints", None)
                match["started"] = True
            st.session_state.pop("practice_advice", None)
            st.rerun()
        if view["actor"] not in (0, None):
            start = time.monotonic()
            table.advance(version)
            match["started"] = True
            # Make even a forced play visible before the following one.
            time.sleep(max(0, 0.42 - (time.monotonic() - start)))
            st.rerun()
    except (ValueError, RuntimeError) as exc:
        st.error(f"Could not complete the move. {exc}")
        if st.button("Retry turn"):
            st.rerun()


board = table_component("wiezen_table", "practice", "table")


def play_state(state, records):
    """Project a validated Assist prefix before changing the current table."""
    native = strategy.require_native()
    if not records:
        # Troel can start with unknown trump until the partner leads.
        return dict(
            phase="play",
            payout_fixed=False,
            lead=state.opening_leader,
            play_actor=state.opening_leader,
            trump=state.opening_trump,
            trick=[],
            tricks_won=[0] * 4,
            voids={p: set() for p in range(4)},
        )
    prefix = native.replay_prefix(
        native.cards.records(records),
        state.opening_leader,
        state.opening_trump,
        state.contract,
        state.target,
        state.declarer,
        state.partner,
        miserie_players=state.miserie_players,
    )
    return dict(
        phase="score" if len(records) == 52 else "play",
        payout_fixed=prefix["settled"],
        lead=prefix["lead"],
        play_actor=prefix["actor"],
        trump=prefix["trump"],
        trick=records[prefix["trick_start"] :],
        tricks_won=prefix["won"],
        voids={p: set(suits) for p, suits in enumerate(prefix["voids"])},
    )


def undo_play():
    state = st.session_state
    if not state.played_records or state.phase not in ("play", "score"):
        return
    records = state.played_records[:-1]
    try:
        position = play_state(state, records)
    except (ValueError, RuntimeError) as exc:
        st.error(str(exc))
        return
    state.redo_cards.append(state.played_records[-1])
    state.played.pop()
    previous = None
    if state.decision_log and state.decision_log[-1]["play_index"] == len(records):
        previous = state.decision_log.pop()
    state.redo_advice.append(previous)
    state.update(played_records=records, **position)
    state.play_revision += 1


def validate_manual_card(state, actor, card):
    """Apply the same public constraints to the picker and to typed input."""
    return rules.validate_play(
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
    return validate_manual_card(state, actor, rules.MENU)


def manual_table(state, actor, *, bids=None, cards=(), standing=None):
    """Reuse the bot table. Accept clicks only from this exact manual position."""
    bidding = bids is not None
    alone = state.phase == "ask_alone"
    if alone:
        menu = [(80, "Play alone", None), (81, "Pass & redeal", None)]
    elif bidding:
        menu = [(i, bid, suit) for i, (bid, suit) in enumerate(bids, 52)]
    else:
        if actor != 0:
            cards = possible_cards(state, actor)
        menu = [(rules.codec.card_id(c), c, None) for c in cards]
    known = manual_entry.known_hands(state)
    token = f"{state.manual_key}-{state.phase}-{len(state.bids)}-{len(state.played)}-{state.play_revision}"
    view = dict(
        manual=True,
        standing=[state.bids[i]["seat"] for i in standing]
        if standing is not None
        else None,
        session_id=state.assist_board.session_id,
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
        hand=known[0],
        bids=[(b["seat"], b["action"], b.get("trump")) for b in state.bids],
        records=state.played_records,
        won=state.tricks_won,
        leader=state.lead,
        refused=state.refused,
        exchange=state.exchange[1:] if state.exchange else None,
        known=known,
        left=[
            13 - sum(p == seat for p, _ in state.played_records) for seat in range(4)
        ],
        contract=state.contract,
        target=state.target,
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
