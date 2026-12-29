"""The table and the native engine share one 52-card index."""

import pytest

import card_codec as codec
import rules
import strategy


def test_all_card_ids_masks_and_boundary_labels():
    deck = [s + r for s in "HCDS" for r in "2 3 4 5 6 7 8 9 10 J Q K A".split()]
    assert codec.FULL == (1 << 52) - 1
    assert codec.labels(0) == []
    assert list(codec.ids(codec.FULL)) == list(range(52))
    assert codec.labels(codec.mask(reversed(deck))) == strategy.DECK == deck
    assert set(deck) == rules.DECK
    for i, card in enumerate(deck):
        assert codec.card_id(card) == i
        assert codec.label(i) == card
        assert codec.mask([card]) == 1 << i
        assert codec.labels(1 << i) == [card]
        with pytest.raises(ValueError, match="duplicate"):
            codec.mask([card, card])


@pytest.mark.parametrize("bad", [True, False, None, -1, 52, 256, 1.0, "0", 1 << 64])
def test_bad_ids_are_rejected_before_indexing(bad):
    with pytest.raises(ValueError):
        codec.label(bad)


@pytest.mark.parametrize(
    "bad", [True, False, None, -1, 1 << 52, (1 << 63) | 3, 1.0, "1"]
)
def test_hand_masks_are_exact_unsigned_52_bit_integers(bad):
    with pytest.raises(ValueError):
        codec.labels(bad)


@pytest.mark.parametrize("bad", [True, None, 0, [], "S1", "C11", "H02", "HA ", "4H"])
def test_invalid_labels_are_never_combined(bad):
    with pytest.raises(ValueError):
        codec.mask(["D2", bad])
