import re

import streamlit as st

import game_history
import rules
import strategy

st.set_page_config(page_title="Wiezen Assistant", page_icon="🂡", layout="wide")
state = st.session_state
SUIT_NAMES = {"H": "Hearts", "C": "Clubs", "D": "Diamonds", "S": "Spades"}


def parse_cards(raw):
    raw = raw.upper().replace(",", " ").replace(";", " ")
    toks = re.findall(r"[HCDS](?:10|[2-9JQKA])", raw)
    residue = re.sub(r"[HCDS](?:10|[2-9JQKA])", "", raw)
    if residue.strip():
        raise ValueError(f"Unrecognised card notation: {residue.strip()}")
    if len(set(toks)) != len(toks):
        raise ValueError("Duplicate card in entry")
    return toks


def card_name(card):
    symbols = {"H": "♥", "C": "♣", "D": "♦", "S": "♠"}
    return f"{card[1:]}{symbols[card[0]]}"


def next_seat(seat):
    return (seat + 1) % 4


def seat_order(start):
    return [(start + i) % 4 for i in range(4)]


def start_new_deal(*, rotate=False, scored=False):
    if rotate or scored:
        state.dealer = next_seat(state.dealer)
    if scored:
        state.game_no += 1
    state.update(
        phase="hand",
        your_hand=[],
        played=[],
        played_records=[],
        trick=[],
        tricks_won=[0] * 4,
        voids={i: set() for i in range(4)},
        declarations={},
        declaration=None,
        base_contract=None,
        troel_leader=None,
        troel_partner=None,
        turned_card=None,
        open_hands={},
        exchange=None,
        pre_exchange_hand=None,
        refused=[],
        dealer_withdrew=False,
        confirmed_alone=False,
        trump=None,
        contract=None,
        target=None,
        declarer=None,
        miserie_players=None,
        partner=None,
        lead=None,
        opening_leader=None,
        bids=[],
        last_trick=[],
        last_winner=None,
        decision_log=[],
        recommendations=[],
        recommendation_position_key=None,
        bid_advice=[],
        auction_log=[],
    )


def persist(updated):
    try:
        state.game_history = game_history.save_history(state.game_history, updated)
    except (OSError, ValueError) as exc:
        st.error(f"Could not save game history. {exc}")
        return False
    return True


def format_bid(bid, names):
    detail = ""
    if "joins" in bid and bid["joins"] is not None:
        detail = f" (with {names[bid['joins']]})"
    elif bid.get("trump") or bid["action"] == "Solo":
        detail = f" ({SUIT_NAMES.get(bid.get('trump'), 'No trump')})"
    return f"{names[bid['seat']]}: {bid['action']}{detail}"


def display_bid_advice(rows):
    for item in rows:
        if "action" in item:
            suit = (
                f" ({SUIT_NAMES.get(item.get('trump'), 'No trump')})"
                if item.get("trump") or item["action"] == "Solo"
                else ""
            )
            st.write(
                f"**{item['action']}{suit}** — expected score for you {item['expected_score']:+.2f}, "
                f"positive-score frequency {item['success_probability']:.0%}, "
                f"your expected tricks {item['expected_tricks']:.1f}."
            )
        elif "contract" in item:
            st.write(
                f"**{item['contract']}** — {item['expected_value']:+.2f} expected points per opponent, "
                f"{item['success_probability']:.0%} success, {item['expected_tricks']:.1f} expected tricks."
            )


def advice_units(miserie_players):
    if miserie_players:
        return "leaderboard points", "chance of a positive score"
    return "contract points", "contract success probability"


def auction_adviser():
    with st.expander("Monte Carlo auction-tree analysis"):
        st.caption(
            "Compares legal decisions on shared sampled deals. Pass includes the simulated "
            "continuation of the auction. The opponent model and trick play are heuristic."
        )
        if st.button("Analyse auction (up to 30s)", key=f"analyse_{len(state.bids)}"):
            state.bid_advice = []
            try:
                with st.spinner(
                    "Simulating auction continuations and resulting games…"
                ):
                    state.bid_advice = strategy.auction_tree_advice(
                        state.your_hand,
                        dealer=state.dealer,
                        turned_card=state.turned_card,
                        bids=state.bids,
                        phase="auction",
                        bid_order=state.bid_order,
                        time_budget=30.0,
                        troel_overcall=bool(state.base_contract),
                        base_contract=state.base_contract,
                        base_declarer=state.troel_leader,
                    )
            except Exception as exc:
                st.error(f"Could not analyse auction. {exc}")
        advice = state.bid_advice
        if advice:
            st.caption(
                f"{advice[0]['samples']} sampled deals · {advice[0]['elapsed_seconds']:.1f}s elapsed."
            )
            display_bid_advice(advice[:12])


def start_contract(result):
    state.update(
        declarer=result["declarer"],
        miserie_players=result.get("miserie_players"),
        partner=result["partner"],
        contract=result["contract"],
        target=result["target"],
        trump=result["trump"],
        opening_leader=result["leader"],
        lead=result["leader"],
        phase="play",
        declaration=(state.base_contract, state.troel_leader, state.troel_partner)
        if state.base_contract
        else None,
    )
    declarers = state.miserie_players or [state.declarer]
    if state.contract == "Miserie op tafel":
        if 0 in declarers:
            state.open_hands[0] = list(state.your_hand)
        if any(seat != 0 for seat in declarers):
            state.phase = "expose"
    if state.contract == "Miserie" and state.dealer in declarers:
        state.phase = "exchange"


def record_exchange():
    dealer = state.dealer
    st.subheader("Miserie · dealer's exchange")
    st.write(
        f"{players[dealer]} may keep {card_name(state.turned_card)} or exchange it for a requested card."
    )
    for card, owner in state.refused:
        st.caption(f"{players[owner]} declined the request for {card_name(card)}.")
    if st.button("Keep the turned-up card"):
        state.phase = "play"
        st.rerun()
    raw = st.text_input("Requested card", max_chars=3, placeholder="C2")
    owner = st.selectbox(
        "Holder of the requested card",
        [p for p in range(4) if p != dealer],
        format_func=players.__getitem__,
    )
    refuse = owner in (state.miserie_players or []) and st.checkbox(
        "Holder refuses the exchange"
    )
    if st.button("Record request", type="primary"):
        try:
            requested = parse_cards(raw)
            if len(requested) != 1:
                raise ValueError("Enter exactly one requested card.")
            card = requested[0]
            if refuse:
                rules.validate_refusal(
                    state.your_hand,
                    dealer,
                    state.turned_card,
                    card,
                    owner,
                    state.miserie_players,
                    state.refused,
                )
            else:
                exchange = (state.turned_card, card, owner)
                hand = rules.validate_exchange(
                    state.your_hand,
                    dealer,
                    state.turned_card,
                    exchange,
                    refused=state.refused,
                )
        except ValueError as exc:
            st.error(str(exc))
        else:
            if refuse:
                state.refused.append((card, owner))
            else:
                state.pre_exchange_hand = state.your_hand
                state.exchange = exchange
                state.your_hand = sorted(hand)
                state.phase = "play"
            st.rerun()
    if state.refused and st.button("Dealer withdraws from Miserie"):
        result = rules.withdraw_dealer(state.resolved, dealer)
        if result is None:
            start_new_deal(rotate=True)
        else:
            state.dealer_withdrew = True
            start_contract(result)
        st.rerun()


if "game_history" not in state:
    try:
        state.game_history = game_history.load_history()
    except (OSError, ValueError) as exc:
        st.error(f"Could not read the game log. Check the file before playing. {exc}")
        st.stop()
    number, names, dealer = game_history.next_table(state.game_history)
    state.update(game_no=number, players=names, dealer=dealer, phase="players")

players = state.players
state.scores = game_history.leaderboard(state.game_history, players)

game_tab, log_tab = st.tabs(["Game", "Game log & explanations"])

with game_tab:
    st.title("🂡 Wiezen Assistant")
    st.caption(
        "Players → dealer and hand → turned card → Troel/Troela check → bidding → play"
    )

    # Persistent table setup
    if state.phase == "players":
        st.subheader("1. Players")
        st.write(
            "Enter the players in seating order, starting with you and moving to your left."
        )
        cols = st.columns(4)
        defaults = state.players
        names = []
        labels = ["You", "To your left", "Across from you", "To your right"]
        for i, col in enumerate(cols):
            with col:
                names.append(
                    st.text_input(labels[i], value=defaults[i], key=f"player_name_{i}")
                )
        if st.button("Save players and continue", type="primary"):
            clean = [n.strip() for n in names]
            if any(not n for n in clean):
                st.error("Please enter all four names.")
            elif len({n.casefold() for n in clean}) != 4:
                st.error("Each player needs a distinct name.")
            else:
                state.players = clean
                start_new_deal()
                st.rerun()

    def pname(seat):
        return players[seat]

    with st.sidebar:
        st.header(f"Game {state.game_no}")
        st.write(f"**Dealer:** {pname(state.dealer)}")
        st.write(f"**Next dealer:** {pname(next_seat(state.dealer))}")
        st.divider()
        st.subheader("Leaderboard")
        for i, name in enumerate(players):
            st.write(f"{name}: **{state.scores[i]}**")
        if state.phase == "hand" and st.button("Edit player names"):
            state.phase = "players"
            st.rerun()
        if state.phase not in ("players", "hand", "resolve", "ask_alone") and st.button(
            "Abandon game & redeal",
            help="No score is applied. The same dealer deals again.",
        ):
            start_new_deal(rotate=False)
            st.rerun()

    # Deal and own hand
    if state.phase == "hand":
        st.subheader("2. Dealer and your hand")
        st.write(
            "The dealer moves one seat left after scoring, an all-pass auction or a declined Vraag."
        )
        dealer_options = [f"{players[i]}{' (you)' if i == 0 else ''}" for i in range(4)]
        dealer_idx = st.selectbox(
            "Who is dealing this game?",
            range(4),
            index=state.dealer,
            format_func=lambda i: dealer_options[i],
        )
        hand_raw = st.text_input(
            "Your 13 cards",
            value="",
            placeholder="H9 HJ HA C2 C10 CQ DK D8 S3 S9 SJ SQ SA",
        )
        if st.button("Save hand and turn up dealer's card", type="primary"):
            try:
                cards = parse_cards(hand_raw)
                if len(cards) != 13:
                    raise ValueError(
                        f"Enter exactly 13 cards (currently {len(cards)})."
                    )
                state.dealer = dealer_idx
                state.your_hand = cards
                state.bid_order = seat_order(next_seat(dealer_idx))
                state.declarations = {}
                state.phase = "trump"
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    # Troel/Troela declaration round
    if state.phase == "troel":
        st.subheader("4. Troel / Troela declarations")
        st.write(f"Dealer's turned-up card — **{card_name(state.turned_card)}**")
        order = state.bid_order
        idx = len(state.declarations)
        if idx < 4:
            seat = order[idx]
            st.info(
                f"{pname(seat)} speaks now (starting left of the dealer, clockwise)."
            )
            options = ["No Troel", "Troel (3 aces)", "Troela (4 aces)"]
            declaration = st.radio(
                "Declaration",
                options,
                horizontal=True,
                key=f"decl_{state.game_no}_{idx}",
            )
            if st.button(f"Record {pname(seat)}'s declaration", type="primary"):
                declarations = {**state.declarations, seat: declaration}
                try:
                    rules.validate_declarations(
                        state.your_hand, declarations, state.dealer, state.turned_card
                    )
                except ValueError as exc:
                    st.error(str(exc))
                    st.stop()
                state.declarations = declarations
                if len(declarations) == 4:
                    declarers = [
                        (s, d) for s, d in state.declarations.items() if d != "No Troel"
                    ]
                    if declarers:
                        leader, dec = declarers[0]
                        state.troel_leader = leader
                        state.base_contract = (
                            "Troela" if dec.startswith("Troela") else "Troel"
                        )
                    state.phase = "auction"
                st.rerun()
        st.write("**Recorded so far**")
        for s in order[:idx]:
            st.write(f"{pname(s)} — {state.declarations[s]}")

    # Partner confirmation for Troel/Troela
    if state.phase == "troel_partner":
        leader = state.troel_leader
        contract = state.base_contract
        st.subheader(f"{contract} partner")
        st.write(f"{pname(leader)} declared {contract}. Record who says **'with me'**.")
        candidates = [i for i in range(4) if i != leader]
        partner = st.selectbox("Partner", candidates, format_func=pname)
        if contract == "Troela":
            st.caption(
                "The partner must lead the highest heart outside the declarer's hand. Hearts are trump."
            )
        else:
            st.caption(
                "The Troel partner must lead the fourth ace. Its suit becomes trump."
            )
        if st.button("Confirm partner", type="primary"):
            try:
                rules.validate_partner(
                    state.your_hand,
                    contract,
                    leader,
                    partner,
                    state.dealer,
                    state.turned_card,
                )
            except ValueError as exc:
                st.error(str(exc))
                st.stop()
            state.troel_partner = partner
            state.phase = "resolve"
            st.rerun()

    # Every auction starts with a public turned-up card.
    if state.phase == "trump":
        st.subheader("3. Turn up the dealer's last card")
        st.write(
            "Enter the last card dealt to the dealer. Its suit is the default trump."
        )
        raw = st.text_input("Turned-up card", placeholder="e.g. H7", max_chars=3)
        if st.button("Reveal trump and continue", type="primary"):
            try:
                cards = parse_cards(raw)
                if len(cards) != 1:
                    raise ValueError("Enter exactly one card.")
                rules.validate_turned(state.your_hand, state.dealer, cards[0])
                state.turned_card = cards[0]
                state.phase = "troel"
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    if state.phase == "auction":
        st.subheader("5. Bidding")
        st.write(f"Dealer's turned-up card — **{card_name(state.turned_card)}**")
        if state.base_contract:
            st.caption(
                f"{pname(state.troel_leader)} announced {state.base_contract}. The partner stays anonymous until bidding ends."
            )
        st.caption("Pass is final. A player whose bid is overcalled can bid again.")
        seat = rules.next_bidder(state.dealer, state.bids)
        if seat is None:
            state.phase = "resolve"
            st.rerun()
        idx = len(state.bids)
        st.info(f"{pname(seat)}'s turn to speak.")
        options = rules.legal_actions(
            state.bids, state.turned_card, state.base_contract
        )
        if seat == 0:
            auction_adviser()
        action = st.selectbox(
            "Action", options, key=f"bid_action_{state.game_no}_{idx}"
        )
        detail = {}
        if action == "Meegaan":
            asker = next(b["seat"] for b in state.bids if b["action"] == "Vraag")
            detail["joins"] = asker
            st.caption(f"Go with {pname(asker)}.")
        if action.startswith("Abondance") or action == "Solo":
            choices = rules.bid_suits(action, state.bids, state.turned_card)
            chosen = st.selectbox(
                "Choose trump",
                [suit or "No trump" for suit in choices],
                format_func=lambda suit: SUIT_NAMES.get(suit, suit),
                key=f"trump_bid_{idx}_{action}",
            )
            detail["trump"] = None if chosen == "No trump" else chosen
        if st.button(f"Record {pname(seat)}'s action", type="primary"):
            state.bids.append({"seat": seat, "action": action, **detail})
            if seat == 0 and state.bid_advice:
                state.auction_log.append({"bid_index": idx, "advice": state.bid_advice})
                state.bid_advice = []
            st.rerun()
        st.write("**Bidding log**")
        for b in state.bids:
            st.write(format_bid(b, players))

    if state.phase == "ask_alone":
        asker = next(b["seat"] for b in state.bids if b["action"] == "Vraag")
        st.subheader("5. Vraag alone")
        st.info(f"Nobody joined {pname(asker)}. They can now play Vraag alone.")
        if st.button(f"Confirm {pname(asker)} plays Vraag alone", type="primary"):
            state.confirmed_alone = True
            state.phase = "resolve"
            st.rerun()
        if st.button("Decline Vraag and redeal with the next dealer"):
            start_new_deal(rotate=True)
            st.rerun()

    # Resolve contract
    if state.phase == "resolve":
        result = rules.resolve(
            state.bids,
            state.dealer,
            state.turned_card,
            state.base_contract,
            state.troel_leader,
            state.troel_partner,
        )
        if result is None:
            st.warning(f"Everyone passed. {pname(next_seat(state.dealer))} deals next.")
            if st.button("Redeal with the next dealer", type="primary"):
                start_new_deal(rotate=True)
                st.rerun()
        elif result["contract"] in ("Troel", "Troela") and state.troel_partner is None:
            state.phase = "troel_partner"
            st.rerun()
        elif result["contract"] == "Vraag alleen" and not state.confirmed_alone:
            state.phase = "ask_alone"
            st.rerun()
        else:
            state.resolved = result
            start_contract(result)
            st.rerun()

    if state.phase == "exchange":
        record_exchange()

    if state.phase == "expose":
        st.subheader("Miserie op tafel")
        st.caption("Record all exposed hands before the opening lead.")
        declarers = state.miserie_players or [state.declarer]
        entries = {
            seat: st.text_input(f"{pname(seat)}'s 13 exposed cards")
            for seat in declarers
            if seat != 0
        }
        if st.button("Record exposed hands", type="primary"):
            try:
                exposed = {
                    **state.open_hands,
                    **{s: parse_cards(raw) for s, raw in entries.items()},
                }
                rules.validate_open_hands(
                    state.your_hand,
                    state.dealer,
                    state.turned_card,
                    exposed,
                    declaration=state.declaration,
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                state.open_hands = exposed
                state.phase = "play"
                st.rerun()

    # Play phase
    if state.phase == "play":
        contract = state.contract
        st.subheader("6. Play")
        if state.miserie_players:
            st.write(
                f"**Contract:** {contract} · **Declarers:** "
                + ", ".join(map(pname, state.miserie_players))
            )
        else:
            st.write(
                f"**Contract:** {contract} · **Declarer:** {pname(state.declarer)}"
            )
        if state.partner is not None:
            st.write(f"**Partner:** {pname(state.partner)}")
        forced = not state.played and contract in ("Troel", "Troela")
        if forced:
            required = (
                "the fourth ace"
                if contract == "Troel"
                else "the highest heart outside the declarer's hand"
            )
            st.info(f"{pname(state.partner)} must lead {required}.")
        if state.trump:
            st.write(f"**Trump:** {SUIT_NAMES[state.trump]}")
        elif contract == "Solo":
            st.write("**No trump**")
        open_hands = {
            seat: sorted(set(cards) - set(state.played))
            for seat, cards in state.open_hands.items()
        }
        for seat, cards in open_hands.items():
            st.write(
                f"**{pname(seat)}'s exposed hand:** "
                + " ".join(card_name(c) for c in cards)
            )
        expected = next_seat(state.trick[-1][0]) if state.trick else state.lead
        c1, c2, c3 = st.columns(3)
        c1.metric("Next to play", pname(expected))
        c2.metric("Completed tricks", sum(state.tricks_won))
        c3.metric("Cards entered", len(state.played))
        if state.tricks_won:
            st.write(
                "**Tricks won:** "
                + " · ".join(
                    f"{players[i]}: {n}" for i, n in enumerate(state.tricks_won)
                )
            )
        remaining = [c for c in state.your_hand if c not in state.played]
        if expected == 0 and remaining:
            st.write(
                "**Your remaining cards:** " + " ".join(card_name(c) for c in remaining)
            )
        if expected == 0 and remaining and not forced:
            # Start a short analysis automatically as soon as it becomes your turn.
            # A position fingerprint prevents Streamlit reruns from restarting it.
            position_key = repr(
                (
                    tuple(sorted(remaining)),
                    tuple(state.played_records),
                    tuple(state.trick),
                    tuple(state.tricks_won),
                    tuple(
                        (p, tuple(sorted(v))) for p, v in sorted(state.voids.items())
                    ),
                    state.lead,
                    state.trump,
                    state.contract,
                    state.declarer,
                    state.partner,
                    state.miserie_players,
                    open_hands,
                    state.exchange,
                    state.refused,
                )
            )
            if state.recommendation_position_key != position_key:
                state.recommendations = []
                try:
                    with st.spinner(
                        "Analysing your legal moves against sampled deals…"
                    ):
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
                            contract=contract,
                            target=int(state.target),
                            declarer=int(state.declarer),
                            partner=state.partner,
                            samples=180,
                            bids=state.bids,
                            time_budget_seconds=9.0,
                            dealer=state.dealer,
                            turned_card=state.turned_card,
                            declaration=state.declaration,
                            open_hands=open_hands or None,
                            exchange=state.exchange,
                            refused=state.refused,
                            miserie_players=state.miserie_players,
                        )
                    state.recommendation_position_key = position_key
                except Exception as exc:
                    st.warning(f"Automatic analysis could not complete: {exc}")
        with st.form("play_card_form", clear_on_submit=True):
            raw = st.text_input(
                f"Card played by {pname(expected)}", placeholder="H9", max_chars=3
            )
            submitted = st.form_submit_button("Record card")
        if submitted:
            try:
                cards = parse_cards(raw)
                if len(cards) != 1:
                    raise ValueError("Enter exactly one card.")
                card = cards[0]
                rules.validate_play(
                    state.your_hand,
                    state.played_records,
                    expected,
                    card,
                    state.dealer,
                    state.turned_card,
                    contract,
                    state.declarer,
                    state.partner,
                    declaration=state.declaration,
                    open_hands=open_hands or None,
                    exchange=state.exchange,
                    refused=state.refused,
                )
                if state.trick and card[0] != state.trick[0][1][0]:
                    state.voids[expected].add(state.trick[0][1][0])
                if forced:
                    state.trump = card[0]
                if expected == 0 and state.get("recommendations"):
                    state.decision_log.append(
                        {
                            "trick_number": sum(state.tricks_won) + 1,
                            "hand": list(remaining),
                            "trick": list(state.trick),
                            "chosen_card": card,
                            "recommendations": list(state.recommendations),
                        }
                    )
                    state.recommendations = []
                state.played.append(card)
                state.played_records.append((expected, card))
                state.trick.append((expected, card))
                if len(state.trick) == 4:
                    trump = state.trump
                    winner = strategy.trick_winner(state.trick, trump)
                    state.tricks_won[winner] += 1
                    state.last_trick = list(state.trick)
                    state.last_winner = winner
                    state.trick = []
                    state.lead = winner
                    if sum(state.tricks_won) == 13:
                        state.phase = "score"
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        if state.trick:
            st.write(
                "**Current trick:** "
                + " → ".join(f"{pname(s)}: {card_name(c)}" for s, c in state.trick)
            )
        if state.last_trick:
            with st.expander("Last completed trick", expanded=True):
                st.write(
                    " → ".join(
                        f"{pname(s)}: {card_name(c)}" for s, c in state.last_trick
                    )
                )
                st.write(f"Winner: **{pname(state.last_winner)}**")
        if expected == 0 and remaining and not forced:
            with st.expander("Live strategic recommendation", expanded=True):
                st.caption(
                    "Analysis starts automatically when it becomes your turn and runs for up to 9 seconds. Clearly inferior candidates may be pruned conservatively so more time is spent on competitive moves."
                )
                if st.button("Refresh analysis", key="refresh_live_analysis"):
                    state.recommendation_position_key = None
                    st.rerun()
                units, event = advice_units(state.miserie_players)
                for row in state.get("recommendations", []):
                    pruned_note = (
                        " · pruned after confidence-bound separation"
                        if row.get("pruned_early")
                        else ""
                    )
                    st.write(
                        f"**{card_name(row['card'])}** — expected {row['expected_value']:+.2f} {units}, {event} {row['success_probability']:.0%}, {row.get('evaluated_samples', row['samples'])} deals{pruned_note}"
                    )

    # Automatic scoring and next game
    if state.phase == "score":
        st.subheader("7. Automatic game scoring")
        tricks = list(state.tricks_won)
        contract = state.contract
        declarer = state.declarer
        partner = state.partner
        result = strategy.score_game(
            contract,
            state.target,
            tricks,
            declarer,
            partner,
            miserie_players=state.miserie_players,
        )
        st.write(
            "Tricks: " + " · ".join(f"{players[i]}: {tricks[i]}" for i in range(4))
        )
        if state.miserie_players:
            st.write(f"**{contract} results**")
            for player in state.miserie_players:
                outcome = "succeeded" if tricks[player] == state.target else "failed"
                st.write(f"{pname(player)} {outcome} with {tricks[player]} tricks.")
        else:
            st.write(
                f"**Contract:** {contract} · **Declaring side:** "
                + (
                    f"{pname(declarer)} + {pname(partner)}"
                    if partner is not None
                    else pname(declarer)
                )
            )
            st.metric(
                "Points per teammate"
                if partner is not None
                else "Contract settlement per opponent",
                f"{result['utility_per_opponent']:+d}",
            )
            st.caption(
                f"The declaring side took {result['side_tricks']} tricks "
                f"(declarer personally took {result['declarer_tricks']})."
            )
        score_rows = [
            {
                "Player": players[i],
                "Tricks": tricks[i],
                "Points this game": f"{result['score_changes'][i]:+d}",
                "New total": f"{state.scores[i] + result['score_changes'][i]:+d}",
            }
            for i in range(4)
        ]
        st.table(score_rows)
        if st.button("Apply calculated score and start next game", type="primary"):
            record = {
                "game_no": state.game_no,
                "players": list(players),
                "dealer": state.dealer,
                "turned_card": state.turned_card,
                "declaration": state.declaration,
                "declarations": state.declarations,
                "open_hands": state.open_hands,
                "exchange": state.exchange,
                "pre_exchange_hand": state.pre_exchange_hand,
                "refused": state.refused,
                "dealer_withdrew": state.dealer_withdrew,
                "hand": list(state.your_hand),
                "bids": list(state.bids),
                "contract": contract,
                "declarer": declarer,
                "miserie_players": state.miserie_players,
                "partner": partner,
                "trump": state.trump,
                "target": state.target,
                "opening_leader": state.opening_leader,
                "played_records": list(state.played_records),
                "tricks_won": tricks,
                "decision_log": list(state.decision_log),
                "auction_log": state.auction_log,
                "utility_per_opponent": result["utility_per_opponent"],
                "score_changes": list(result["score_changes"]),
                "scoring_version": 4,
                "advice_perspective": "actor",
            }
            if persist([*state.game_history, record]):
                start_new_deal(scored=True)
                st.rerun()

    # General rules / priority reference
    with st.expander("Contract priority at this table"):
        ranks = sorted(set(rules.PRIORITY.values()) - {rules.PRIORITY["Pass"]})
        st.write(
            "Lower to higher — "
            + " → ".join(
                " / ".join(
                    name
                    for name, priority in rules.PRIORITY.items()
                    if priority == rank
                )
                for rank in ranks
            )
        )

    with st.expander("How to interpret the strategy numbers"):
        st.markdown("""
        - **Expected utility** is the average contract value from your side's perspective. Higher is better for you, including when defending.
        - **Simultaneous Piccolo or Miserie** shows your expected leaderboard points and the chance of gaining points.
        - **Contract success probability** is the weighted share of sampled deals in which the declaring side fulfils the contract. Defenders aim to prevent this.
        - **Effective samples** adjusts for unequal weights from bidding-based hand inference. It can be lower than the raw simulation count.
        - The best card maximises expected utility, so a lower immediate trick chance can be correct if it improves the final hand result.
        """)


def display_decisions(decisions, miserie_players):
    units, event = advice_units(miserie_players)
    for decision in decisions:
        ranked = sorted(
            decision.get("recommendations", []),
            key=lambda row: row["expected_value"],
            reverse=True,
        )
        card = decision["chosen_card"]
        st.markdown(
            f"**Trick {decision['trick_number']} — you played {card_name(card)}.**"
        )
        chosen = next((row for row in ranked if row["card"] == card), None)
        if not chosen:
            st.caption("No estimate for this move.")
            continue
        best = ranked[0]
        gap = best["expected_value"] - chosen["expected_value"]
        st.write(
            f"Top estimate {card_name(best['card'])} ({best['expected_value']:+.2f}), "
            f"chosen card {chosen['expected_value']:+.2f}, gap {gap:.2f} {units}."
        )
        st.caption(
            f"Top estimates with {event} — "
            + ", ".join(
                f"{card_name(row['card'])} ({row['expected_value']:+.2f}, {row['success_probability']:.0%})"
                for row in ranked[:5]
            )
        )
        hindsight = decision.get("hindsight_ranking", [])
        played = next((row for row in hindsight if row["card"] == card), None)
        if played:
            top = hindsight[0]
            st.caption(
                f"Hindsight using the full deal — top simulated card {card_name(top['card'])} "
                f"({top['utility']:+.0f}), your card {played['utility']:+.0f}. "
                "This diagnostic uses cards hidden during play."
            )


def display_game(game, index):
    names = game_history.player_names(game)
    if not names:
        raise ValueError("Missing or invalid player names.")
    number = game.get("game_no", index + 1)
    miserie_players = game.get("miserie_players")
    declarers = miserie_players or [game["declarer"]]
    title = f"Game {number} · {game['contract']} · " + ", ".join(
        names[p] for p in declarers
    )
    with st.expander(title):
        st.write(
            f"Dealer: **{names[game['dealer']]}** · Trump: **{SUIT_NAMES.get(game.get('trump'), 'No trump')}**"
        )
        st.write(
            "Bidding: " + " → ".join(format_bid(b, names) for b in game.get("bids", []))
        )
        for entry in game.get("auction_log", []):
            st.write(f"**Auction estimates for bid {entry['bid_index'] + 1}**")
            display_bid_advice(entry["advice"][:5])
        for card, owner in game.get("refused", []):
            st.write(f"{names[owner]} declined the exchange for {card_name(card)}.")
        if game.get("exchange"):
            turned, requested, owner = game["exchange"]
            st.write(
                f"Dealer traded {card_name(turned)} for {names[owner]}'s {card_name(requested)}."
            )
        if game.get("dealer_withdrew"):
            st.write("The dealer withdrew from Miserie.")
        for field, heading in [
            ("bid_advice", "Auction estimates"),
            ("join_advice", "Join estimates"),
        ]:
            if game.get(field):
                st.write(f"**{heading}**")
                display_bid_advice(game[field][:5])
        if game.get("tricks_won"):
            st.write(
                "Tricks: "
                + " · ".join(
                    f"{names[i]}: {n}" for i, n in enumerate(game["tricks_won"])
                )
            )
        changes = strategy.cumulative_scores([game])
        st.write(
            "**Points:** " + " · ".join(f"{names[i]} {changes[i]:+d}" for i in range(4))
        )
        records = game.get("played_records", [])
        if records:
            st.write(
                "Played cards: "
                + " → ".join(f"{names[s]} {card_name(c)}" for s, c in records)
            )
        if game.get("decision_log"):
            st.caption(
                "These estimates reflect the heuristic model at the time of play."
            )
            display_decisions(game["decision_log"], miserie_players)
        if len(records) != 52 or len(game.get("hand", [])) != 13:
            st.caption("This log lacks a complete hand or play record for replay.")
            return
        st.divider()
        if st.button("Run post-game analysis of every move", key=f"posthoc_{index}"):
            with st.spinner(
                "Reconstructing your decisions and comparing legal alternatives…"
            ):
                try:
                    analysis = strategy.analyse_recorded_game(
                        game,
                        time_budget_per_move=0.65,
                        seed=20261226 + int(number),
                    )
                except Exception as exc:
                    st.error(f"Post-game analysis failed. {exc}")
                else:
                    updated = list(state.game_history)
                    updated[index] = {
                        **game,
                        "posthoc_analysis": analysis,
                        "posthoc_perspective": "actor",
                    }
                    if persist(updated):
                        game = updated[index]
                        st.success(f"Saved the analysis of {len(analysis)} decisions.")
        if game.get("posthoc_analysis"):
            st.markdown("**Post-game move review**")
            st.caption(
                "Estimates use the recorded public information and your hand at each decision. Simulated play is heuristic."
            )
            display_decisions(game["posthoc_analysis"], miserie_players)


with log_tab:
    st.subheader("Game log and post-game explanations")
    history = state.game_history
    if not history:
        st.info("Completed games will appear here after you apply their score.")
    for index in reversed(range(len(history))):
        try:
            display_game(history[index], index)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError) as exc:
            st.warning(f"Log entry {index + 1} is incomplete or invalid. {exc}")
