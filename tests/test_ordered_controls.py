import pytest

from experiments.ordered_study.controls import compare, requests, validate


def test_identical_pricing_seeds_but_separate_proposal_repetitions():
    cases = [dict(seed=1, id="test", prefix=p) for p in ([52], [53])]
    rows = [r.split() for r in requests(cases)]
    assert len(rows) == 8 and rows[0][1] != rows[4][1]
    assert [r[4:] for r in rows[:4]] == [r[4:] for r in rows[4:]]
    assert rows[0][4] == rows[1][4] != rows[2][4]
    assert len({r[5] for r in rows}) == 4


def test_check_physical_match_before_any_contrast():
    a = dict(
        truth={1: 0},
        known={},
        feasible={1: 3},
        voids=[0, 1, 0, 0],
        turned=2,
        declaration="-",
        caller="-",
        primary="0",
        partner="1",
    )
    b = dict(a, primary="1", partner="0")
    validate("reopened", [a, b])
    validate("swap_void", [a, a])
    with pytest.raises(ValueError, match="roles"):
        validate("displaced", [a, b])
    with pytest.raises(ValueError, match="physical"):
        validate("reopened", [a, dict(b, truth={1: 1})])
    with pytest.raises(ValueError, match="void"):
        validate("swap_void", [dict(a, voids=[0] * 4)])


def test_require_matching_world_order_and_count_owner_shift_once():
    def row(p):
        return dict(
            keys=["x", "y"],
            owners={"U": {1: [0.5, 0.5]}, "B": {1: p}},
            weights={"B": p},
        )

    a, b = row([0.75, 0.25]), row([0.5, 0.5])
    assert compare(a, b) == (0.25, 0.25)
    with pytest.raises(ValueError, match="banks"):
        compare(a, dict(b, keys=["y", "x"]))
