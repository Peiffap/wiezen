import json

import overnight as log


def test_new_milestones_ignore_ordinary_saves_and_legacy_rules(tmp_path):
    run = tmp_path / "after-199872"
    run.mkdir()
    config = dict(previous_deals=199872, games=64)
    for n in (0, 64, 128, 4096):
        (run / f"{n:07d}.safetensors").touch()
    path = run / "settings.json"
    path.write_text(json.dumps(config))
    assert not list(log.milestones(tmp_path))
    path.write_text(json.dumps(dict(config, auction_rules=log.RULES)))
    assert list(log.milestones(tmp_path)) == [
        (200000, run / "0000128.safetensors", False)
    ]


def test_recheck_only_pairs_identical_prefixes_and_orders_candidate_first(monkeypatch):
    def game(mask, bid, card):
        return dict(
            mask=mask,
            seed=3,
            scores=[0] * 4,
            rotation=mask,
            trace=[[0, bid, 3, 100, 10, 0], [1, card, 2, 100, 10, 1]],
        )

    board = [game(1, 53, 13), game(2, 52, 14)]
    assert log.contrast([board], "play") is None
    assert log.contrast([board], "auction")["actions"] == [53, 52]
    board[1] = game(2, 53, 14)
    d = log.contrast([board], "play")
    assert d["actions"] == [14, 13] and d["prefix"] == [53]
    monkeypatch.setattr(log.native, "rl_recheck", lambda *args: (1, 13, 1.5))
    assert log.recheck(d)["clock"] == 10000
    assert log.name(13) == "2♣" and log.name(61) == "Abondance 10 ♣"
    assert log.contrast([[game(1, 72, 13), game(2, 72, 14)]], "play") is None


def test_no_promotion_from_small_samples_or_conflicting_points_and_wins():
    assert log.verdict([2] * 101) == "In progress"
    assert log.verdict([0] * 80 + [1] * 22) == "Too few decisive boards"
    assert log.verdict([1] * 90 + [-30] * 12) == "Keep reference"
    assert log.verdict([1] * 90 + [-1] * 12) == "Confirm on fresh boards"


def test_milestones_split_search_mass_from_joining_after_a_pass():
    import torch

    def uniform(x, mask):
        return torch.zeros_like(mask, dtype=torch.float).masked_fill(
            ~mask, -torch.inf
        ), None

    offered = ([928], [52, 54], [0.75, 0.25], 0.0)
    records = [offered] * 4 + [offered, ([928], [52, 54], [1.0, 0.0], 0.0)]
    bids = [(52,)] * 3 + [(53,), (52,), (52,)]
    diagnostic = log.returning_joins(uniform, [(("Redeal", records), bids, [])])
    assert diagnostic == dict(
        asks_by_turn=[0, 0, 0, 1], join_prior=0.5, join_search=0.125, join_visited=1
    )
    assert log.returning_joins(uniform, []) == {"asks_by_turn": [0] * 4}


def test_phase_aware_trace_retains_miserie_play_after_an_exchange():
    def game(mask, action):
        return dict(
            mask=mask,
            seed=10,
            rotation=mask,
            scores=[0] * 4,
            contract="Miserie",
            trace=[
                [1, 72, 27, 200, 7, 0, "auction", 0.5],
                [1, 12, 40, 1, 0, None, "exchange", None],
                [0, action, 4, 50, 5, 0, "play", 0.5],
            ],
        )

    board = [game(1, 10), game(2, 11)]
    assert log.contrast([board], "play")["prefix"] == [72, 12]
    assert "5 visits/card" in log.observed(board, True)
