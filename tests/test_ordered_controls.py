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


def test_completed_previous_pass_pair_uses_a_separate_block():
    from experiments.ordered_study.controls import fixtures

    class Views:
        def position_view(self, seed, p):
            assert p in ([52, 53, 54, 52, 52], [52, 52, 53, 52, 52, 54])
            return p, 3, [4, 6], "play", "C", 0, "view"

    rows = list(fixtures(Views(), "previous_pass"))
    assert len(rows) == 32
    assert {row["seed"] for row in rows} == {
        (0xDC10 << 48) + 1024 + i for i in range(16)
    }


def test_supplemental_histories_reach_matching_native_opening_play():
    from experiments.ordered_study.controls import PAIRS
    from wiezen_core import _wiezen_core as native

    seed = (0xDC10 << 48) + 1024
    first, second = [native.position_view(seed, p) for p in PAIRS["previous_pass"]]
    assert first[1:6] == second[1:6]
    assert first[3:6] == ("play", "Vraag + meegaan", 0)
    assert first[6] != second[6]
    inputs = []
    for prefix, *_, obs in (first, second):
        row = native.position_search(
            seed, prefix, obs, "rust_a", 1, 35, fixed=1, profile=native.SearchProfile()
        )
        inputs.append(
            {
                k: row[k]
                for k in ("dealer", "turned", "declaration", "hand", "representatives")
            }
        )
    assert inputs[0] == inputs[1]
