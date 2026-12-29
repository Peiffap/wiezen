import pytest
import torch
from residual import Residual, frozen
from train import native, tensors


def test_replay_and_frozen_actor():
    seed = next(i for i in range(100) if passes(i))
    _, rows = native.rl_replay(seed, [52] * 4, [0.0] * 4)
    with pytest.raises(ValueError):
        native.rl_replay(seed, [52] * 3, [0.0] * 4)
    net = Residual(8, 1).eval()
    x, legal, pi, y = tensors(rows)
    logits, values = net(x, legal)
    assert torch.isneginf(logits[~legal]).all()
    assert pi[:, 52].eq(1).all() and y.eq(0).all()
    callback = frozen(net)
    for i, (obs, actions, _, _) in enumerate(rows):
        p, v = callback(obs, actions)
        assert v == pytest.approx(values[i].item(), abs=1e-5)
        assert p == pytest.approx(logits[i].softmax(0)[actions].tolist(), abs=1e-5)


def passes(seed):
    try:
        native.rl_replay(seed, [52] * 4, [0.0] * 4)
        return True
    except ValueError:
        return False


def test_hybrid_normalization_and_terminal_returns():
    def uniform(obs, legal):
        return [1 / len(legal)] * len(legal), 0.0

    for mask in [3, 15]:
        (_, rows), scores, visits, sims = native.rl_hybrid(uniform, 1, mask, 2, True)
        assert sum(scores) == 0 and (visits > 0) == (mask == 3)
        assert sims and rows
        for obs, actions, pi, target in rows:
            assert max(obs) < 1024 and len(pi) == len(actions)
            assert sum(pi) == pytest.approx(1)
            assert min(abs(target * 30 - score) for score in scores) < 1e-4
    with pytest.raises(ValueError, match="invalid policy"):
        native.rl_hybrid(lambda *_: ([], 0.0), 1, 15, 2, True)
