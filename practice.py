"""Streamlit controller for the local human-versus-bots table."""

import json
import secrets
import sqlite3
import time
from pathlib import Path

import streamlit as st
from safetensors import SafetensorError

import practice_coach
import practice_review
import strategy
from practice_coach import SEATS
from rl.player_names import LABELS

ROOT = Path(__file__).parent
ENGINES = {
    LABELS[mode]: mode
    for mode in ("rust_a", "incumbent_v1", "incumbent_v2", "contract_ranks")
}


def checkpoints(root):
    """Snapshot published rounds so refreshing the trainer cannot move a seat."""
    runs = []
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
        run = path.parent.relative_to(root)
        for file in path.parent.glob("*.safetensors"):
            if not file.stem.isdecimal():
                continue
            count = int(file.stem)
            if count % batch:
                continue
            total = previous + count
            label = f"{LABELS['observer_puct_v1']} · {total:,} deals · round {count // batch:,} · {run}"
            runs.append((total, label, file))
    return {label: file for _, label, file in sorted(runs, reverse=True)}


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
    if "published_bots" not in state:
        state.published_bots = checkpoints(ROOT / "tournament_results")
    published = state.published_bots
    options = [*ENGINES, *published]
    st.header("Opponents")
    st.caption(
        "Set each seat’s search time in seconds. Type a deal count or run name to find a network."
    )
    active = state.get("practice_match", {}).get("picks")
    picks = []
    with st.form("practice_settings", border=False):
        for i, seat in enumerate(SEATS[1:], 1):
            name, card_ms, bid_ms = (
                active[i - 1] if active else (options[i - 1], 250, 2000)
            )
            player = st.selectbox(
                seat,
                options,
                index=options.index(name) if name in options else i - 1,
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
        "A new table resets practice scores. Next deal keeps them. Manual game history stays separate."
    )
    if st.button("Refresh checkpoints", key="reload_networks"):
        state.published_bots = checkpoints(ROOT / "tournament_results")
        st.rerun()
    with st.expander("About the players"):
        st.write(
            "Full rollouts use the standard assistant search. Early pruning stops checking weak cards or bids sooner. Rank grouping searches one card per run of consecutive private ranks in a suit. Network-guided search uses a frozen model to prioritize moves and estimate points."
        )
        st.write(
            "Networks are labelled by cumulative deals and training round within the run. Self-play uses a rolling replay buffer, so it has no fixed dataset epochs."
        )
        st.caption(
            "Clocks are search budgets. Forced moves skip search. Rust exchanges use a fixed search."
        )
    if start or "practice_match" not in state:
        try:
            bots = [
                (
                    ENGINES.get(name, "neural"),
                    card,
                    bid,
                    weights(published[name]) if name in published else None,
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
    if example := st.session_state.pop("review_example", None):
        practice_coach.open_deal(*example)
    page = st.segmented_control(
        "Practice",
        ["Play", "Deal review", "Patterns"],
        default="Play",
        selection_mode="single",
        key="practice_page",
        label_visibility="collapsed",
    )
    if page in ("Deal review", "Patterns"):
        try:
            practice_coach.render(page)
        except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
            st.error(f"Could not open practice reviews. {exc}")
        return
    with st.sidebar:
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
            practice_review.save(practice_review.HISTORY, token, view, match["picks"])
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
    result = board(data=view, key="practice_board", on_move_change=lambda: None)
    if saved:
        st.button("Review this deal", on_click=practice_coach.open_deal, args=(token,))
        st.caption(
            "Saved locally in Deal review. Practice history stays separate from your manual games."
        )
    move = result.move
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


board = st.components.v2.component(
    "wiezen_table",
    html='<div id="table"></div>',
    css=(ROOT / "practice.css").read_text(),
    js=(ROOT / "practice.js").read_text(),
)
