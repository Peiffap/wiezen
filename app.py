import secrets
import sqlite3

import streamlit as st

import game_history
import live_advice
import manual_entry
import practice
import practice_coach
import practice_review
import rules
import strategy
from live_advice import SUIT_NAMES, card_name
from manual_entry import parse_cards

st.set_page_config(page_title="Wiezen Assistant", page_icon="🂡", layout="wide")
state = st.session_state


def next_seat(seat):
    return (seat + 1) % 4


def seat_order(start):
    return [(start + i) % 4 for i in range(4)]


def start_new_deal(*, rotate=False, scored=False):
    live_advice.discard(state)
    if rotate:
        archive_review(
            dict(
                phase="Done",
                source="manual",
                players=state.players,
                game_no=state.game_no,
                dealer=state.dealer,
                turned=state.turned_card,
                hand=state.your_hand,
                declaration=(state.base_contract, state.troel_leader)
                if state.base_contract
                else None,
                contract="Redeal",
                side=[],
                scores=[0] * 4,
                trump=None,
                records=[],
                bids=[(b["seat"], b["action"], b.get("trump")) for b in state.bids],
                refused=state.refused,
                exchange=None,
            )
        )
    state.pop("pending_manual", None)
    state.pop("previous_turned", None)
    if rotate or scored:
        state.dealer = next_seat(state.dealer)
    if scored:
        state.game_no += 1
    state.update(
        phase="hand",
        manual_key="manual-" + secrets.token_hex(12),
        your_hand=[],
        played=[],
        played_records=[],
        undo_plays=[],
        redo_cards=[],
        play_revision=0,
        entry_revision=0,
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
        play_actor=None,
        opening_leader=None,
        bids=[],
        decision_log=[],
        auction_log=[],
    )


def archive_review(view):
    key = state.manual_key
    if state.get("latest_manual") == key:
        return
    try:
        practice_review.archive_manual(key, view)
        state.latest_manual = key
    except (OSError, sqlite3.Error, ValueError) as exc:
        state.archive_error = str(exc)


def persist(updated):
    try:
        state.game_history = game_history.save_history(state.game_history, updated)
    except (OSError, ValueError) as exc:
        st.error(f"Could not save game history. {exc}")
        return False
    return True


def scoreboard_button():
    return st.button(
        "Start new scoreboard",
        help="Start Game 1 with everyone at zero. Keep the seats, dealer, saved games and reviews.",
    )


def reset_scoreboard(names, dealer):
    start = game_history.scoreboard_start(names, dealer)
    if not persist([*state.game_history, start]):
        return False
    state.update(game_no=1, dealer=dealer)
    return True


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
        play_actor=result["leader"],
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
    players = state.players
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
    owner = st.selectbox(
        "Holder of the requested card",
        [p for p in range(4) if p != dealer],
        format_func=players.__getitem__,
        key="draft_holder",
    )
    refuse = owner in (state.miserie_players or []) and st.checkbox(
        "Holder refuses the exchange", key="draft_refuse"
    )
    manual_entry.picker(
        "draft_requested", owner, f"Request from {players[owner]}", refuse=refuse
    )
    raw = st.text_input(
        "Requested card", key="draft_requested", max_chars=3, placeholder="C2"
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
                state.pop("draft_requested", None)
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


def assist():
    if "phase" not in state:
        number, names, dealer = game_history.next_table(state.game_history)
        state.update(game_no=number, players=names, dealer=dealer, phase="players")

    players = state.players
    state.scores = game_history.leaderboard(state.game_history, players)

    # Persistent table setup
    if state.phase == "players":
        st.title("Wiezen Assistant")
        st.caption("Players → hand → turned card → declarations → bidding → play")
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
                key = f"player_name_{i}"
                state.setdefault(key, defaults[i])
                names.append(st.text_input(labels[i], key=key))
        with st.container(horizontal=True):
            save_players = st.button("Save players and continue", type="primary")
            reset = scoreboard_button()
        if save_players or reset:
            clean = [n.strip() for n in names]
            if any(not n for n in clean):
                st.error("Please enter all four names.")
            elif len({n.casefold() for n in clean}) != 4:
                st.error("Each player needs a distinct name.")
            elif not reset or reset_scoreboard(clean, state.dealer):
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
            state.dealer = state.get("draft_dealer", state.dealer)
            state.phase = "players"
            st.rerun()
        if state.phase not in ("players", "hand", "resolve", "ask_alone") and st.button(
            "Abandon game & redeal",
            help="No score is applied. The same dealer deals again.",
        ):
            start_new_deal(rotate=False)
            st.rerun()

        live_advice.search_controls()
        live_advice.reconcile(state, active=True)
        if state.get("latest_manual"):
            st.button(
                "Review last deal",
                on_click=practice_coach.open_deal,
                args=(state.latest_manual,),
            )
        if error := state.pop("archive_error", None):
            st.warning(f"Could not archive this review. {error}")

    # Deal and own hand
    if state.phase == "hand":
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("2. Dealer and your hand", width="content")
            if scoreboard_button() and reset_scoreboard(
                players, state.get("draft_dealer", state.dealer)
            ):
                st.rerun()
        dealer_options = list(players)
        if players[0].casefold() != "you":
            dealer_options[0] += " (you)"
        state.setdefault("draft_dealer", state.dealer)
        dealer_idx = st.selectbox(
            "Who is dealing this game?",
            range(4),
            key="draft_dealer",
            help="The dealer moves one seat left after scoring, an all-pass auction or a declined Vraag.",
            format_func=lambda i: dealer_options[i],
        )
        manual_entry.picker("draft_hand", 0, "Your hand")
        hand_raw = st.text_input(
            "Your 13 cards",
            key="draft_hand",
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
                previous = state.pop("previous_turned", None)
                if previous in rules.DECK and (previous in cards) == (dealer_idx == 0):
                    state.draft_turned = previous
                state.bid_order = seat_order(next_seat(dealer_idx))
                state.declarations = {}
                state.phase = "trump"
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    if state.phase in ("trump", "troel", "auction") and not state.bids:
        with st.container(horizontal=True):
            st.button("Edit hand", on_click=manual_entry.edit_setup, args=("hand",))
            if state.turned_card:
                st.button(
                    "Edit turned card",
                    on_click=manual_entry.edit_setup,
                    args=("trump",),
                )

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
            record = st.button(f"Record {pname(seat)}'s declaration", type="primary")
            finish = (
                idx < 3
                and declaration == "No Troel"
                and st.button(
                    "All remaining players say No Troel"
                    if idx
                    else "Everyone says No Troel"
                )
            )
            if record or finish:
                declarations = {**state.declarations, seat: declaration}
                if finish:
                    declarations.update(dict.fromkeys(order[idx:], "No Troel"))
                try:
                    rules.validate_declarations(
                        state.your_hand, declarations, state.dealer, state.turned_card
                    )
                except ValueError as exc:
                    st.error(str(exc))
                    return None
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
        partner = st.selectbox(
            "Partner", candidates, format_func=pname, key="draft_partner"
        )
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
                return None
            state.troel_partner = partner
            state.phase = "resolve"
            st.rerun()

    # Every auction starts with a public turned-up card.
    if state.phase == "trump":
        st.subheader("3. Turn up the dealer's last card")
        st.write(
            "Enter the last card dealt to the dealer. Its suit is the default trump."
        )
        manual_entry.picker(
            "draft_turned", state.dealer, f"Turned card · {pname(state.dealer)}"
        )
        raw = st.text_input(
            "Turned-up card", key="draft_turned", placeholder="e.g. H7", max_chars=3
        )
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
        seat = rules.next_bidder(state.dealer, state.bids)
        if seat is None:
            state.phase = "resolve"
            st.rerun()
        idx = len(state.bids)
        options = rules.bid_options(state.bids, state.turned_card, state.base_contract)
        clicked = practice.manual_table(state, seat, bids=options)
        with st.expander("Enter bid with dropdowns"):
            action = st.selectbox(
                "Action", list(options), key=f"bid_action_{state.game_no}_{idx}"
            )
            suit = None
            if action.startswith("Abondance") or action == "Solo":
                choices = options[action]
                chosen = st.selectbox(
                    "Choose trump",
                    [s or "No trump" for s in choices],
                    format_func=lambda s: SUIT_NAMES.get(s, s),
                    key=f"trump_bid_{idx}_{action}",
                )
                suit = None if chosen == "No trump" else chosen
            submitted = st.button(f"Record {pname(seat)}'s action", type="primary")
        if submitted or clicked:
            if clicked:
                action, suit = clicked
            detail = {}
            if action == "Meegaan":
                detail["joins"] = next(
                    b["seat"] for b in state.bids if b["action"] == "Vraag"
                )
            if action.startswith("Abondance") or action == "Solo":
                detail["trump"] = suit
            if seat == 0:
                live_advice.log_bid(state)
            state.bids.append({"seat": seat, "action": action, **detail})
            st.rerun()

        if seat == 0:
            live_advice.auction_adviser(state)

    if state.phase == "ask_alone":
        asker = next(b["seat"] for b in state.bids if b["action"] == "Vraag")
        clicked = practice.manual_table(state, asker)
        with st.expander("Enter the asker's decision with buttons"):
            accept = st.button(f"Confirm {pname(asker)} plays Vraag alone")
            decline = st.button("Decline Vraag and redeal with the next dealer")
        if accept or clicked == "Play alone":
            live_advice.log_bid(state)
            state.confirmed_alone = True
            state.phase = "resolve"
            st.rerun()
        if decline or clicked == "Pass & redeal":
            start_new_deal(rotate=True)
            st.rerun()

        if asker == 0:
            live_advice.auction_adviser(state)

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
        st.subheader("Miserie op tafel · Reveal hands")
        st.write(
            "Enter the 13 cards of each open declarer before the first lead. Everyone can see these hands throughout play."
        )
        declarers = state.miserie_players or [state.declarer]
        if 0 in declarers:
            st.write(
                "**Your exposed hand · already recorded**  "
                + " ".join(map(card_name, state.your_hand))
            )
        seats = [seat for seat in declarers if seat]
        if state.dealer in seats:
            state.setdefault(f"expose_{state.dealer}", state.turned_card)
        seat = (
            st.radio(
                "Assign cards to",
                seats,
                format_func=pname,
                horizontal=True,
                key="draft_expose_seat",
            )
            if len(seats) > 1
            else seats[0]
        )
        manual_entry.picker(
            f"expose_{seat}", seat, f"Exposed hand · {pname(seat)}", seats=seats
        )
        entries = {
            seat: st.text_input(
                f"{pname(seat)}'s 13 exposed cards",
                key=f"expose_{seat}",
                placeholder="H9 HJ HA C2 C10 CQ DK D8 S3 S9 SJ SQ SA",
            )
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

    # Corrections stop at the start of play or a confirmed settlement.
    redo = False
    if state.phase in ("play", "score") and (state.played or state.redo_cards):
        undo_col, redo_col = st.columns(2)
        if state.played:
            seat, last = state.played_records[-1]
            undo_col.button(
                f"Undo {pname(seat)} · {card_name(last)}",
                key="undo_card",
                on_click=practice.undo_play,
                shortcut="ArrowLeft",
            )
        if state.redo_cards:
            seat, card = state.redo_cards[-1]
            redo = redo_col.button(
                f"Redo {pname(seat)} · {card_name(card)}",
                key="redo_card",
                shortcut="ArrowRight",
            )

    # Play phase
    if state.phase == "play":
        contract = state.contract
        forced = not state.played and contract in ("Troel", "Troela")
        if forced:
            required = (
                "the fourth ace"
                if contract == "Troel"
                else "the highest heart outside the declarer's hand"
            )
            st.info(f"{pname(state.partner)} must lead {required}.")
        codec = strategy.require_native().cards
        played = codec.mask(state.played)
        open_hands = {
            seat: sorted(codec.remaining(codec.mask(cards), played))
            for seat, cards in state.open_hands.items()
        }
        expected = state.play_actor
        remaining = [c for c in state.your_hand if c not in state.played]
        legal = []
        if expected == 0:
            legal = strategy.legal_cards(remaining, state.trick, state.trump)
            if forced:
                legal = [strategy._forced_opening(contract, 0, remaining, 0, [])]
        clicked = practice.manual_table(state, expected, cards=legal)
        with st.form("play_card_form", clear_on_submit=True):
            raw = st.text_input(
                f"Card played by {pname(expected)}", placeholder="H9", max_chars=3
            )
            submitted = st.form_submit_button("Record card")
        if submitted or clicked or redo:
            try:
                cards = parse_cards(state.redo_cards[-1][1] if redo else clicked or raw)
                if len(cards) != 1:
                    raise ValueError("Enter exactly one card.")
                card = cards[0]
                practice.validate_manual_card(state, expected, card)
                records = [*state.played_records, (expected, card)]
                trump = card[0] if forced else state.trump
                won, lead, actor, voids = strategy.require_native().play_prefix(
                    codec.records(records),
                    state.opening_leader,
                    trump,
                    contract,
                    state.target,
                    state.declarer,
                    state.partner,
                )
                settled = len(records) % 4 == 0 and strategy.payouts_fixed(
                    contract, state.target, won, state.declarer, state.miserie_players
                )
                recommendations = live_advice.finish(state)
                practice.remember_play(state, expected, card)
                if expected == 0 and recommendations:
                    state.decision_log.append(
                        {
                            "trick_number": sum(state.tricks_won) + 1,
                            "hand": list(remaining),
                            "trick": list(state.trick),
                            "chosen_card": card,
                            "recommendations": recommendations,
                        }
                    )
                state.played.append(card)
                state.update(
                    played_records=records,
                    trump=trump,
                    lead=lead,
                    play_actor=actor,
                    trick=records[len(records) // 4 * 4 :],
                    tricks_won=won,
                    voids={p: set(suits) for p, suits in enumerate(voids)},
                    phase="score" if settled else "play",
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

        if expected == 0 and remaining and not forced:
            live_advice.play_adviser(state, remaining, open_hands)

    # Automatic scoring and next game
    if state.phase == "score":
        st.subheader("Review settlement")
        st.write(
            "Last trick · "
            + " → ".join(
                f"{pname(seat)} {card_name(card)}"
                for seat, card in state.played_records[-4:]
            )
        )
        tricks = list(state.tricks_won)
        if sum(tricks) < 13:
            st.info(
                f"All payouts are fixed after {sum(tricks)} tricks. No further plays are needed."
            )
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
        record = {
            "game_no": state.game_no,
            "review_key": state.manual_key,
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
            "ended_early": sum(tricks) < 13,
            "decision_log": list(state.decision_log),
            "auction_log": state.auction_log,
            "utility_per_opponent": result["utility_per_opponent"],
            "score_changes": list(result["score_changes"]),
            "scoring_version": 4,
            "advice_perspective": "actor",
        }
        state.pending_manual = record
        st.button(
            "Review this deal",
            on_click=practice_coach.open_deal,
            args=(state.manual_key,),
        )
        st.caption(
            "Check the last trick before applying the score. You can still undo cards. Applying saves the deal and starts review."
        )
        if st.button("Apply calculated score and start next game", type="primary"):
            if persist([*state.game_history, record]):
                archive_review(practice_review.manual_view(record))
                start_new_deal(scored=True)
                st.rerun()

    return state.get("advice_job")


def reference():
    # General rules / priority reference
    with st.expander("Contract priority at this table"):
        priority_table = dict(strategy.require_native().BID_PRIORITIES)
        ranks = sorted(set(priority_table.values()) - {priority_table["Pass"]})
        st.write(
            "Lower to higher — "
            + " → ".join(
                " / ".join(
                    name
                    for name, priority in priority_table.items()
                    if priority == rank
                )
                for rank in ranks
            )
        )

    with st.expander("How to interpret the estimates"):
        st.markdown("""
        - **Your points** estimates the change to your leaderboard total at the end of the deal.
        - **Gain points** estimates your chance of a positive settlement. A neutral result is possible.
        - **Deals** counts sampled distributions of the hidden cards. Late in play, the same distribution can recur.
        - Simulated players search from their own information. They use the scores of earlier trials to guide later choices. Estimates can change with more samples.
        """)


def main():
    page = practice.navigation()
    # Keep both fragment parents stable even if a refresh is already in flight.
    # Return normally so Streamlit unregisters the previous page's fragments.
    table = st.container()
    archive = st.container()
    if page != "Assist":
        live_advice.reconcile(state, active=False)
        live_advice.panel(None)
    if page != "Review":
        state.pop("position_ticket", None)
        state.pop("archive_ticket", None)
        try:
            native = strategy.require_native()
        except RuntimeError as exc:
            live_advice.reconcile(state, active=False)
            with table:
                st.error(str(exc))
                st.info("Open Review to read saved results and download games.")
            return
    if page == "Play":
        with table:
            practice.render(native)
        return

    if "game_history" not in state:
        try:
            state.game_history = game_history.load_history()
        except (OSError, ValueError) as exc:
            st.error(
                f"Could not read the game log. Check the file before playing. {exc}"
            )
            if page == "Assist":
                return

    if page == "Review":
        try:
            with archive:
                practice_coach.render()
        except (OSError, sqlite3.Error, ValueError, RuntimeError) as exc:
            st.error(f"Could not open reviews. {exc}")
        return

    with table:
        job = assist()
    live_advice.panel(job)
    with st.container():
        reference()


main()
