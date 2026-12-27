import numpy as np
import pytest
from allocation_audit import audit, selections


def test_reinvest_only_complete_sweeps_and_respect_ties():
    x = np.zeros((3, 32, 3))
    x[0, :, 2] = -1  # Drop after eight, buy two additional paired draws.
    x[0, 12:, 1] = 4
    x[1, :, 0] = 2  # One survivor, stop early.
    x[2, 12:, 1] = 4  # Cannot afford this sweep with all three active.
    full, fixed, final, draws, capped = selections(x, 12)
    assert full.tolist() == fixed.tolist() == [0, 0, 0]
    assert final.tolist() == [1, 0, 0]
    assert draws.tolist() == [14, 8, 12]
    assert not capped.any()
    assert selections(x[:, :13], 12)[-1].tolist() == [True, False, False]


def test_cut_can_cost_points_and_assessment_is_separate():
    x = np.zeros((1, 16, 2))
    x[0, :8, 1] = -1
    x[0, 8:, 1] = 5
    full, fixed, final, draws, _ = selections(x, 12)
    assert (full[0], fixed[0], final[0], draws[0]) == (1, 0, 0, 8)
    rng = np.random.default_rng(42)
    result = audit(rng.integers(-10, 11, (96, 7)), 32, rng)
    net = result["net_points"]
    assert net == pytest.approx(result["final_points"] - result["baseline_points"])
    assert net == pytest.approx(
        result["pruning_points"] + result["reinvestment_points"]
    )
    assert net == pytest.approx(result["net_gain"] + result["net_loss"])
    with pytest.raises(ValueError):
        audit(x[0], 12, rng, reserve=4)
