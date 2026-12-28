"""Balanced four-seat duplicate schedules shared by both match drivers."""

import itertools

ORDERS = [(0, *others) for others in itertools.permutations((1, 2, 3))]


def rotations(board):
    """Seats of candidate A, candidate B, reference A and reference B.

    Rotating through a different seat order per board avoids playing an
    identical opposite-seat mask twice on a deterministic deal.
    """
    order = ORDERS[board % len(ORDERS)]
    for i in range(4):
        yield order[i:] + order[:i]
