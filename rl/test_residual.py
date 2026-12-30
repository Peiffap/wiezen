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


def test_bidding_evidence_uses_global_action_ids(tmp_path, monkeypatch, capsys):
    import io
    import sys

    from bid_likelihood import run
    from safetensors.torch import save_file

    model = Residual()
    with torch.no_grad():
        model.policy[-1].weight.zero_()
        model.policy[-1].bias.zero_()
        model.policy[-1].bias[53] = torch.log(torch.tensor(3.0))
    path = tmp_path / "policy.safetensors"
    save_file(model.state_dict(), path)
    # Same action, different menu positions. Also test the opposite action.
    monkeypatch.setattr(
        sys, "stdin", io.StringIO("3\n53 2 52 53 5\n53 2 53 52 4\n52 2 53 52 1\n")
    )
    run(path)
    assert list(map(float, capsys.readouterr().out.split())) == pytest.approx(
        [0.75, 0.75, 0.25]
    )


def test_opponent_pool():
    def uniform(obs, legal):
        return [1 / len(legal)] * len(legal), 0.0

    args = uniform, 41025, 1, 1, False
    baseline, counts = native.rl_pool(*args, ["reference"] * 4)
    assert baseline == native.rl_hybrid(*args)
    strong, _ = native.rl_pool(*args, ["reference"] * 4, strong=True)
    assert sum(strong[1]) == 0 and strong[2] != baseline[2]
    # The switch cannot affect the learner when all seats self-play.
    own = uniform, 1, 15, 2, True, ["reference"] * 4
    assert native.rl_pool(*own) == native.rl_pool(*own, strong=True)
    assert not any(c[1] for c in counts)
    changed, actions = native.rl_pool(*args, ["ask"] * 4)
    assert sum(changed[1]) == 0
    assert actions[0][1] == 0
    assert any(c[1] and c[2] and c[3] for c in actions[1:])
    with pytest.raises(ValueError, match="evaluation only"):
        native.rl_pool(uniform, 1, 3, 1, True, ["ordered"] * 4)
    with pytest.raises(ValueError, match="unknown"):
        native.rl_pool(*args, ["unknown"] * 4)


def test_league_balance_and_pairing():
    from collections import Counter

    from residual_league import POOL, assignment, summary

    for p in range(4):
        styles = Counter()
        for i in range(240):
            seats, opponents = assignment(i)
            if not (seats >> p) & 1:
                styles[opponents[p]] += 1
        assert styles == dict.fromkeys(POOL, 12)
    result = summary([[1, 2], [-3, -2]], 42)
    assert result["interval"] == [1, 1]
    assert result["change"] == 1
