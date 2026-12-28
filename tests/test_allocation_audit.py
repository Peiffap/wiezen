import pytest

from experiments.allocation_audit import STREAMS, disagreement, gap, parse, preferences
from experiments.reviewer_depth import DEPTHS, Review, read
from experiments.reviewer_depth import disagreement as compare_reviews


def rows():
    for draws in (32, 16):
        for outer, inner in STREAMS:
            # The wide schedule switches only when deals change. The deep
            # one selects its second bid only on the last repeat.
            switch = outer if draws == 32 else outer * inner
            yield (
                f"allocation bid 0 42 bids_1 5 {outer} {inner} {draws} {52 + switch}"
                f" 900 60 24 {draws} 6.5 7 53 52 0 1 {4 * switch} {-2 * switch}"
            )


def test_disagreement_and_common_review_prices():
    (game,) = parse("\n".join(rows()), counts=(1, 0)).values()
    assert disagreement(game, 32) == (0, 1)
    assert disagreement(game, 16) == (0.5, 0.5)
    assert gap(game, "first") == 1
    assert gap(game, "second") == -0.5
    assert game[16, 0, 0].keep == 0.5
    assert list(preferences(game)) == ["opposite"]
    game[32, 1, 0] = game[32, 1, 0]._replace(second=0)
    assert list(preferences(game)) == ["tie on at least one review"]


def test_reject_incomplete_or_inconsistent_pairs():
    data = list(rows())
    with pytest.raises(ValueError, match="Duplicate"):
        parse("\n".join(data + data), counts=(1, 0))
    with pytest.raises(ValueError, match="Incomplete"):
        parse("\n".join(data[:-1]), counts=(1, 0))
    with pytest.raises(ValueError, match="observation"):
        parse("\n".join(data).replace("bids_1", "bids_2", 1), counts=(1, 0))
    data[-1] = data[-1].replace("4 -2", "7 -2")
    with pytest.raises(ValueError, match="action values"):
        parse("\n".join(data), counts=(1, 0))


def test_reviewer_ties_then_equivalent_private_cards():
    a = Review(10, 4, 11, {11: 2, 12: 1, 13: 0})
    b = Review(10, 4, 12, {11: 1, 12: 2, 13: 0})
    # 11 and 12 are one private run. 13 starts a new suit.
    mask = (1 << 11) | (1 << 13)
    assert compare_reviews(a, a, mask) == "same"
    assert compare_reviews(a, b, mask) == "equivalent"
    assert compare_reviews(a, b, mask | (1 << 12)) == "different"
    assert compare_reviews(a, b._replace(points={11: 2, 12: 2, 13: 0}), mask) == "tied"
    assert (
        compare_reviews(a, b._replace(best=13, points={11: 0, 12: 1, 13: 2}), mask)
        == "different"
    )


def test_reviewer_depth_requires_complete_matched_prices():
    data = ["depth " + row for row in rows()]
    for depth in DEPTHS:
        for j, best, value in [(3, 53, 4), (4, 52, -2)]:
            data.append(
                f"depth review 42 {j} {depth} 100 8 {best} 52 0 53 {value} 54 -3 55 -4 72 -5"
            )
    text = "\n".join(data)
    games, reviews, _ = read(text, (1, 0))
    assert len(games) == 1 and len(reviews) == 6
    with pytest.raises(ValueError, match="Incomplete"):
        read("\n".join(data[:-1]), (1, 0))
    with pytest.raises(ValueError, match="reference"):
        read(text.replace("12 100 8 53 52 0 53 4", "12 100 8 53 52 0 53 3"), (1, 0))
