"""Verify the opt-in duel format through the actual extension with fixed work."""

import pytest

import strategy


@pytest.mark.skipif(strategy._rust_core is None, reason="Native match driver")
def test_duel_trace_preserves_legacy_rows_and_distinguishes_forced_plays():
    native = strategy.require_native()
    assert native.RL_DUEL_TRACE_VERSION == 2
    # Always pass. On seed 1 the anonymous declaration then stands, forcing
    # the partner's first play. A single neural trial keeps the test deterministic.
    weights = ([0.0] * 1024, [0.0], [0.0] * 84, [0.0] * 52 + [100.0] + [0.0] * 31)
    args = (weights, weights, 1, 3, 0, 0, 1, None, 0, 0)
    old, full = [], []
    legacy, _ = native.rl_duel(*args, old)
    result, _ = native.rl_duel(*args, trace=full, trace_version=2)
    assert legacy[:3] == result[:3] == native.rl_duel(*args)[0][:3]
    assert len(full) == len(old) == 56
    for i, (before, after) in enumerate(zip(old, full, strict=True)):
        assert len(before) == 6 and len(after) == 8
        # Microseconds vary even with a fixed number of trials.
        assert before[:3] + before[4:] == after[:3] + after[4:6]
        assert after[6] == ("auction" if i < 4 else "play")
        assert after[7] is None  # The network reports points only.
    assert full[4][2:] == (1, 0, 0, None, "play", None)
    with pytest.raises(ValueError, match="trace version"):
        native.rl_duel(*args, trace=full, trace_version=3)
    assert len(full) == 56
