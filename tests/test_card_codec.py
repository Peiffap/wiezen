"""The table and the native engine share one 52-card index."""

import pytest

import rules
import strategy
from rules import codec


def test_all_card_ids_masks_and_boundary_labels():
    deck = [s + r for s in "HCDS" for r in "2 3 4 5 6 7 8 9 10 J Q K A".split()]
    assert codec.FULL == (1 << 52) - 1
    assert codec.labels(0) == []
    assert codec.ids(deck) == bytes(range(52))
    assert codec.from_ids(list(range(52))) == codec.FULL
    assert codec.labels(codec.mask(deck[::-1])) == strategy.DECK == deck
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
    with pytest.raises(ValueError):
        codec.from_ids([bad])


@pytest.mark.parametrize(
    "bad", [True, False, None, -1, 1 << 52, (1 << 63) | 3, 1.0, "1"]
)
def test_hand_masks_are_exact_unsigned_52_bit_integers(bad):
    with pytest.raises(ValueError):
        codec.labels(bad)


@pytest.mark.parametrize("bad", [True, None, 0, [], "S1", "C11", "H02", "HA ", "4H"])
def test_invalid_labels_are_never_combined(bad):
    with pytest.raises((ValueError, TypeError)):
        codec.mask(["D2", bad])


def test_numeric_extension_rejects_text_and_invalid_inputs():
    core = strategy.require_native()
    assert core.API_VERSION == 16
    with pytest.raises((TypeError, ValueError)):
        core.declaration(["HA"])
    for invalid in [True, False, -1, 1 << 52, 1 << 63]:
        with pytest.raises(ValueError):
            core.declaration(invalid)
    for invalid in [True, False, -1, 52, 256, "H2"]:
        with pytest.raises(ValueError):
            core.trick_winner([(0, invalid)], None)
    with pytest.raises(ValueError, match="duplicate"):
        codec.from_ids([0, 0])
    with pytest.raises(ValueError, match="duplicate"):
        codec.timeline([(0, 0), (1, 0)], {})
    with pytest.raises(ValueError, match="duplicate"):
        codec.timeline([(0, 0)], {1: 1})


def test_reconstruct_hindsight_once_without_putting_it_in_public_turns(
    tmp_path, monkeypatch
):
    from test_auto_review import solo

    import practice_review as review

    path = tmp_path / "test.db"
    review.save(path, "one", review.manual_view(solo()))
    original = strategy.review_positions
    builds = []

    def record(*args):
        builds.append(1)
        return original(*args)

    def inspect(turn):
        fixed = turn.inputs.get("fixed_hands")
        if fixed is not None:
            assert fixed[0] == strategy.codec.mask(turn.inputs["hand"])
            assert len(builds) == 1
        return dict(options=[], actual=1)

    monkeypatch.setattr(strategy, "review_positions", record)
    monkeypatch.setattr(review, "review", inspect)
    review.review_deal(path, "one")
    assert len(builds) == 1
    review.review_deal(path, "one")
    assert len(builds) == 1


@pytest.mark.parametrize("seat", [True, False, -1, 4, 256])
def test_helpers_require_exact_seat_numbers(seat):
    for operation in (
        lambda: codec.position(8191, 0, [], seat),
        lambda: codec.exchange(1, 0, 13, seat, 1),
        lambda: codec.exchange(1, 0, 13, 0, seat),
        lambda: codec.records([(seat, "H2")]),
        lambda: codec.timeline([], {seat: 1}),
        lambda: strategy.require_native().trick_winner([(seat, 0)], None),
    ):
        with pytest.raises(ValueError):
            operation()


def test_unknown_hand_is_never_fabricated_in_read_only_mode(monkeypatch):
    hands = [strategy.DECK[i : i + 13] for i in range(0, 52, 13)]
    record = dict(
        hand=hands[0],
        open_hands={1: hands[1], 2: hands[2]},
        played_records=[(p, hand[0]) for p, hand in enumerate(hands)],
    )
    assert strategy.review_remaining(record)[3] == sorted(hands[3][1:])
    monkeypatch.setattr(strategy, "_rust_core", None)
    assert strategy.review_remaining(record) is None
    record["remaining"] = dict(enumerate(hands))
    assert strategy.review_remaining(record) is record["remaining"]
