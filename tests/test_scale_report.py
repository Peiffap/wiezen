from math import log

import pytest

from experiments.mechanism.scale_report import score, stream, summarize, table


def view(hand, action):
    row = dict(
        cluster=hand,
        prefix=[53],
        legal=[54, 52, 55],
        turn=1,
        choice=action,
        visits=8,
        actor_repeats=[dict(choice=x, visits=10) for x in (52, 54, 55)],
    )
    for arm, p in (("two", 0.4), ("one", 0.6)):
        row[arm] = [
            dict(
                p=p,
                visits=5,
                menu={54: (margin, p), 52: (0.0, 0.3), 55: (-1.0, 0.7 - p)},
            )
            for margin in (-1.0, 0.0, 1.0)
        ]
    return row


def test_full_menu_loss_distinguishes_nonjoins():
    menu = {54: 0.3, 52: 0.5, 55: 0.2}
    one, other = (score(menu, [a]) for a in (52, 55))
    assert one["brier"] == other["brier"] == 0.09
    assert one["binary"] == other["binary"] == -log(0.7)
    assert one["full"] == -log(0.5) and other["full"] == -log(0.2)
    result = score(menu, [52, 54, 55])
    assert result["full"] == pytest.approx(-(log(0.5) + log(0.3) + log(0.2)) / 3)
    assert result["brier"] == pytest.approx((0.09 + 0.49 + 0.09) / 3)


def test_ties_and_mistaken_favorites_are_retained():
    c = view(1, 52)
    actual = [stream(c, k, [52]) for k in range(3)]
    assert [r["group"] for r in actual] == ["below", "tied", "above"]
    assert all(r["one"]["brier"] > r["two"]["brier"] for r in actual)


def test_clustered_pairing_and_support():
    games = [dict(actions=[53], retained=True, end="Play", visits=100, exchanges=0)] * 2
    cs = [view(1, 52), view(1, 55), view(2, 54)]
    cs[1].update(turn=2, prefix=[53, 52])
    out = summarize(games, cs)
    assert out["original"]["rate"]["mean"] == 0.5
    assert out["original"]["rank"]["pairs"] == 1
    assert out["original"]["single"]["brier"]["delta"]["mean"] == pytest.approx(0)
    assert out["repeats"]["positives"] == 3
    assert out["repeats"]["rate"]["mean"] == pytest.approx(1 / 3)
    assert out["total"] == 200 + 3 * (8 + 3 * 10 + 6 * 5)
    assert "tied | 3 | 3 | 2" in "\n".join(table(out))
    assert "No eligible" in "\n".join(table(summarize(games, [])))
