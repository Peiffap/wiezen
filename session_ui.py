"""One session switch for both tables. Persist only explicitly saved settings."""

import sqlite3

import streamlit as st

import live_advice
import practice_review
import scoreboard

ASSIST_INPUTS = (
    "draft_",
    "player_name_",
    "decl_",
    "bid_action_",
    "trump_bid_",
    "expose_",
)
PLAY_INPUTS = ("opponent_", "card_", "bid_1", "bid_2", "bid_3", "practice_name")
ASSIST_SETTINGS = dict(bid_seconds=30, play_seconds=9, auto_bids=False, auto_cards=True)
PLAY_SETTINGS = dict(bid_seconds=30, play_seconds=9, practice_help=False)


def configure(source, **changes):
    state = st.session_state
    key = "play_board" if source == "practice" else "assist_board"
    board = state[key]
    try:
        state[key] = scoreboard.configure(
            practice_review.HISTORY, board, {**board.setup, **changes}
        )
    except (OSError, sqlite3.Error, ValueError) as exc:
        st.error(f"Could not save settings. {exc}")
        return False
    return True


def mode_label(source, session_id=None):
    label = "Play" if source == "practice" else "Assist"
    session = f" · Session {session_id}" if session_id else ""
    st.html(
        f'<span class="wiezen-mode" data-wiezen="{source}">{label}{session}</span>',
        width="content",
    )


def controls(source, *, reset_hand=None):
    """Render before table widgets so a reset can discard their old values."""
    state = st.session_state
    play = source == "practice"
    label = "Play" if play else "Assist"
    key = "play_board" if play else "assist_board"
    try:
        if key not in state:
            state[key] = scoreboard.load(practice_review.HISTORY, source)
        board = state[key]
        mode_label(source, board.session_id)
        if st.button("New session", key=f"new_{source}", width="stretch"):
            state.confirm_session = source
        if state.get("confirm_session") == source:
            st.warning(
                f"Start {label} at Game 1 with default players, clocks and zero scores? "
                "Any unfinished hand will be discarded. Saved games and other sessions stay available."
            )
            if st.button("Cancel", key=f"cancel_{source}"):
                state.pop("confirm_session")
                st.rerun()
            if st.button(
                "Confirm new session",
                key=f"confirm_{source}_{board.session_id}_{board.revision}",
                type="primary",
            ):
                state[key] = scoreboard.start(practice_review.HISTORY, board, {})
                state.pop("confirm_session")
                if play:
                    state.pop("practice_match", None)
                    state.pop("practice_advice", None)
                    state.pop("published_bots", None)
                    inputs = PLAY_INPUTS + (
                        "practice_help",
                        "practice_bid_seconds",
                        "practice_play_seconds",
                    )
                else:
                    reset_hand()
                    for name in (
                        "phase",
                        "archive_error",
                        "latest_manual",
                        "bid_order",
                    ):
                        state.pop(name, None)
                    inputs = ASSIST_INPUTS + tuple(ASSIST_SETTINGS)
                for values in (state, state.get("hidden_inputs", {})):
                    for name in list(values):
                        if name.startswith(inputs):
                            values.pop(name)
                st.rerun()
    except (OSError, sqlite3.Error, ValueError) as exc:
        st.error(f"Could not open the {label} session. {exc}")
        return False
    return True


def analysis(*, practice=False):
    """Separate widget identities keep Play and Assist clocks independent."""
    state = st.session_state
    board = state.play_board if practice else state.assist_board
    defaults = PLAY_SETTINGS if practice else ASSIST_SETTINGS
    settings = {}
    if practice:
        state.setdefault("practice_help", board.setup.get("practice_help", False))
        settings["practice_help"] = st.toggle(
            "Play with assistant", key="practice_help"
        )
    if not practice or settings["practice_help"]:
        prefix = "practice_" if practice else ""
        for name in defaults.keys() - settings.keys():
            state.setdefault(prefix + name, board.setup.get(name, defaults[name]))
        live_advice.search_controls(practice=practice)
        settings.update(
            {name: state[prefix + name] for name in defaults.keys() - settings.keys()}
        )
    if any(v != board.setup.get(k, defaults[k]) for k, v in settings.items()):
        configure(board.source, **settings)
