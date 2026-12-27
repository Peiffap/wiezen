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
        native.rl_match(*args, False, (250, 6250))
    with pytest.raises(ValueError):
        native.rl_predict(([], [], [], []), [0], [1])
    with pytest.raises(ValueError):
        native.rl_predict(w, [1024], [1])


def test_direct_candidate_never_searches_or_uses_a_clock():
    # Select Vraag, then Pass on all following bids, then accept alone.
    net = Net(16)
    with torch.no_grad():
        net.head.weight.zero_()
        net.head.bias.zero_()
        net.head.bias[53] = 4
        net.head.bias[52] = 3
        net.head.bias[80] = 2
    w = net.export()
    for mask in (3, 12):
        result = native.rl_match(w, w, 1949, mask, 0, 0, 16, True)
        visits, seconds = result[2:]
        assert all(v == 0 for i, v in enumerate(visits) if mask & (1 << i))
        assert any(t > 0 for i, t in enumerate(seconds) if mask & (1 << i))
        assert sum(visits) > 0


def test_newest_weights_play_every_batch_even_between_disk_saves(tmp_path, monkeypatch):
    import json
    import sys

    import train
    from checkpoints import checkpoint

    original = tmp_path / "previous"
    original.mkdir()
    with pytest.raises(ValueError):
        checkpoint(original)
    (original / "settings.json").write_text(
        json.dumps(dict(seed=999, search=native.RL_SEARCH))
    )
    initial = Net(8)
    save_file(Net(8).state_dict(), str(original / "0000000.safetensors"))
    save_file(initial.state_dict(), str(original / "0000008.safetensors"))
    (original / "0000009.tmp").touch()
    batches = []

    def self_play(weights, seed, games, simulations, *, active_bids, bid_temperature):
        assert bid_temperature == 0.5
        assert not active_bids
        batches.append((seed, weights))
        return [(("Redeal", [([0], [52, 53], [1.0, 0.0], 0.0)]), [], [])] * games

    monkeypatch.setattr(native, "rl_training_outcomes", self_play)
    output = tmp_path / "new"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "train.py",
            "--start",
            str(original),
            "--output",
            str(output),
            "--rounds",
            "3",
            "--save-every",
            "3",
            "--games",
            "2",
            "--replay",
            "3",
            "--steps",
            "1",
        ],
    )
    train.main()
    assert json.loads((output / "settings.json").read_text())["bid_temperature"] == 0.5
    assert [s for s, _ in batches] == [1007, 1009, 1011]
    assert initial.export() == batches[0][1]
    assert batches[0][1] != batches[1][1] != batches[2][1]
    assert checkpoint(output).name == "0000006.safetensors"
    assert not (output / "0000002.safetensors").exists()
    history = [
        json.loads(line)
        for line in (output / "training.jsonl").read_text().splitlines()
    ]
    assert [e["self_play_step"] for e in history] == [0, 1, 2]
    assert history[-1]["trained_deals"] == 14


def test_auction_logging_preserves_examples_and_matches_actor_returns():
    torch.manual_seed(45)
    weights = Net(12).export()
    batch = native.rl_training_batch(weights, 3119, 8, 12)
    assert [game for game, _ in batch] == native.rl_self_play(weights, 3119, 8, 12)
    for (_, rows), bids in batch:
        decisions = [row for row in rows if 52 in row[1] or 80 in row[1]]
        assert bids
        for (_, legal, pi, value), (picked, best, visits, points) in zip(
            decisions, bids, strict=True
        ):
            assert pi[legal.index(best)] == max(pi)
            assert 0 < visits == round(48 * pi[legal.index(picked)])
            assert points == pytest.approx(value * 30)


def test_opening_join_and_final_contract_are_distinct():
    from train import auction_counts

    def hand(contract, *actions):
        return (
            (contract, []),
            [(a, 52, 1, -75) for a in actions],
            [] if contract == "Redeal" else [-75],
        )

    counts = auction_counts(
        [
            hand("Redeal", 53, 81),
            hand("Vraag alleen", 53, 80),
            hand("Vraag + meegaan", 53, 54),
            hand("Solo", 53, 54, 74),
            hand("Solo slim", 53, 78, 79),
        ]
    )
    assert counts["asked"] == 5
    assert counts["joined"] == 2
    assert counts["joined_overbid"] == counts["overbid"] == counts["declined"] == 1
    assert counts["Meegaan_played"] == counts["Vraag alleen_played"] == 1
    assert counts["Solo"] == counts["Solo_one"] == counts["Solo_pass_top"] == 2
    assert counts["Solo_played"] == 1 and counts["Solo_points"] == -75


def test_bid_visits_include_unpicked_options_and_ignore_cards():
    from train import bid_visits

    records = [
        ([], [53, 52], [0.25, 0.75], 0.0),
        ([], [52, 54], [1.0, 0.0], 0.0),
        ([], [80, 81], [0.25, 0.75], 0.0),
        ([], [0, 51], [0.5, 0.5], 0.0),
    ]
    counts = bid_visits(records, 192)
    assert counts["Pass"] == 2 and counts["Pass_visits"] == 336
    assert counts["Vraag"] == 1 and counts["Vraag_visits"] == 48
    assert counts["Meegaan"] == 1 and counts["Meegaan_visits"] == 0


def test_active_bid_search_is_opt_in_and_repeatable():
    torch.manual_seed(48)
    args = (Net(12).export(), 678, 4, 24)
    regular = native.rl_training_batch(*args)
    assert regular == native.rl_training_batch(*args, active_bids=False)
    variant = native.rl_training_batch(*args, active_bids=True)
    assert variant == native.rl_training_batch(*args, active_bids=True)
    assert regular != variant


def test_settled_declarers_come_from_final_contract_independent_of_bid_trace():
    from train import auction_counts

    batch = [
        (("Troel", []), [], [4]),
        (("Troela", []), [], [-6]),
        (("Abondance 9", []), [(56, 56, 10, 5), (57, 57, 20, -15)], [-15]),
        (("Abondance 12", []), [(68, 68, 16, 27)], [27]),
        (("Miserie", []), [], [28, -28]),
        (("Redeal", []), [], []),
    ]
    c = auction_counts(batch)
    assert c["Troel_won"] == 1 and c["Troel_points"] == 4
    assert c["Troela_played"] == 1 and c["Troela_won"] == 0
    assert c["Abondance 9_played"] == 1 and c["Abondance 9_points"] == -15
    assert c["Abondance 12_won"] == 1 and c["Abondance 12_points"] == 27
    assert c["Miserie_played"] == 2 and c["Miserie_won"] == 1
    assert not c["Redeal_played"]


def test_native_outcomes_keep_both_existing_interfaces():
    torch.manual_seed(331)
    args = (Net(8).export(), 4100, 32, 4)
    outcomes = native.rl_training_outcomes(*args)
    assert [(game, bids) for game, bids, _ in outcomes] == native.rl_training_batch(
        *args
    )
    for (contract, _), _, points in outcomes:
        if contract == "Redeal":
            assert points == []
        elif contract in ("Piccolo", "Miserie", "Miserie op tafel"):
            assert 1 <= len(points) <= 3
        else:
            assert len(points) == 1


def test_bid_temperature_changes_sampling_only_after_search():
    torch.manual_seed(13)
    args = (Net(12).export(), 678, 32, 24)
    cold = native.rl_training_outcomes(*args)
    assert cold == native.rl_training_outcomes(*args, bid_temperature=0.5)
    warm = native.rl_training_outcomes(*args, bid_temperature=1)
    assert cold != warm
    for ((_, left), a, _), ((_, right), b, _) in zip(cold, warm, strict=True):
        # The opening policy and favorite precede the first sample. The
        # settlement and later observations can differ after the auction.
        assert left[0][:3] == right[0][:3]
        assert a[0][1] == b[0][1]
    with pytest.raises(ValueError, match="bid_temperature"):
        native.rl_training_outcomes(*args, bid_temperature=0)
