import pytest

from experiments.ordered_study.assessment import rate


def test_comparison_preserves_each_reviewers_common_streams():
    def review(x, y):
        return dict(actions={52: {0: dict(value=x)}, 55: {0: dict(value=y)}})

    def selected(a):
        return dict(choice=a, visits=121, draws=96, cost=dict(outer=[20]))

    c = dict(
        id="id",
        seed=2**63 + 1,
        stages=["later"],
        cohort="natural",
        contract="Auction",
        prefix=[52],
        actor=2,
    )
    review_rows = {
        ("id", "A"): [review(-1, 0), review(1, 3)],
        ("id", "B"): [review(3, -1), review(2, 4)],
    }
    pair = rate(c, 1, selected(52), selected(55), review_rows)
    assert pair["A"]["gain"] == pytest.approx(1.5)
    assert pair["B"]["gain"] == -1
    assert pair["cluster"] == str(c["seed"])
    assert rate(c, 1, selected(52), selected(52), review_rows)["B"]["gain"] == 0
