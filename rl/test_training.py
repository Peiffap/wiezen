"""Run in the separate RL environment with the experimental extension installed."""

import pytest
import torch
from model import ACTIONS, FEATURES, Net, load
from safetensors.torch import save_file
from train import tensors, update

from wiezen_core import _wiezen_core as native


def test_weightless_duel_is_reserved_for_rust_players():
    from evaluate import ENGINES, RUST_ONLY

    def duel(mask, candidate, reference):
        native.rl_duel(
            None, None, 123, mask, 1000, 15000, 0, False, None, candidate, reference
        )

    rust = [i for i, name in enumerate(ENGINES) if name in RUST_ONLY]
    for candidate in rust:
        for reference in [0, *rust]:
            if candidate != reference:
                with pytest.raises(ValueError, match="invalid seats"):
                    duel(0, candidate, reference)
    for candidate in (0, len(ENGINES)):
        with pytest.raises(ValueError, match="frozen model"):
            duel(3, candidate, 0)


@pytest.mark.parametrize("width", [37, 64])
def test_torch_and_rust_agree_on_masked_policy_and_value(tmp_path, width):
    torch.manual_seed(435)
    net = Net(width)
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


def test_return_offers_count_each_choice_but_only_pay_a_joiner():
    from train import auction_counts

    def hand(contract, actions, points):
        records = [([], legal, [], 0) for _, legal in actions]
        partner = -25 if contract == "Solo" else (points[0] if points else 0)
        bids = [(a, a, 1, partner if a == 54 else 0) for a, _ in actions]
        return (contract, records), bids, points

    opening = [(52, [52, 53])] * 2 + [(53, [52, 53])]
    first = (52, [52, 54, 55])
    decline = (52, [52, 54, 55])
    join = (54, [52, 54, 55])
    counts = auction_counts(
        [
            hand("Vraag + meegaan", opening + [first, decline, join], [-6]),
            hand("Vraag + meegaan", opening + [(54, [52, 54, 55])], [2]),
            hand("Solo", opening + [first, join, (74, [52, 74])], [75]),
            hand("Redeal", opening + [first, decline, decline, (81, [80, 81])], []),
        ]
    )
    assert counts["return_offers"] == 5
    assert counts["joined"] == 3 and counts["return_joined"] == 2
    assert counts["return_points"] == -31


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


def test_abondance_visits_and_sampling_are_separate_for_each_level():
    from train import bid_visits

    legal = [52, *range(56, 72)]
    visits = [8, 2, 2, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3]
    records = [
        ([], legal, [v / 16 for v in visits], 0.0),
        ([], [52, 69], [1.0, 0.0], 0.0),
    ]
    c = bid_visits(records, 16)
    assert c["Abondance 9"] == c["Abondance 10"] == c["Abondance 11"] == 1
    assert c["Abondance 12"] == 2
    assert [c[f"Abondance {i}_visits"] for i in range(9, 13)] == [4, 1, 0, 3]
    # Two suits with two visits each contribute 2² + 2², never (2 + 2)².
    assert c["Abondance 9_expected"] == pytest.approx(8 / 82)
    assert c["Abondance 12_expected"] == pytest.approx(9 / 82)
    assert bid_visits(records, 16, 1)["Abondance 9_expected"] == 4 / 16
    assert sum(v for k, v in c.items() if k.endswith("_expected")) == pytest.approx(2)


def test_only_standing_bids_receive_their_own_preference_and_settlement():
    from train import auction_counts

    batch = [
        (
            ("Abondance 10", []),
            [(56, 56, 20, -6), (60, 60, 25, -6), (63, 52, 1, 18)],
            [18],
        ),
        (("Abondance 11", []), [(67, 67, 100, -24)], [-24]),
        (("Redeal", []), [(52, 71, 3, 0)], []),
        (("Miserie", []), [(72, 72, 100, -28), (72, 52, 20, 28)], [28, -28]),
        (("Vraag + meegaan", []), [(53, 52, 10, 2), (54, 54, 90, 2)], [2]),
        (("Vraag alleen", []), [(53, 53, 120, -12), (80, 81, 5, -12)], [-12]),
    ]
    c = auction_counts(batch)
    assert "Abondance" not in c
    assert c["Abondance 9_top"] == 1 and not c["Abondance 9_preferred_played"]
    assert c["Abondance 10"] == 2 and c["Abondance 10_played"] == 1
    assert (
        c["Abondance 10_exploratory_points"] == 18
        and not c["Abondance 10_preferred_played"]
    )
    assert c["Abondance 11_preferred_points"] == -24
    assert c["Abondance 12_favored"] == 1 and not c["Abondance 12"]
    assert (
        c["Miserie_preferred_points"] == -28 and c["Miserie_exploratory_points"] == 28
    )
    assert (
        c["Meegaan_preferred_points"] == 2
        and c["Vraag alleen_exploratory_points"] == -12
    )


@pytest.mark.parametrize("temperature", [0.5, 1.0])
def test_preference_split_reconciles_with_native_settlements(temperature):
    from train import auction_counts

    torch.manual_seed(47)
    games = native.rl_training_outcomes(
        Net(12).export(), 678, 96, 8, bid_temperature=temperature
    )
    c = auction_counts(games)
    for (contract, _), _, _ in games:
        if contract in ("Troel", "Troela", "Redeal"):
            continue
        key = "Meegaan" if contract == "Vraag + meegaan" else contract
        for metric in ("played", "won", "points"):
            assert (
                c[f"{key}_{metric}"]
                == c[f"{key}_preferred_{metric}"] + c[f"{key}_exploratory_{metric}"]
            )


def test_practice_replays_only_the_opener_and_never_labels_a_scripted_bid():
    torch.manual_seed(55)
    net = Net(12).export()
    starts = [(i, False) for i in range(24)] + [(i, True) for i in range(24)]
    args = (net, 930, starts, 8, 0.5, False)
    batch = native.rl_practice(*args)
    assert batch == native.rl_practice(*args)
    for post, pre in zip(batch[:24], batch[24:], strict=True):
        target, actual, points, rows = post
        assert target == actual == pre[0]
        assert all(max(legal) < 52 for _, legal, _, _ in rows)
        assert 52 in pre[3][0][1] and 53 in pre[3][0][1]
        assert all(p * 64 == pytest.approx(round(p * 64)) for p in pre[3][0][2])
        holding = {f for f in rows[0][0] if f < 52}
        assert len(holding) == 13
        assert holding == {f for f in pre[3][0][0] if f < 52}
        for _, _, score, examples in (post, pre):
            for x, actions, pi, value in examples:
                assert {f for f in x if f < 52} <= holding
                assert len(actions) == len(pi)
                assert sum(pi) == pytest.approx(1)
                assert value * 30 == pytest.approx(score, abs=1e-5)
    assert min(p for _, _, p, _ in batch[:24]) < 0 < max(p for _, _, p, _ in batch[:24])


def test_curriculum_archive_is_bounded_and_only_revisits_past_observations():
    from train import Curriculum

    stream = Curriculum(32)
    replica = Curriculum(32)
    for _ in range(260):
        before = set(stream.archive)
        starts = stream.starts(64)
        assert starts == replica.starts(64)
        assert len(starts) == (12 if before else 8)
        assert all((s in before) == revisit for s, revisit in starts)
    assert len(stream.archive) == 2048


def test_curriculum_changes_learning_without_contaminating_deal_counts(
    tmp_path, monkeypatch
):
    import json
    import sys

    import train

    results = []
    for option in ([], ["--curriculum"]):
        out = tmp_path / ("curriculum" if option else "normal")
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "train.py",
                "--output",
                str(out),
                "--games",
                "8",
                "--rounds",
                "2",
                "--save-every",
                "1",
                "--steps",
                "1",
                "--simulations",
                "4",
                "--width",
                "8",
                *option,
            ],
        )
        train.main()
        rows = [
            json.loads(row) for row in (out / "training.jsonl").read_text().splitlines()
        ]
        assert rows[-1]["games"] == rows[-1]["trained_deals"] == 16
        assert all(sum(row["contracts"].values()) == 8 for row in rows)
        results.append((rows, load(out / "0000008.safetensors").export()))
    (base, w1), (curr, w2) = results
    assert "practice" not in base[0]
    assert curr[0]["practice"]["starts"] == 1 and curr[1]["practice"]["revisits"] == 1
    assert curr[1]["practice"]["examples"] > 0
    for field in ("contracts", "auction", "bid_visits", "decisions"):
        assert base[0][field] == curr[0][field]
    assert w1 != w2


def test_continuation_needs_both_completed_log_and_final_weights(tmp_path, monkeypatch):
    import json

    import continuous

    run = tmp_path / "run"
    run.mkdir()
    (run / "settings.json").write_text(
        json.dumps(dict(rounds=2, games=64, previous_deals=128))
    )
    log = run / "training.jsonl"
    log.write_text('{"games":64}\n')
    dashboard = tmp_path / "index.html"
    monkeypatch.setattr(continuous, "render", lambda *a, **k: "live")
    child = type("Child", (), {"poll": lambda self: 1})()
    with pytest.raises(RuntimeError, match="stopped early"):
        continuous.follow(run, dashboard, child)
    log.write_text('{"games":128}\n')
    with pytest.raises(FileNotFoundError):
        continuous.follow(run, dashboard)
    final = run / "0000128.safetensors"
    final.touch()
    assert continuous.follow(run, dashboard) == (final, 256)
    assert dashboard.read_text() == "live"
    assert (run / "progress.html").read_text() == "live"


def test_paired_trumps_reuse_the_deal_without_changing_normal_training():
    torch.manual_seed(55)
    net = Net(12).export()
    starts = [(i, False) for i in range(64)] + [(i, True) for i in range(12)]
    args = (net, 930, starts, 4, 0.5, False)
    base = native.rl_practice(*args)
    paired = native.rl_practice(*args, paired_trumps=True)
    assert paired[: len(base)] == base
    originals = [
        r for r in base[:64] if r[0] == "Solo" or r[0].startswith("Abondance ")
    ]
    assert {r[0] for r in originals} == {
        "Solo",
        *(f"Abondance {n}" for n in range(9, 13)),
    }
    for original, alternate in zip(originals, paired[len(base) :], strict=True):
        assert original[:2] == alternate[:2]
        first, other = (set(r[3][0][0]) for r in (original, alternate))
        # Only the opener's bid, standing bid and contract trump may change.
        assert len(first ^ other) == 6
        for start, end in ((748, 776), (860, 888), (957, 961)):
            assert len((first ^ other) & set(range(start, end))) == 2
        for _, legal, _, value in alternate[3]:
            assert max(legal) < 52
            assert value * 30 == pytest.approx(alternate[2], abs=1e-5)
    assert any(
        a[2] > 0 > b[2] for a, b in zip(originals, paired[len(base) :], strict=True)
    )


def test_widen_preserves_both_heads_and_new_columns_learn():
    torch.manual_seed(17)
    model = Net(8).eval()
    larger = model.widen(24)
    assert not larger.training
    assert model.widen(8) is model
    with pytest.raises(ValueError):
        model.widen(7)
    with pytest.raises(ValueError):
        model.widen(513)
    batch = tensors(
        [
            ([0, 3, 5, 194], [0, 3, 5], [0.0, 1.0, 0.0], -0.5),
            ([47, 98, 201], [52, 53], [1.0, 0.0], 0.9),
        ]
    )
    torch.testing.assert_close(model(*batch[:2]), larger(*batch[:2]))
    for x, legal in [([0, 3, 5, 194], [0, 3, 5]), ([47, 98, 201], [52, 53])]:
        p, v = native.rl_predict(model.export(), x, legal)
        p2, v2 = native.rl_predict(larger.export(), x, legal)
        assert p2 == pytest.approx(p, abs=1e-6)
        assert v2 == pytest.approx(v, abs=1e-6)
    assert not larger.head.weight[:, 8:].any()
    update(larger, torch.optim.SGD(larger.parameters(), lr=0.01), batch)
    assert larger.head.weight[:, 8:].any()


def test_reopened_auction_trace_replays_every_action():
    assert native.AUCTION_RULES == "clockwise_reopen_v1"
    weights = Net(8).export()
    trace = []
    args = (weights, weights, 77, 3, 0, 0, 4, False, None, 0, 0)
    result, _ = native.rl_duel(*args, trace=trace)
    plain, _ = native.rl_duel(*args)
    assert result[:3] == plain[:3]
    assert trace and sum(r[4] for r in trace) == sum(result[2])
    assert all(
        (estimate is not None) == (choices > 1)
        for _, _, choices, _, _, estimate in trace
    )
    with pytest.raises(ValueError, match="finished replay"):
        native.rl_recheck(77, [r[1] for r in trace], 1000, 7)
    with pytest.raises(ValueError, match="illegal replay"):
        native.rl_recheck(77, [54], 1000, 7)


def test_suit_relabeling_preserves_hearts_and_maps_all_observations_and_targets():
    from itertools import permutations

    from train import permute_batch, suit_indices

    for order in permutations((1, 2, 3)):
        x, a = suit_indices(order)
        assert sorted(x.tolist()) == list(range(FEATURES))
        assert sorted(a.tolist()) == list(range(ACTIONS))
        assert a[[0, 12, 52, 56, 74, 78, 79, 82]].tolist() == [
            0,
            12,
            52,
            56,
            74,
            78,
            79,
            82,
        ]
        assert x[[957, 961, 970, 988]].tolist() == [957, 961, 970, 988]

    # Swap clubs and diamonds. Include all 13 card planes and each bid plane.
    def fixture(s):
        features = [i + 13 * s + 3 for i in range(0, 676, 52)]
        features += [i + s for i in (*range(732, 748, 4), 957, 970)]
        features += [i + 4 + s for i in range(748, 888, 28)]
        features += [988 + 9 * s + 7, 928, 896, 0]
        actions = [13 * s + 3, 56 + s, 68 + s, 74 + s, 52]
        return tensors([(features, actions, [0.4, 0.1, 0.2, 0.25, 0.05], -0.5)])

    mapped = permute_batch(fixture(1), suit_indices((2, 1, 3)))
    for got, want in zip(mapped, fixture(2), strict=True):
        assert torch.equal(got, want)
