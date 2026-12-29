"""Card labels at the table boundary, Rust Card indices and low-52-bit hands."""

SUITS = "HCDS"
RANKS = ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")
LABELS = tuple(s + r for s in SUITS for r in RANKS)
_INDEX = {label: i for i, label in enumerate(LABELS)}
FULL = (1 << len(LABELS)) - 1


def card_id(label):
    try:
        return _INDEX[label]
    except (KeyError, TypeError):
        raise ValueError(f"Invalid card: {label!r}") from None


def label(index):
    if type(index) is not int or not 0 <= index < 52:
        raise ValueError(f"Invalid card ID: {index!r}")
    return LABELS[index]


def bit(card):
    return 1 << card_id(card)


def mask(cards):
    hand = 0
    for card in cards:
        value = bit(card)
        if hand & value:
            raise ValueError("Invalid or duplicate card")
        hand |= value
    return hand


def ids(hand):
    """Iterate in native deck order. Ordered history stays separate."""
    if type(hand) is not int or not 0 <= hand <= FULL:
        raise ValueError("Invalid hand mask")
    while hand:
        value = hand & -hand
        yield value.bit_length() - 1
        hand ^= value


def labels(hand):
    return [LABELS[i] for i in ids(hand)]
