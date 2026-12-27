import re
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
    game_no = st.session_state.game_no + (1 if rotate else 0)
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    init_state()
    st.session_state.players = players
    st.session_state.players_configured = True
    st.session_state.dealer = dealer
    st.session_state.scores = scores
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
players = st.session_state.players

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
    st.stop()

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
    st.stop()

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
                    st.stop()
                if declaration == "Troela (4 aces)" and ace_count != 4:
                    st.error("Your hand does not contain all four aces.")
                    st.stop()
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
    st.stop()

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
    st.stop()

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
    st.stop()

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
                st.session_state.bids.append({"seat": seat, "action": action, **detail})
                st.session_state.bid_index += 1
                if st.session_state.bid_index == 4:
                    st.session_state.phase = "resolve"
                st.rerun()
    st.write("**Bidding log**")
    for b in st.session_state.bids:
        extra = f" (with {pname(b['joins'])})" if "joins" in b else f" ({SUIT_NAMES[b['trump']]})" if "trump" in b else ""
        st.write(f"{pname(b['seat'])}: {b['action']}{extra}")
    st.stop()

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
            st.stop()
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
    if expected == 0:
        st.write("**Your remaining cards:** " + " ".join(card_name(c) for c in remaining))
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
        with st.expander("Strategic recommendation"):
            st.caption("Analysis runs for up to 9 seconds. It uses bidding as soft evidence (roughly 5+ tricks to ask, 3+ to join), and all four simulated players use the same tactical, information-limited rollout policy. This is a strong heuristic baseline, not a solved optimal player.")
            if st.button("Analyse legal cards"):
                try:
                    ranked = strategy.recommend(remaining, st.session_state.played,
                        st.session_state.played_records, st.session_state.trick,
                        st.session_state.tricks_won, 0, st.session_state.lead,
                        st.session_state.trump, st.session_state.voids,
                        contract=contract, target=int(st.session_state.target),
                        declarer=int(st.session_state.declarer), partner=st.session_state.partner,
                        samples=180, bids=st.session_state.bids, time_budget_seconds=9.0)
                    st.session_state.recommendations = ranked
                except Exception as exc:
                    st.error(f"Could not analyse this position: {exc}")
            for row in st.session_state.get("recommendations", []):
                st.write(f"**{card_name(row['card'])}** — expected utility {row['expected_value']:.2f}; success probability {row['success_probability']:.0%}; effective samples {row.get('effective_samples', row['samples'])}; simulations {row['samples']} in {row.get('elapsed_seconds', 0):.1f}s")

# Scoring and next game
if st.session_state.phase == "score":
    st.subheader("7. Score this game")
    tricks = st.session_state.tricks_won
    contract = st.session_state.contract
    declarer = st.session_state.declarer
    partner = st.session_state.partner
    st.write("Tricks: " + " · ".join(f"{players[i]}: {tricks[i]}" for i in range(4)))
    st.info("Confirm the contract result and enter the signed point change per opponent. This keeps your family's scoring convention explicit rather than guessing where variants differ.")
    delta = st.number_input("Points per opponent (positive = declaring side wins)", value=0, step=1)
    if st.button("Apply score and start next game", type="primary"):
        if partner is not None:
            winners = {declarer, partner}
            losers = set(range(4)) - winners
            for p in winners:
                st.session_state.scores[p] += delta * 2
            for p in losers:
                st.session_state.scores[p] -= delta * 2
        else:
            st.session_state.scores[declarer] += delta * 3
            for p in range(4):
                if p != declarer:
                    st.session_state.scores[p] -= delta
        start_new_deal(rotate=True)
        st.rerun()

# General rules / priority reference
with st.expander("Contract priority reference (Wikipedia-based)"):
    st.write("Lower to higher: Vraag/Alleen → Piccolo → Abondance 9 → Abondance 10 → Miserie → Abondance 11 → Abondance 12 → Troel/Troela → Miserie op tafel → Solo → Solo slim.")
    st.caption("This is an implementation ordering derived from the Wikipedia article's contract/scoring presentation, not a universal Wiezen ranking. Wikipedia explicitly notes that family rules vary. The winning contract can be overridden in a later version if your table uses a different local order.")
