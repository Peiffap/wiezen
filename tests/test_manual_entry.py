"""Public card availability and ownership in Assist."""

from types import SimpleNamespace

import manual_entry
import rules


def table(phase, **options):
    defaults = dict(
        phase=phase,
        your_hand=list(rules.HEARTS),
        dealer=0,
        turned_card="H2",
        exchange=None,
        refused=[],
        played=[],
        open_hands={},
        declaration=None,
        miserie_players=[0, 1],
    )
    return SimpleNamespace(**(defaults | options))


def test_turns_and_requests_use_dealer_and_previous_refusals():
    state = table("trump")
    assert set(manual_entry.choices(state, 0, {}, False, [])) == set(rules.HEARTS)
    state.dealer = 1
    assert set(manual_entry.choices(state, 1, {}, False, [])) == rules.DECK - set(
        rules.HEARTS
    )
    state = table("exchange", refused=[("C2", 1)])
    for refuse in (False, True):
        assert set(manual_entry.choices(state, 1, {}, refuse, [])) == rules.DECK - set(
            rules.HEARTS
        ) - {"C2"}
    state.exchange = ("H2", "C3", 1)
    state.your_hand = list(set(rules.HEARTS) - {"H2"} | {"C3"})
    hands = manual_entry.known_hands(state)
    assert "C3" in hands[0] and set(hands[1]) == {"H2", "C2"}
    state.played = ["C2", "C3"]
    hands = manual_entry.known_hands(state)
    assert "C3" not in hands[0] and hands[1] == ["H2"]


def test_partial_open_picker_excludes_assigned_and_impossible_cards():
    clubs = ["C" + r for r in rules.RANKS]
    state = table("expose", dealer=3, turned_card="S2")
    choices = set(manual_entry.choices(state, 2, {1: clubs}, False, ["D2"]))
    assert choices == rules.DECK - set(rules.HEARTS) - set(clubs) - {"S2"}
    # A third ace is incompatible with four denials of Troel.
    choices = set(manual_entry.choices(state, 2, {}, False, ["DA", "CA"]))
    assert "SA" not in choices
    state.open_hands = {1: clubs}
    state.played = ["C4", "S2"]
    hands = manual_entry.known_hands(state)
    assert set(hands[1]) == set(clubs) - {"C4"} and not hands[3]
