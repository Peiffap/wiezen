"""Rust-backed advice panels for the current decision at the table."""

import streamlit as st

import strategy

SUIT_NAMES = {"H": "Hearts", "C": "Clubs", "D": "Diamonds", "S": "Spades"}


def card_name(card):
    symbols = {"H": "♥", "C": "♣", "D": "♦", "S": "♠"}
    return f"{card[1:]}{symbols[card[0]]}"


def bid_name(row):
    action = row["action"]
    suit = row.get("trump")
    if suit or action == "Solo":
        return f"{action} ({SUIT_NAMES.get(suit, 'No trump')})"
    return action


def search_controls(*, practice=False):
    """Manual scorekeeping stays available even on a machine without Rust."""
    st.subheader("Analysis")
    try:
        strategy.require_native()
    except RuntimeError as exc:
        st.warning(str(exc))
        return False
    st.caption("Rust · Monte Carlo estimates")
    st.session_state.setdefault("bid_seconds", 30)
    st.session_state.setdefault("play_seconds", 9)
    st.slider("Seconds per bid", 1, 120, key="bid_seconds")
    st.slider("Seconds per play", 1, 30, key="play_seconds")
    if not practice:
        st.session_state.setdefault("auto_cards", True)
        st.toggle("Analyse bids automatically", key="auto_bids")
        st.toggle("Analyse cards automatically", key="auto_cards")
    return True


def _percent(value):
    return "—" if value is None else f"{value:.1%}"


def _points(value):
    return "—" if value is None else f"{value:+.2f}"


def auction_adviser(state):
    """Run once per user turn. Recording any bid clears the cached result."""
    alone = state.phase == "ask_alone"
    seconds = state.bid_seconds
    key = f"{state.phase}_{len(state.bids)}"
    label = "Analyse Vraag alone vs redeal" if alone else "Analyse auction"
    run = st.button(f"{label} ({seconds}s)", key=f"analyse_{key}")
    if run or (state.auto_bids and not state.bid_advice):
        try:
            strategy.require_native()
            with st.spinner(
                "Sampling hidden hands and playing out the possible contracts…"
            ):
                state.bid_advice = strategy.auction_tree_advice(
                    state.your_hand,
                    dealer=state.dealer,
                    turned_card=state.turned_card,
                    bids=state.bids,
                    phase=state.phase,
                    bid_order=state.bid_order,
                    time_budget=seconds,
                    troel_overcall=bool(state.base_contract),
                    base_contract=state.base_contract,
                    base_declarer=state.troel_leader,
                )
        except (ValueError, RuntimeError) as exc:
            st.error(f"Could not analyse this decision. {exc}")
    rows = state.bid_advice
    if not rows:
        return
    top = rows[0]
    st.success(
        f"Suggested bid · **{bid_name(top)}** · {_points(top['expected_score'])} expected points for you"
    )
    if top["contract_probability"] is not None:
        st.write(
            f"If this bid stands, you make the contract in **{_percent(top['contract_probability'])}** "
            f"of simulations and average **{_points(top['contract_expected_score'])} points**."
        )
    if top["contract_samples"] < 30 and top["contract_probability"] is not None:
        st.caption(
            f"Only {top['contract_samples']} simulations reached this bid. "
            "The conditional estimates may change substantially with more samples."
        )
    st.dataframe(
        [
            {
                "Bid": bid_name(r),
                "Stage": {True: "Rechecked", False: "Initial"}.get(
                    r.get("confirmed"), "Single"
                ),
                "Effective deals": round(r["effective_samples"], 1)
                if r.get("effective_samples") is not None
                else None,
                "Your points": _points(r["expected_score"]),
                "Gain points": _percent(r["success_probability"]),
                "Bid stands": _percent(r["stands_probability"]),
                "Make if played": _percent(r["contract_probability"]),
                "Points if played": _points(r["contract_expected_score"]),
                "Deals played as bid": r["contract_samples"],
                "Deals sampled": r["samples"],
            }
            for r in rows
        ],
        hide_index=True,
    )
    st.caption(
        "When bids are rechecked, only those bids compete for the recommendation. "
        "Estimates include overcalls and passes. Effective deals account for unequal weights from earlier bids. "
        "‘If played’ estimates only count deals where your original bid stood. "
        "A Vraag can stand alone or with a partner. A dash means no estimate applies. "
        "Simulated players run smaller searches using their own hand and public facts."
    )


def log_bid(state):
    if state.bid_advice:
        state.auction_log.append(
            {
                "bid_index": len(state.bids),
                "phase": state.phase,
                "advice": state.bid_advice,
            }
        )
        state.bid_advice = []


def play_adviser(state, remaining, open_hands):
    # Rewinding and playing a different card can revisit the same turn number.
    key = (state.play_revision, len(state.played_records), state.play_seconds)
    automatic = state.auto_cards and not state.redo_cards
    legal = strategy.legal_cards(remaining, state.trick, state.trump)
    if len(legal) == 1:
        state.recommendations = []
        st.success(f"Only legal card · **{card_name(legal[0])}**")
        return
    cached = state.recommendation_position_key == key
    label = (
        "Refresh analysis"
        if cached or automatic
        else f"Analyse cards ({state.play_seconds}s)"
    )
    run = st.button(label, key="refresh_live_analysis")
    if run or not cached:
        state.recommendations = []
        state.recommendation_position_key = None
        if not (run or automatic):
            return
        try:
            strategy.require_native()
            with st.spinner("Comparing legal cards on shared hidden deals…"):
                state.recommendations = strategy.recommend(
                    remaining,
                    state.played,
                    state.played_records,
                    state.trick,
                    state.tricks_won,
                    0,
                    state.lead,
                    state.trump,
                    state.voids,
                    contract=state.contract,
                    target=state.target,
                    declarer=state.declarer,
                    partner=state.partner,
                    samples=1,
                    bids=state.bids,
                    time_budget_seconds=state.play_seconds,
                    dealer=state.dealer,
                    turned_card=state.turned_card,
                    declaration=state.declaration,
                    open_hands=open_hands or None,
                    exchange=state.exchange,
                    refused=state.refused,
                    miserie_players=state.miserie_players,
                )
            state.recommendation_position_key = key
        except (ValueError, RuntimeError) as exc:
            st.error(f"Could not analyse this turn. {exc}")
    rows = state.recommendations
    if not rows:
        return
    top = rows[0]
    st.success(
        f"Suggested play · **{card_name(top['card'])}** · "
        f"{_points(top['expected_score'])} expected points for you · "
        f"{_percent(top['positive_probability'])} chance of gaining points"
    )
    st.dataframe(
        [
            {
                "Card": card_name(r["card"]),
                "Your points": _points(r["expected_score"]),
                "Gain points": _percent(r["positive_probability"]),
                "Gap to best": f"{max(0, top['expected_score'] - r['expected_score']):.2f}",
                "Deals": r["samples"],
                "Stopped early": r["pruned_early"],
            }
            for r in rows
        ],
        hide_index=True,
    )
    st.caption(
        "These estimates use your hand and public information. Higher expected points "
        "are better, including when defending. Close results can change with sampling."
    )
