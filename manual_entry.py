"""Visual manual entry and the matching typed card codes."""

import re

import streamlit as st

import card_codec as codec
import rules
import strategy
from table_ui import table_component

entry = table_component("wiezen_entry", "entry", "entry")


def parse_cards(raw):
    raw = raw.upper().replace(",", " ").replace(";", " ")
    toks = re.findall(r"[HCDS](?:10|[2-9JQKA])", raw)
    residue = re.sub(r"[HCDS](?:10|[2-9JQKA])", "", raw)
    if residue.strip():
        raise ValueError(f"Unrecognised card notation: {residue.strip()}")
    try:
        codec.mask(toks)
    except ValueError:
        raise ValueError("Duplicate card in entry") from None
    return toks


def _draft(key):
    try:
        return parse_cards(st.session_state.get(key, ""))
    except ValueError:
        return []  # Leave incomplete typed input alone until the next edit.


def edit_setup(phase):
    """Keep the original selections, but revalidate declarations before bidding."""
    state = st.session_state
    if state.bids or state.phase not in ("trump", "troel", "auction"):
        return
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
    hands = [codec.mask(state.open_hands.get(p, ())) for p in range(4)]
    hands[0] |= codec.mask(state.your_hand)
    if state.turned_card:
        owners = (
            rules.exchange_owners(state.dealer, state.exchange)
            if state.exchange
            else {state.turned_card: state.dealer}
        )
        for card, seat in [*owners.items(), *state.refused]:
            hands[seat] |= codec.bit(card)
    played = codec.mask(state.played)
    return [codec.labels(hand & ~played) for hand in hands]


def choices(state, seat, other, refuse, selected):
    """Filter the deck with the same ownership checks used at submission."""
    for card in strategy.DECK:
        try:
            if state.phase == "trump":
                rules.validate_turned(state.your_hand, state.dealer, card)
            elif state.phase == "exchange":
                if refuse:
                    rules.validate_refusal(
                        state.your_hand,
                        state.dealer,
                        state.turned_card,
                        card,
                        seat,
                        state.miserie_players,
                        state.refused,
                    )
                else:
                    rules.validate_exchange(
                        state.your_hand,
                        state.dealer,
                        state.turned_card,
                        (state.turned_card, card, seat),
                        state.refused,
                    )
            elif state.phase == "expose":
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
    limit = 13 if state.phase in ("hand", "expose") else 1
    deal, phase = state.manual_key, state.phase
    token = f"{deal}-{state.play_revision}-{phase}-{seat}-{len(state.refused)}"
    other = {p: _draft(f"expose_{p}") for p in seats if p != seat}
    known = known_hands(state)
    for p, cards in other.items():
        known[p] = cards
    selected = _draft(field)
    locked = (
        state.turned_card if state.phase == "expose" and seat == state.dealer else None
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
            chosen = codec.mask(cards)
        except ValueError:
            return
        state.entry_revision = revision
        if phase == "expose":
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
        elif chosen & ~codec.mask(available):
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
