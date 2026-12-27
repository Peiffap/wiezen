"""Run in the separate RL environment with the experimental extension installed."""

import pytest
import torch
from model import ACTIONS, FEATURES, Net, load
from safetensors.torch import save_file
from train import tensors, update

from wiezen_core import _wiezen_core as native


def test_torch_and_rust_agree_on_masked_policy_and_value(tmp_path):
    torch.manual_seed(435)
    net = Net(37)
    path = tmp_path / "weights.safetensors"
    save_file(net.state_dict(), str(path))
    restored = load(path).export()
    for features, legal in [
        ([0, 31, 43, 207, 953, 1023], [0, 31, 43]),
        ([18, 1022], [52, 65, 79]),
        ([523], [82]),
    ]:
        x = torch.zeros(1, FEATURES)
        x[0, features] = 1
        mask = torch.zeros(1, ACTIONS, dtype=torch.bool)
        mask[0, legal] = True
        logits, value = net(x, mask)
        policy = logits.softmax(-1)
        assert not policy[~mask].any()
        p, v = native.rl_predict(restored, features, legal)
        assert p == pytest.approx(policy[0, legal].tolist(), abs=1e-6)
        assert v == pytest.approx(value.item(), abs=1e-6)


def test_self_play_produces_legal_repeatable_targets_and_updates_both_heads():
    torch.manual_seed(77)
    net = Net(32)
    weights = net.export()
    episode = native.rl_self_play(weights, 1912, 4, 16)
    assert episode == native.rl_self_play(weights, 1912, 4, 16)
    rows = [r for _, game in episode for r in game]
    assert rows
    for features, actions, policy, score in rows:
        assert len(actions) == len(policy) > 1
        assert min(policy) >= 0 and sum(policy) == pytest.approx(1)
        assert len(set(features)) == len(features)
        assert score * 30 == pytest.approx(round(score * 30), abs=1e-5)
    before = net.head.weight.detach().clone()
    update(
        net,
        torch.optim.AdamW(net.parameters(), lr=0.005, weight_decay=0),
        tensors(rows),
    )
    changes = net.head.weight.detach() - before
    assert changes[-1].abs().sum() > 0 and changes[:-1].abs().sum() > 0


def test_network_match_repeats_and_rejects_bad_inputs():
    w = Net(16).export()
    args = (w, w, 1949, 5, 0, 0, 12)
    result = native.rl_match(*args)
    assert result[:3] == native.rl_match(*args)[:3]
    assert sum(result[1]) == 0 and sum(result[2]) > 0
    with pytest.raises(ValueError):
        native.rl_match(w, None, 1, 5, 0, 0, 12)
    with pytest.raises(ValueError):
        native.rl_predict(([], [], [], []), [0], [1])
    with pytest.raises(ValueError):
        native.rl_predict(w, [1024], [1])
