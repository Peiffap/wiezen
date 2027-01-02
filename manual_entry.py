"""Visual manual entry and the matching typed card codes."""

from copy import deepcopy

import streamlit as st

import live_advice
import rules
import strategy
from table_ui import table_component

HAND_PHASES = ("expose", "redeal_hands")

entry = table_component("wiezen_entry", "entry", "entry")


def parse_cards(raw):
    return strategy.require_native().cards.parse_entry(raw)


def _draft(key):
    try:
        return parse_cards(st.session_state.get(key, ""))
    except ValueError:
        return []  # Leave incomplete typed input alone until the next edit.


# Only reversible deal inputs and their derived facts. Never snapshot workers,
# browser tokens, persisted standings, or the hidden bot table. Card moves
# use native replay until they reach this boundary.
_FIELDS = """
phase dealer your_hand bid_order turned_card declarations base_contract
troel_leader troel_partner bids auction_log confirmed_alone resolved
declarer miserie_players partner contract target opening_trump opening_leader
declaration payout_fixed lead play_actor trump open_hands refused exchange
pre_exchange_hand dealer_withdrew redo_cards redo_advice previous_turned
""".split()


def _snapshot(state):
    return deepcopy({k: state[k] for k in _FIELDS if k in state})


def remember(label):
    state = st.session_state
    state.past_steps.append((label, _snapshot(state)))
    state.future_steps.clear()


def _restore(back, deal, revision):
    state = st.session_state
    if (state.manual_key, state.play_revision) != (deal, revision) or state.played:
        return
    src, dst = state.past_steps, state.future_steps
    if not back:
        src, dst = dst, src
    if not src:
        return
    label, values = src.pop()
    dst.append((label, _snapshot(state)))
    live_advice.discard(state)
    for k in _FIELDS:
        if k not in values:
            state.pop(k, None)
    if values["phase"] == "hand":
        state.draft_hand = " ".join(state.your_hand)
        state.draft_dealer = values["dealer"]
    elif values["phase"] == "trump":
        state.draft_turned = state.turned_card or ""
    state.update(values)
    state.play_revision += 1


def step_button(column, back):
    state = st.session_state
    steps = state.past_steps if back else state.future_steps
    if steps:
        verb = "Undo" if back else "Redo"
        column.button(
            f"{verb} · {steps[-1][0]}",
            key=f"{verb.lower()}_step",
            shortcut="ArrowLeft" if back else "ArrowRight",
            on_click=_restore,
            args=(back, state.manual_key, state.play_revision),
        )


def edit_setup(phase):
    """Keep the original selections, but revalidate declarations before bidding."""
    state = st.session_state
    if state.bids or state.phase not in ("trump", "troel", "auction"):
        return
    remember("Edit hand" if phase == "hand" else "Edit turned card")
    if phase == "hand":
        state.draft_hand = " ".join(state.your_hand)
        state.draft_dealer = state.dealer
        state.previous_turned = state.turned_card or state.get("draft_turned")
    else:
        state.draft_turned = state.turned_card
    state.update(
        phase=phase,
        turned_card=None,
        declarations={},
        base_contract=None,
        troel_leader=None,
    )
    state.play_revision += 1


def known_hands(state):
    """Only explicit ownership and unplayed cards, including swaps and refusals."""
    codec = strategy.require_native().cards
    hands = [
        codec.mask(state.your_hand),
        *(codec.mask(state.open_hands.get(p, ())) for p in (1, 2, 3)),
    ]
    owners = (
        rules.exchange_owners(state.dealer, state.exchange)
        if state.exchange
        else (
            {state.turned_card: state.dealer} if state.turned_card is not None else {}
        )
    )
    facts = [(p, c) for c, p in [*owners.items(), *state.refused]]
    return codec.known(hands, codec.records(facts), codec.mask(state.played))


def choices(state, seat, other, refuse, selected):
    """Filter the deck with the same ownership checks used at submission."""
    if state.phase == "trump":
        core = strategy.require_native()
        yield from core.cards.labels(
            core.turned_cards(core.cards.mask(state.your_hand), state.dealer)
        )
        return
    if state.phase == "exchange":
        yield from rules.request_cards(
            state.your_hand,
            state.dealer,
            state.turned_card,
            seat,
            state.refused,
            state.miserie_players if refuse else None,
        )
        return
    for card in strategy.DECK:
        try:
            if state.phase in HAND_PHASES:
                rules.validate_open_hands(
                    state.your_hand,
                    state.dealer,
                    state.turned_card,
                    {
                        **other,
                        seat: selected if card in selected else [*selected, card],
                    },
                    state.declaration,
                    partial=True,
                )
        except ValueError:
            continue
        yield card


def picker(field, seat, title, *, seats=(), refuse=False):
    state = st.session_state
    limit = 13 if state.phase in ("hand", *HAND_PHASES) else 1
    deal, phase = state.manual_key, state.phase
    token = f"{deal}-{state.play_revision}-{phase}-{seat}-{len(state.refused)}"
    other = {p: _draft(f"expose_{p}") for p in seats if p != seat}
    known = known_hands(state)
    for p, cards in other.items():
        known[p] = cards
    selected = _draft(field)
    locked = (
        state.turned_card
        if state.phase in HAND_PHASES and seat == state.dealer
        else None
    )

    if locked and locked not in selected:
        selected.append(locked)
    available = list(choices(state, seat, other, refuse, selected))

    def edit():
        change = state.entry_board["edit"]
        if (
            (state.manual_key, state.phase) != (deal, phase)
            or not change
            or change.get("token") != token
        ):
            return
        cards = change.get("cards")
        revision = change.get("revision")
        if (
            type(revision) is not int
            or revision <= state.entry_revision
            or not isinstance(cards, list)
            or len(cards) > limit
            or (locked and locked not in cards)
        ):
            return
        try:
            chosen = rules.codec.mask(cards)
        except (ValueError, TypeError):
            return
        state.entry_revision = revision
        if phase in HAND_PHASES:
            # Validate the full new selection, including clicks batched in the browser.
            try:
                rules.validate_open_hands(
                    state.your_hand,
                    state.dealer,
                    state.turned_card,
                    {**other, seat: cards},
                    state.declaration,
                    partial=True,
                )
            except ValueError as exc:
                st.warning(str(exc))
                return
        elif not rules.codec.subset(chosen, rules.codec.mask(available)):
            return
        state[field] = " ".join(cards)

    entry(
        key="entry_board",
        on_edit_change=edit,
        data=dict(
            title=title,
            token=token,
            seat=seat,
            names=state.players,
            known=known,
            selected=selected,
            available=available,
            limit=limit,
            locked=locked,
            revision=state.entry_revision,
        ),
    )


def hand_fields(seats, pname):
    state = st.session_state
    exposed = state.phase == "expose"
    title = "Exposed hand" if exposed else "Hand"
    kind = "exposed " if exposed else ""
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
    picker(f"expose_{seat}", seat, f"{title} · {pname(seat)}", seats=seats)
    return {
        seat: st.text_input(
            f"{pname(seat)}'s 13 {kind}cards",
            key=f"expose_{seat}",
            placeholder="H9 HJ HA C2 C10 CQ DK D8 S3 S9 SJ SQ SA",
        )
        for seat in seats
    }


def redeal_hands(entries):
    """Complete a settled deal for the archive only. No new public facts."""
    state = st.session_state
    hands = {
        seat: parse_cards(raw) if raw.strip() else [] for seat, raw in entries.items()
    }
    rules.validate_open_hands(
        state.your_hand,
        state.dealer,
        state.turned_card,
        hands,
        state.declaration,
        partial=True,
    )
    complete = {seat: cards for seat, cards in hands.items() if len(cards) == 13}
    return strategy.review_remaining(
        dict(hand=state.your_hand, played_records=[], open_hands=complete)
    )
