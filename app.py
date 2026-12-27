import re
import json
from pathlib import Path
import streamlit as st
import strategy

st.set_page_config(page_title="Wiezen Assistant", page_icon="🂡", layout="wide")
SUITS = ["H", "C", "D", "S"]
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
RVAL = {r: i for i, r in enumerate(RANKS)}
SUIT_NAMES = {"H": "Hearts", "C": "Clubs", "D": "Diamonds", "S": "Spades"}

# Contract priority follows the ordering presented in the Wikipedia scoring table,
# with Vraag/Alleen and Piccolo placed below the special contracts. Local tables vary.
PRIORITY = {
    "Vraag": 1, "Vraag alleen": 1, "Vraag + meegaan": 1, "Piccolo": 2,
    "Abondance 9": 3, "Abondance 10": 4, "Miserie": 5,
    "Abondance 11": 6, "Abondance 12": 7, "Abondance 13": 10, "Troel": 8, "Troela": 8,
    "Miserie op tafel": 9, "Solo": 10, "Solo slim": 11,
}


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


def winner_index(trick, trump):
    lead_suit = trick[0][1][0]
    def strength(item):
        _, card = item
        tier = 2 if trump and card[0] == trump else 1 if card[0] == lead_suit else 0
        return tier, RVAL[card[1:]]
    return max(range(len(trick)), key=lambda i: strength(trick[i]))


HISTORY_FILE = Path(__file__).with_name("wiezen_game_history.json")

def load_game_history():
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []

def save_game_history(history):
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")

def init_state():
    defaults = {
        "players_configured": False, "players": ["You", "Left", "Across", "Right"],
        "dealer": 0, "game_no": 1, "scores": [0, 0, 0, 0], "phase": "players",
        "your_hand": [], "played": [], "played_records": [], "trick": [],
        "tricks_won": [0, 0, 0, 0], "voids": {i: set() for i in range(4)},
        "declarations": {}, "declaration_order": [], "declaration_index": 0,
        "troel_leader": None, "troel_partner": None, "forced_card": None,
        "turned_card": None, "trump": None, "bids": [], "bid_order": [], "bid_index": 0,
        "asker": None, "meegaan": None, "contract": None, "declarer": None,
        "partner": None, "target": 8, "opening_leader": None, "lead": None,
        "last_trick": [], "last_winner": None, "irregularities": [], "round_passes": 0,
        "game_history": load_game_history(), "decision_log": [], "recommendations": [],
        "recommendation_position_key": None,
        "bid_stage": "initial", "join_order": [], "join_index": 0,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def start_new_deal(keep_dealer=True, rotate=False):
    dealer = st.session_state.dealer
    if rotate:
        dealer = next_seat(dealer)
    players = list(st.session_state.players)
    scores = list(st.session_state.scores)
    history = list(st.session_state.get("game_history", []))
    game_no = st.session_state.game_no + (1 if rotate else 0)
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    init_state()
    st.session_state.players = players
    st.session_state.players_configured = True
    st.session_state.dealer = dealer
    st.session_state.scores = scores
    st.session_state.game_history = history
    st.session_state.game_no = game_no
    st.session_state.phase = "hand"


def reset_play_state():
    st.session_state.played = []
    st.session_state.played_records = []
    st.session_state.trick = []
    st.session_state.tricks_won = [0, 0, 0, 0]
    st.session_state.voids = {i: set() for i in range(4)}
    st.session_state.last_trick = []
    st.session_state.last_winner = None
    st.session_state.irregularities = []


def infer_forced_card(contract, leader, hand):
    if contract == "Troel":
        return st.session_state.forced_card
    if contract == "Troela":
        return st.session_state.forced_card
    return None


init_state()
# The persistent game log is the source of truth for the leaderboard.
st.session_state.scores = strategy.cumulative_scores(st.session_state.game_history)
players = st.session_state.players

game_tab, log_tab = st.tabs(["Game", "Game log & explanations"])

with game_tab:
    st.title("🂡 Wiezen Assistant")
    st.caption("A simple table-first flow: players → dealer → Troel/Troela check → trump → bidding → play.")

    # Persistent table setup
    if st.session_state.phase == "players":
        st.subheader("1. Players")
        st.write("Enter the players in seating order, starting with you and moving to your left.")
        cols = st.columns(4)
        defaults = st.session_state.players
        names = []
        labels = ["You", "To your left", "Across from you", "To your right"]
        for i, col in enumerate(cols):
            with col:
                names.append(st.text_input(labels[i], value=defaults[i], key=f"player_name_{i}"))
        if st.button("Save players and continue", type="primary"):
            clean = [n.strip() for n in names]
            if any(not n for n in clean):
                st.error("Please enter all four names.")
            elif len({n.casefold() for n in clean}) != 4:
                st.error("Each player needs a distinct name.")
            else:
                st.session_state.players = clean
                st.session_state.players_configured = True
                st.session_state.dealer = 0  # default: you
                st.session_state.phase = "hand"
                st.rerun()

    players = st.session_state.players

    def pname(seat):
        return players[seat]

    with st.sidebar:
        st.header(f"Game {st.session_state.game_no}")
        st.write(f"**Dealer:** {pname(st.session_state.dealer)}")
        st.write(f"**Next dealer after a completed game:** {pname(next_seat(st.session_state.dealer))}")
        st.divider()
        st.subheader("Leaderboard")
        for i, name in enumerate(players):
            st.write(f"{name}: **{st.session_state.scores[i]}**")
        if st.button("Edit player names"):
            st.session_state.phase = "players"
            st.rerun()
        if st.button("Abandon game & redeal", help="No score is applied. The same dealer deals again."):
            start_new_deal(rotate=False)
            st.info("Game abandoned. Same dealer; no points applied.")
            st.rerun()

    # Deal and own hand
    if st.session_state.phase == "hand":
        st.subheader("2. Dealer and your hand")
        st.write("The dealer starts as you. After each completed game, the dealer rotates one seat to the left.")
        dealer_options = [f"{players[i]}{' (you)' if i == 0 else ''}" for i in range(4)]
        dealer_idx = st.selectbox("Who is dealing this game?", range(4), index=st.session_state.dealer,
                                  format_func=lambda i: dealer_options[i])
        hand_raw = st.text_input("Your 13 cards", value="", placeholder="H9 HJ HA C2 C10 CQ DK D8 S3 S9 SJ SQ SA")
        if st.button("Save hand and begin Troel/Troela check", type="primary"):
            try:
                cards = parse_cards(hand_raw)
                if len(cards) != 13:
                    raise ValueError(f"Enter exactly 13 cards (currently {len(cards)}).")
                st.session_state.dealer = dealer_idx
                st.session_state.your_hand = cards
                st.session_state.declaration_order = seat_order(next_seat(dealer_idx))
                st.session_state.declaration_index = 0
                st.session_state.declarations = {}
                st.session_state.phase = "troel"
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    # Troel/Troela declaration round
    if st.session_state.phase == "troel":
        st.subheader("3. Troel / Troela declarations")
        order = st.session_state.declaration_order
        idx = st.session_state.declaration_index
        if idx < 4:
            seat = order[idx]
            st.info(f"{pname(seat)} speaks now (starting left of the dealer, clockwise).")
            options = ["No Troel", "Troel (3 aces)", "Troela (4 aces)"]
            declaration = st.radio("Declaration", options, horizontal=True, key=f"decl_{st.session_state.game_no}_{idx}")
            if st.button(f"Record {pname(seat)}'s declaration", type="primary"):
                if seat == 0:
                    ace_count = sum(c[1:] == "A" for c in st.session_state.your_hand)
                    if declaration == "Troel (3 aces)" and ace_count < 3:
                        st.error("Your hand has fewer than three aces.")
                    if declaration == "Troela (4 aces)" and ace_count != 4:
                        st.error("Your hand does not contain all four aces.")
                st.session_state.declarations[seat] = declaration
                st.session_state.declaration_index += 1
                if st.session_state.declaration_index == 4:
                    declarers = [(s, d) for s, d in st.session_state.declarations.items() if d != "No Troel"]
                    if declarers:
                        # If multiple declarations are entered, preserve first speaker as lead declaration.
                        leader, dec = declarers[0]
                        st.session_state.troel_leader = leader
                        st.session_state.contract = "Troela" if dec.startswith("Troela") else "Troel"
                        st.session_state.declarer = leader
                        st.session_state.phase = "troel_partner"
                    else:
                        st.session_state.phase = "trump"
                st.rerun()
        st.write("**Recorded so far**")
        for s in order[:idx]:
            st.write(f"{pname(s)} — {st.session_state.declarations[s]}")

    # Partner confirmation for Troel/Troela
    if st.session_state.phase == "troel_partner":
        leader = st.session_state.troel_leader
        contract = st.session_state.contract
        st.subheader(f"4. {contract} partner")
        st.write(f"{pname(leader)} declared {contract}. Record who says **'with me'**.")
        candidates = [i for i in range(4) if i != leader]
        partner = st.selectbox("Partner", candidates, format_func=pname)
        if contract == "Troela":
            st.caption("Wikipedia rule: partner is the holder of the highest heart not held by the player with all four aces; the forced lead establishes hearts as trump.")
        else:
            st.caption("Troel partner holds the fourth ace; that ace is the forced opening card and its suit becomes trump.")
        if st.button("Confirm partner", type="primary"):
            st.session_state.troel_partner = partner
            st.session_state.partner = partner
            st.session_state.phase = "troel_auction"
            st.session_state.bid_order = seat_order(next_seat(st.session_state.dealer))
            st.session_state.bid_index = 0
            st.session_state.bids = []
            st.rerun()

    # Turned-up trump when no Troel/Troela
    if st.session_state.phase == "trump":
        st.subheader("4. Turn up the dealer's last card")
        st.write("Enter the last card dealt to the dealer. Its suit is the default trump.")
        raw = st.text_input("Turned-up card", placeholder="e.g. H7", max_chars=3)
        if st.button("Reveal trump and continue", type="primary"):
            try:
                cards = parse_cards(raw)
                if len(cards) != 1:
                    raise ValueError("Enter exactly one card.")
                if cards[0] in st.session_state.your_hand:
                    st.warning("This card is in your hand; check the entry (the dealer's last card should be outside your hand unless you are dealer).")
                st.session_state.turned_card = cards[0]
                st.session_state.trump = cards[0][0]
                st.session_state.phase = "auction"
                st.session_state.bid_order = seat_order(next_seat(st.session_state.dealer))
                st.session_state.bid_index = 0
                st.session_state.bids = []
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

    # Auction turn-by-turn
    if st.session_state.phase in ("auction", "troel_auction"):
        st.subheader("5. Bidding")
        is_troel = st.session_state.phase == "troel_auction"
        order = st.session_state.bid_order
        idx = st.session_state.bid_index
        if is_troel:
            st.caption("Troel/Troela has been announced. Only bids ranked above it may overcall; otherwise Troel/Troela stands.")
        else:
            st.caption("Bidding starts left of the dealer and proceeds clockwise. Record each player's spoken choice in order.")
        if idx < 4:
            seat = order[idx]
            st.info(f"{pname(seat)}'s turn to speak.")
            base_options = ["Pass", "Vraag", "Meegaan", "Piccolo", "Abondance 9", "Abondance 10", "Miserie", "Abondance 11", "Abondance 12", "Abondance 13", "Miserie op tafel", "Solo", "Solo slim"]
            if is_troel:
                options = [x for x in base_options if x in ("Pass", "Miserie op tafel", "Solo", "Solo slim") or x.startswith("Abondance") and PRIORITY[x] > PRIORITY["Troel"]]
            else:
                options = base_options
            if seat == 0:
                with st.expander("Monte Carlo auction-tree analysis", expanded=False):
                    st.caption("Evaluates Pass, Vraag, and higher contracts by sampling complete deals, modelling the remaining auction, and scoring the resulting game. Up to 30 seconds; the same sampled deals are reused across root actions.")
                    advice_context = (st.session_state.game_no, idx, is_troel, st.session_state.turned_card, tuple((b.get("seat"), b.get("action")) for b in st.session_state.bids))
                    if st.button("Analyse auction (up to 30s)", key=f"bid_advice_{st.session_state.game_no}_{idx}"):
                        st.session_state.bid_advice = []
                        st.session_state.bid_advice_context = None
                        try:
                            with st.spinner("Searching auction continuations and simulating resulting games..."):
                                st.session_state.bid_advice = strategy.auction_tree_advice(
                                    st.session_state.your_hand, dealer=st.session_state.dealer,
                                    turned_card=st.session_state.turned_card,
                                    bids=st.session_state.bids, phase="auction",
                                    bid_order=st.session_state.bid_order, time_budget=30.0,
                                    troel_overcall=is_troel,
                                    base_contract=st.session_state.contract if is_troel else None,
                                    base_declarer=st.session_state.troel_leader if is_troel else None,
                                    base_partner=st.session_state.troel_partner if is_troel else None)
                            st.session_state.bid_advice_context = advice_context
                        except Exception as exc:
                            st.error(f"Could not analyse auction: {exc}")
                    advice = (st.session_state.get("bid_advice", [])
                              if st.session_state.get("bid_advice_context") == advice_context else [])
                    if advice:
                        st.caption(f"{advice[0]['samples']} sampled deals · {advice[0]['elapsed_seconds']:.1f}s elapsed.")
                        for item in advice[:12]:
                            trump_label = f" ({SUIT_NAMES[item['trump']]})" if item.get("trump") else ""
                            st.write(f"**{item['action']}{trump_label}** — expected score for you {item['expected_score']:+.2f}; positive-score frequency {item['success_probability']:.0%}; your expected tricks {item['expected_tricks']:.1f}.")
                        st.caption("Approximate stochastic opponent policies and heuristic trick play; rankings are comparative estimates, not calibrated probabilities. Pass includes simulated continuation of the auction.")
            action = st.selectbox("Action", options, key=f"bid_action_{st.session_state.game_no}_{idx}")
            detail = {}
            if action == "Meegaan":
                askers = [b["seat"] for b in st.session_state.bids if b["action"] == "Vraag"]
                if askers:
                    detail["joins"] = st.selectbox("Go with", askers, format_func=pname, key=f"join_{idx}")
                else:
                    st.warning("No Vraag has been recorded yet; choose another action.")
            if action.startswith("Abondance") or action == "Solo":
                trump_choices = SUITS + (["Turned-up trump"] if st.session_state.turned_card else [])
                detail["trump"] = st.selectbox("Choose trump", trump_choices, format_func=lambda s: SUIT_NAMES[s] if s in SUITS else f"Turned-up ({SUIT_NAMES[st.session_state.turned_card[0]]})", key=f"trump_bid_{idx}")
            if action == "Abondance 13":
                st.caption("Abondance 13 is treated as Solo; Solo slim applies when the turned-up trump and normal dealer-left lead are retained.")
            if st.button(f"Record {pname(seat)}'s action", type="primary"):
                if action == "Meegaan" and not any(b["action"] == "Vraag" for b in st.session_state.bids):
                    st.error("Meegaan requires an earlier Vraag.")
                else:
                    if detail.get("trump") == "Turned-up trump" and st.session_state.turned_card:
                        detail["trump"] = st.session_state.turned_card[0]
                    st.session_state.bids.append({"seat": seat, "action": action, **detail})
                    st.session_state.bid_index += 1
                    if st.session_state.bid_index == 4:
                        askers = [b for b in st.session_state.bids if b["action"] == "Vraag"]
                        joiners = [b for b in st.session_state.bids if b["action"] == "Meegaan"]
                        if askers and not joiners:
                            asker_seat = askers[0]["seat"]
                            st.session_state.join_order = strategy.second_chance_join_order(
                                order, st.session_state.bids)
                            st.session_state.join_index = 0
                            st.session_state.bid_stage = "join"
                            st.session_state.phase = "join_round" if st.session_state.join_order else "ask_alone"
                        else:
                            st.session_state.phase = "resolve"
                    st.rerun()
        st.write("**Bidding log**")
        for b in st.session_state.bids:
            extra = f" (with {pname(b['joins'])})" if "joins" in b else f" ({SUIT_NAMES[b['trump']]})" if "trump" in b else ""
            st.write(f"{pname(b['seat'])}: {b['action']}{extra}")

    # Second chance to join a Vraag. This cycles back to players who passed before
    # the asker, and also lets later passers reconsider after the full initial round.
    if st.session_state.phase == "join_round":
        st.subheader("5. Second chance to go with")
        order = st.session_state.join_order
        idx = st.session_state.join_index
        if idx < len(order):
            seat = order[idx]
            st.info(f"{pname(seat)} may still go with {pname(next(b['seat'] for b in st.session_state.bids if b['action'] == 'Vraag'))}.")
            with st.expander("Monte Carlo join decision", expanded=False):
                advice_context = (st.session_state.game_no, "join", idx, tuple((b.get("seat"), b.get("action")) for b in st.session_state.bids))
                if st.button("Analyse Pass vs Meegaan (up to 30s)", key=f"join_advice_{st.session_state.game_no}_{idx}"):
                    try:
                        with st.spinner("Sampling deals and evaluating both auction branches..."):
                            st.session_state.join_advice = strategy.auction_tree_advice(
                                st.session_state.your_hand, dealer=st.session_state.dealer,
                                turned_card=st.session_state.turned_card, bids=st.session_state.bids,
                                phase="join_round", bid_order=st.session_state.bid_order,
                                time_budget=30.0)
                        st.session_state.join_advice_context = advice_context
                    except Exception as exc:
                        st.error(f"Could not analyse join decision: {exc}")
                advice = (st.session_state.get("join_advice", [])
                          if st.session_state.get("join_advice_context") == advice_context else [])
                for item in advice:
                    st.write(f"**{item['action']}** — expected score for you {item['expected_score']:+.2f}; positive-score frequency {item['success_probability']:.0%}; {item['samples']} deals ({item['elapsed_seconds']:.1f}s).")
            choice = st.radio("Decision", ["Pass", "Meegaan"], horizontal=True, key=f"second_chance_{st.session_state.game_no}_{idx}")
            if st.button(f"Record {pname(seat)}'s decision", type="primary"):
                if choice == "Meegaan":
                    asker = next(b["seat"] for b in st.session_state.bids if b["action"] == "Vraag")
                    st.session_state.bids.append({"seat": seat, "action": "Meegaan", "joins": asker, "second_chance": True})
                    st.session_state.phase = "resolve"
                else:
                    st.session_state.join_index += 1
                    if st.session_state.join_index >= len(order):
                        st.session_state.phase = "ask_alone"
                st.rerun()
        st.write("**Initial bidding:**")
        for b in st.session_state.bids:
            st.write(f"{pname(b['seat'])}: {b['action']}")

    if st.session_state.phase == "ask_alone":
        asker = next(b["seat"] for b in st.session_state.bids if b["action"] == "Vraag")
        st.subheader("5. Vraag alone")
        st.info(f"Nobody joined {pname(asker)}. They can now play Vraag alone.")
        if st.button(f"Confirm {pname(asker)} plays Vraag alone", type="primary"):
            st.session_state.phase = "resolve"
            st.rerun()

    # Resolve contract
    if st.session_state.phase == "resolve":
        bids = st.session_state.bids
        candidates = [b for b in bids if b["action"] != "Pass"]
        if st.session_state.contract in ("Troel", "Troela"):
            candidates = [b for b in candidates if PRIORITY.get(b["action"], 0) > PRIORITY[st.session_state.contract]]
        special_candidates = [b for b in candidates if b["action"] not in ("Vraag", "Meegaan")]
        if st.session_state.contract in ("Troel", "Troela") and not special_candidates:
            st.session_state.declarer = st.session_state.troel_leader
            st.session_state.partner = st.session_state.troel_partner
            st.session_state.opening_leader = st.session_state.troel_partner
        elif not special_candidates:
            askers = [b for b in bids if b["action"] == "Vraag"]
            joiners = [b for b in bids if b["action"] == "Meegaan"]
            if not askers:
                st.warning("Everyone passed. Redeal with the same dealer.")
                if st.button("Redeal (same dealer)", type="primary"):
                    start_new_deal(rotate=False)
                    st.rerun()
            else:
                asker = askers[0]
                matching_joiner = next((b for b in joiners if b.get("joins") == asker["seat"]), None)
                st.session_state.declarer = asker["seat"]
                if matching_joiner:
                    st.session_state.partner = matching_joiner["seat"]
                    st.session_state.contract = "Vraag + meegaan"
                    st.session_state.target = 8
                else:
                    st.session_state.partner = None
                    st.session_state.contract = "Vraag alleen"
                    st.session_state.target = 5
                st.session_state.opening_leader = next_seat(st.session_state.dealer)
        else:
            winner = max(special_candidates, key=lambda b: (PRIORITY.get(b["action"], 0), -bids.index(b)))
            action = winner["action"]
            st.session_state.declarer = winner["seat"]
            st.session_state.partner = None
            st.session_state.contract = action
            if action.startswith("Abondance"):
                announced_target = int(action.split()[-1])
                selected_trump = winner.get("trump", st.session_state.trump)
                if selected_trump == "Turned-up trump":
                    selected_trump = st.session_state.turned_card[0]
                if announced_target == 13:
                    st.session_state.target = 13
                    if st.session_state.turned_card and selected_trump == st.session_state.turned_card[0]:
                        st.session_state.contract = "Solo slim"
                        st.session_state.opening_leader = next_seat(st.session_state.dealer)
                    else:
                        st.session_state.contract = "Solo"
                        st.session_state.opening_leader = winner["seat"]
                else:
                    st.session_state.target = announced_target
                    st.session_state.trump = selected_trump
                    st.session_state.opening_leader = winner["seat"]
            elif action == "Solo":
                st.session_state.target = 13
                st.session_state.trump = winner.get("trump", st.session_state.trump)
                st.session_state.opening_leader = winner["seat"]
            elif action == "Solo slim":
                st.session_state.target = 13
                st.session_state.opening_leader = next_seat(st.session_state.dealer)
            elif action in ("Miserie", "Miserie op tafel", "Piccolo"):
                st.session_state.trump = None
                st.session_state.opening_leader = next_seat(st.session_state.dealer)
        if st.session_state.declarer is not None:
            st.session_state.lead = st.session_state.opening_leader
            st.session_state.phase = "play"
            st.rerun()

    # Play phase
    if st.session_state.phase == "play":
        contract = st.session_state.contract
        st.subheader("6. Play")
        st.write(f"**Contract:** {contract} · **Declarer:** {pname(st.session_state.declarer)}")
        if st.session_state.partner is not None:
            st.write(f"**Partner:** {pname(st.session_state.partner)}")
        if contract in ("Troel", "Troela") and st.session_state.trump is None:
            st.info("For Troel/Troela, the partner's forced opening card determines trump. Record that card first.")
        if st.session_state.trump:
            st.write(f"**Trump:** {SUIT_NAMES[st.session_state.trump]}")
        if st.session_state.opening_leader is None:
            st.session_state.opening_leader = next_seat(st.session_state.dealer)
            st.session_state.lead = st.session_state.opening_leader
        expected = next_seat(st.session_state.trick[-1][0]) if st.session_state.trick else st.session_state.lead
        c1, c2, c3 = st.columns(3)
        c1.metric("Next to play", pname(expected))
        c2.metric("Completed tricks", sum(st.session_state.tricks_won))
        c3.metric("Cards entered", len(st.session_state.played))
        if st.session_state.tricks_won:
            st.write("**Tricks won:** " + " · ".join(f"{players[i]}: {n}" for i, n in enumerate(st.session_state.tricks_won)))
        remaining = [c for c in st.session_state.your_hand if c not in st.session_state.played]
        if expected == 0 and remaining:
            st.write("**Your remaining cards:** " + " ".join(card_name(c) for c in remaining))
            # Start a short analysis automatically as soon as it becomes your turn.
            # A position fingerprint prevents Streamlit reruns from restarting it.
            position_key = repr((tuple(sorted(remaining)), tuple(st.session_state.played_records),
                tuple(st.session_state.trick), tuple(st.session_state.tricks_won),
                tuple((p, tuple(sorted(v))) for p, v in sorted(st.session_state.voids.items())),
                st.session_state.lead, st.session_state.trump, st.session_state.contract,
                st.session_state.declarer, st.session_state.partner))
            if st.session_state.get("recommendation_position_key") != position_key:
                try:
                    with st.spinner("Analysing your legal moves against sampled deals…"):
                        st.session_state.recommendations = strategy.recommend(remaining, st.session_state.played,
                            st.session_state.played_records, st.session_state.trick,
                            st.session_state.tricks_won, 0, st.session_state.lead,
                            st.session_state.trump, st.session_state.voids,
                            contract=contract, target=int(st.session_state.target),
                            declarer=int(st.session_state.declarer), partner=st.session_state.partner,
                            samples=180, bids=st.session_state.bids, time_budget_seconds=9.0,
                            dealer=st.session_state.dealer, turned_card=st.session_state.turned_card)
                    st.session_state.recommendation_position_key = position_key
                except Exception as exc:
                    st.warning(f"Automatic analysis could not complete: {exc}")
        with st.form("play_card_form", clear_on_submit=True):
            raw = st.text_input(f"Card played by {pname(expected)}", placeholder="H9", max_chars=3)
            submitted = st.form_submit_button("Record card")
        if submitted:
            try:
                cards = parse_cards(raw)
                if len(cards) != 1:
                    raise ValueError("Enter exactly one card.")
                card = cards[0]
                if card in st.session_state.played:
                    raise ValueError("That card has already been played.")
                if expected == 0 and card not in remaining:
                    raise ValueError("That card is not in your remaining hand.")
                if st.session_state.trick:
                    led = st.session_state.trick[0][1][0]
                    if expected == 0 and card[0] != led and any(c[0] == led for c in remaining):
                        raise ValueError(f"You must follow suit ({SUIT_NAMES[led]}).")
                    if card[0] == led and led in st.session_state.voids[expected]:
                        st.session_state.irregularities.append(
                            f"{pname(expected)} previously failed to follow {SUIT_NAMES[led]} but has now played {card_name(card)}. Possible revoke or card-entry error."
                        )
                    if card[0] != led:
                        st.session_state.voids[expected].add(led)
                # Troel/Troela forced opening card determines trump.
                if not st.session_state.played and contract in ("Troel", "Troela"):
                    if expected != st.session_state.troel_partner:
                        st.warning("The Troel/Troela partner is expected to lead the first card.")
                    st.session_state.forced_card = card
                    st.session_state.trump = card[0]
                if expected == 0 and st.session_state.get("recommendations"):
                    st.session_state.decision_log.append({
                        "trick_number": sum(st.session_state.tricks_won) + 1,
                        "hand": list(remaining), "trick": list(st.session_state.trick),
                        "chosen_card": card, "recommendations": list(st.session_state.recommendations),
                    })
                    st.session_state.recommendations = []
                st.session_state.played.append(card)
                st.session_state.played_records.append((expected, card))
                st.session_state.trick.append((expected, card))
                if len(st.session_state.trick) == 4:
                    trump = st.session_state.trump
                    wi = winner_index(st.session_state.trick, trump)
                    winner = st.session_state.trick[wi][0]
                    st.session_state.tricks_won[winner] += 1
                    st.session_state.last_trick = list(st.session_state.trick)
                    st.session_state.last_winner = winner
                    st.session_state.trick = []
                    st.session_state.lead = winner
                    if sum(st.session_state.tricks_won) == 13:
                        st.session_state.phase = "score"
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        if st.session_state.trick:
            st.write("**Current trick:** " + " → ".join(f"{pname(s)}: {card_name(c)}" for s, c in st.session_state.trick))
        if st.session_state.last_trick:
            with st.expander("Last completed trick", expanded=True):
                st.write(" → ".join(f"{pname(s)}: {card_name(c)}" for s, c in st.session_state.last_trick))
                st.write(f"Winner: **{pname(st.session_state.last_winner)}**")
        if st.session_state.irregularities:
            st.warning("Potential irregularities: " + "; ".join(st.session_state.irregularities))
        if expected == 0 and remaining:
            with st.expander("Live strategic recommendation", expanded=True):
                st.caption("Analysis starts automatically when it becomes your turn and runs for up to 9 seconds. Clearly inferior candidates may be pruned conservatively so more time is spent on competitive moves.")
                if st.button("Refresh analysis", key="refresh_live_analysis"):
                    st.session_state.recommendation_position_key = None
                    st.rerun()
                for row in st.session_state.get("recommendations", []):
                    pruned_note = " · pruned after confidence-bound separation" if row.get("pruned_early") else ""
                    st.write(f"**{card_name(row['card'])}** — expected utility {row['expected_value']:+.2f} points per opponent; contract success probability {row['success_probability']:.0%}; {row.get('evaluated_samples', row['samples'])} deals{pruned_note}")

    # Automatic scoring and next game
    if st.session_state.phase == "score":
        st.subheader("7. Automatic game scoring")
        tricks = list(st.session_state.tricks_won)
        contract = st.session_state.contract
        declarer = st.session_state.declarer
        partner = st.session_state.partner
        result = strategy.score_game(
            contract, st.session_state.target, tricks, declarer, partner)
        st.write("Tricks: " + " · ".join(f"{players[i]}: {tricks[i]}" for i in range(4)))
        st.write(f"**Contract:** {contract} · **Declaring side:** " +
                 (f"{pname(declarer)} + {pname(partner)}" if partner is not None else pname(declarer)))
        st.metric("Contract settlement per opponent", f"{result['utility_per_opponent']:+d}")
        st.caption(
            f"The declaring side took {result['side_tricks']} tricks "
            f"(declarer personally took {result['declarer_tricks']}). "
            "Points are calculated from the recorded contract and final trick totals; "
            "no manual score entry is needed."
        )
        score_rows = [
            {"Player": players[i], "Tricks": tricks[i], "Points this game": f"{result['score_changes'][i]:+d}",
             "New total": f"{st.session_state.scores[i] + result['score_changes'][i]:+d}"}
            for i in range(4)
        ]
        st.table(score_rows)
        if st.button("Apply calculated score and start next game", type="primary"):
            record = {
                "game_no": st.session_state.game_no,
                "players": list(players), "dealer": st.session_state.dealer,
                "hand": list(st.session_state.your_hand), "bids": list(st.session_state.bids),
                "contract": contract, "declarer": declarer, "partner": partner,
                "trump": st.session_state.trump, "target": st.session_state.target,
                "opening_leader": st.session_state.opening_leader,
                "played_records": list(st.session_state.played_records),
                "tricks_won": tricks, "decision_log": list(st.session_state.decision_log),
                "bid_advice": list(st.session_state.get("bid_advice", [])),
                "utility_per_opponent": result["utility_per_opponent"],
                "score_changes": list(result["score_changes"]),
                "scoring_version": 1,
            }
            st.session_state.game_history.append(record)
            save_game_history(st.session_state.game_history)
            st.session_state.scores = strategy.cumulative_scores(st.session_state.game_history)
            start_new_deal(rotate=True)
            st.rerun()

    # General rules / priority reference
    with st.expander("Contract priority reference (Wikipedia-based)"):
        st.write("Lower to higher: Vraag/Alleen → Piccolo → Abondance 9 → Abondance 10 → Miserie → Abondance 11 → Abondance 12 → Troel/Troela → Miserie op tafel → Solo → Solo slim.")
        st.caption("This is an implementation ordering derived from the Wikipedia article's contract/scoring presentation, not a universal Wiezen ranking. Wikipedia explicitly notes that family rules vary. The winning contract can be overridden in a later version if your table uses a different local order.")


    with st.expander("How to interpret the strategy numbers"):
        st.markdown("""
        - **Expected utility** is the average contract-value score across sampled hidden deals, expressed in points per opponent for the current contract. It is not a probability and not your total leaderboard change.
        - **Success probability** is the weighted share of sampled deals in which the declaring side fulfils the contract (positive utility). It is not the chance of winning this particular trick.
        - **Effective samples** adjusts for unequal weights from bidding-based hand inference. It can be lower than the raw simulation count.
        - The best card maximises expected utility, so a lower immediate trick chance can be correct if it improves the final hand result.
        """)


with log_tab:
    st.subheader("Game log and post-game explanations")
    history = st.session_state.get("game_history", [])
    if not history:
        st.info("Completed games will appear here after you apply their score. Recommendations are logged when you analyse a position and then enter your chosen card.")
    for game in reversed(history):
        title = f"Game {game['game_no']} · {game['contract']} · {game['players'][game['declarer']]}"
        with st.expander(title):
            st.write(f"Dealer: **{game['players'][game['dealer']]}** · Trump: **{SUIT_NAMES.get(game['trump'], 'No trump')}**")
            st.write("Bidding: " + " → ".join(f"{game['players'][b['seat']]}: {b['action']}" for b in game['bids']))
            if game.get("bid_advice"):
                st.write("**What the bidding analysis estimated:**")
                for item in game["bid_advice"][:5]:
                    st.write(f"{item['contract']}: {item['expected_value']:+.2f} expected points per opponent, {item['success_probability']:.0%} success, {item['expected_tricks']:.1f} expected tricks.")
            st.write("Tricks: " + " · ".join(f"{game['players'][i]}: {n}" for i, n in enumerate(game['tricks_won'])))
            game_changes = game.get("score_changes") or strategy.cumulative_scores([game])
            st.write("**Points:** " + " · ".join(
                f"{game['players'][i]} {game_changes[i]:+d}" for i in range(4)))
            st.write("Played cards: " + " → ".join(f"{game['players'][s]} {card_name(c)}" for s, c in game['played_records']))
            if not game['decision_log']:
                st.caption("No live recommendations were recorded. You can still reconstruct and analyse every move from the complete play record below.")
            for d_idx, decision in enumerate(game['decision_log'], 1):
                ranked = sorted(decision['recommendations'], key=lambda x: x['expected_value'], reverse=True)
                chosen = next((r for r in ranked if r['card'] == decision['chosen_card']), None)
                best = ranked[0] if ranked else None
                st.markdown(f"**Your decision {d_idx} (trick {decision['trick_number']}): played {card_name(decision['chosen_card'])}.**")
                if chosen and best:
                    gap = best['expected_value'] - chosen['expected_value']
                    if chosen['card'] == best['card']:
                        st.write(f"This matched the top recommendation. Estimated utility: {chosen['expected_value']:+.2f} points per opponent; contract success probability: {chosen['success_probability']:.0%}.")
                    else:
                        st.write(f"The model ranked {card_name(best['card'])} first ({best['expected_value']:+.2f}) versus {card_name(chosen['card'])} ({chosen['expected_value']:+.2f}), a predicted difference of {gap:.2f} points per opponent.")
                    st.caption("This is a retrospective explanation of the model's estimates at the time, not proof that the selected card was objectively wrong. The estimates depend on sampled hidden hands and heuristic simulated opponents.")
                st.write("Top alternatives: " + ", ".join(f"{card_name(r['card'])} ({r['expected_value']:+.2f}, {r['success_probability']:.0%})" for r in ranked[:4]))
            st.divider()
            if st.button("Run post-game analysis of every move", key=f"posthoc_{game['game_no']}"):
                with st.spinner("Reconstructing each decision and comparing legal alternatives…"):
                    try:
                        analysis = strategy.analyse_recorded_game(game, time_budget_per_move=0.65, seed=20261226 + int(game['game_no']))
                        game['posthoc_analysis'] = analysis
                        # Persist analysis back into the corresponding history entry.
                        for hist_game in st.session_state.game_history:
                            if hist_game.get("game_no") == game.get("game_no") and hist_game.get("players") == game.get("players"):
                                hist_game['posthoc_analysis'] = analysis
                                break
                        save_game_history(st.session_state.game_history)
                        st.success(f"Analysed {len(analysis)} decisions. Results saved to the game log.")
                    except Exception as exc:
                        st.error(f"Post-game analysis failed: {exc}")
            posthoc = game.get("posthoc_analysis", [])
            if posthoc:
                st.markdown("**Post-game move review**")
                st.caption("Each move is re-evaluated using only the cards and void information that were available at that moment. The complete played hand is used to reconstruct the timeline, not to reveal opponents' hidden cards to the simulation.")
                for d_idx, decision in enumerate(posthoc, 1):
                    ranked = sorted(decision.get("recommendations", []), key=lambda x: x["expected_value"], reverse=True)
                    best = ranked[0] if ranked else None
                    chosen = next((r for r in ranked if r["card"] == decision["chosen_card"]), None)
                    st.write(f"**Trick {decision['trick_number']} — you played {card_name(decision['chosen_card'])}.**")
                    if best and chosen:
                        gap = best["expected_value"] - chosen["expected_value"]
                        if best["card"] == chosen["card"]:
                            st.write(f"Model agrees: {card_name(best['card'])} was its top choice ({best['expected_value']:+.2f} utility, {best['success_probability']:.0%} contract success).")
                        else:
                            st.write(f"Model preferred {card_name(best['card'])} ({best['expected_value']:+.2f}) over {card_name(chosen['card'])} ({chosen['expected_value']:+.2f}); estimated gap {gap:.2f} points per opponent.")
                        st.caption("Alternatives: " + ", ".join(f"{card_name(r['card'])} {r['expected_value']:+.2f} / {r['success_probability']:.0%}" for r in ranked[:5]))
                        hindsight = decision.get("hindsight_ranking", [])
                        if hindsight:
                            hb = hindsight[0]
                            hc = next((r for r in hindsight if r["card"] == decision["chosen_card"]), None)
                            if hc:
                                st.caption(f"Hindsight diagnostic using the revealed deal: best simulated card {card_name(hb['card'])} ({hb['utility']:+.0f}); your card {card_name(hc['card'])} ({hc['utility']:+.0f}). This is not information you had during play, and opponent choices are still heuristic.")
                    else:
                        st.caption("Insufficient consistent information to score this decision.")


