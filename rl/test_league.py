import json

import pytest
from league import ANCHOR, collect, fit, render
from test_progress import board


def test_partial_schedule_stays_live_and_contributes_only_finished_boards(tmp_path):
    from match_dashboard import render as dashboard

    games = [
        dict(json.loads(row), planned_boards=102, candidate_hash="abcdef")
        for row in board(10)
    ]
    path = tmp_path / "games.jsonl"
    path.write_text("".join(json.dumps(g) + "\n" for g in games))
    with pytest.raises(ValueError, match="planned match length"):
        dashboard(games, 1)
    assert "LIVE" in dashboard(games, 102)
    assert len(collect([path])[0][0][-1]) == 1


def test_fit_uses_paths_to_anchor_and_excludes_disconnected_ratings():
    a, b, c, d = [("observer_puct_v1", letter, 100, 2500) for letter in "abcd"]
    matches = [
        (None, a, ANCHOR, [1, 1, -1, 0] * 8),
        (None, b, a, [1] * 10),
        (None, c, d, [1] * 42),
    ]
    result = fit(matches)
    assert set(result) == {a, b, ANCHOR}
    assert result[b][0] > result[a][0] > result[ANCHOR][0] == 1500
    assert 0 < result[a][1] < result[b][1]
    flipped = fit([(None, x, y, [-v for v in z]) for _, x, y, z in matches])
    assert flipped[a][0] == pytest.approx(3000 - result[a][0])


def test_frozen_hash_and_clock_identify_opponent_and_no_duplicate_deals(tmp_path):
    path = tmp_path / "games.jsonl"

    def write(clock):
        path.write_text(
            "".join(
                json.dumps(json.loads(line) | dict(candidate_hash="abcdef")) + "\n"
                for line in board(10, clock=clock)
            )
        )

    write(100)
    assert "abcdef" in render([path])
    with pytest.raises(ValueError, match="Repeated matchup"):
        collect([path, path])
    write(50)
    assert "Unlinked" in render([path])
    rows = path.read_text().splitlines()
    path.write_text("\n".join(rows[:3]) + "\n")
    assert collect([path]) == ([], {})


def test_calibration_keeps_missed_wins_and_false_positives_separate():
    from calibration import summarize

    r = summarize([(-4, 3), (5, -1), (7, 2)])
    assert r["missed"] == r["false_positive"] == 1 and r["wins"] == 2


def test_league_keeps_auction_versions_separate_within_and_across_matches(tmp_path):
    old, new = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    games = [json.loads(line) | dict(candidate_hash="abcdef") for line in board(1)]
    old.write_text("".join(json.dumps(g) + "\n" for g in games))
    for g in games:
        g.update(seed=2, auction_rules="clockwise_reopen_v1")
    new.write_text("".join(json.dumps(g) + "\n" for g in games))
    with pytest.raises(ValueError, match="Different auction rules"):
        collect([old, new])
    games[-1].pop("auction_rules")
    new.write_text("".join(json.dumps(g) + "\n" for g in games))
    with pytest.raises(ValueError, match="Inconsistent paired match at game 4"):
        collect([new])


def test_direct_intervals_resample_whole_boards_only(tmp_path):
    path = tmp_path / "games.jsonl"
    with path.open("w") as out:
        for i in range(3):
            for line in board(5 + i, i):
                g = json.loads(line)
                if i == 2 and g["rotation"] == 3:
                    break
                if i == 1:
                    g["scores"] = [-v for v in g["scores"]]
                print(json.dumps(g | dict(candidate_hash="abcdef")), file=out)
    page = render([path])
    assert "ΔElo" in page and "2 paired boards" in page
    assert "+0.00 [-10.00, +10.00]" in page
    assert "+0.00 [-279.59, +279.59]" in page


def test_display_names_cover_engines_and_identify_frozen_weights(tmp_path):
    from evaluate import ENGINES
    from player_names import LABELS, player_name

    assert {"policy_only", *ENGINES.values()} <= LABELS.keys()
    assert len(set(LABELS.values())) == len(LABELS)
    weights = tmp_path / "0000032.safetensors"
    (tmp_path / "settings.json").write_text('{"previous_deals": 2100000}')
    assert (
        player_name("observer_puct_v1", weights)
        == "Network-guided search · 2,100,032 deals"
    )
    path = tmp_path / "games.jsonl"
    path.write_text(
        "".join(
            json.dumps(
                json.loads(line)
                | dict(candidate=str(weights), candidate_hash="aaaabbbbcccc")
            )
            + "\n"
            for line in board(1)
        )
    )
    page = render([path])
    assert "Network-guided search · 2,100,032 deals · aaaabbbb" in page
    assert "Rust · full rollouts" in page


@pytest.mark.parametrize(
    "mode,live",
    [
        ("incumbent_v1", True),
        ("incumbent_v2", True),
        ("paired_v1", False),
        ("adaptive_v2", False),
    ],
)
def test_retired_players_still_render_from_archived_matches(tmp_path, mode, live):
    from match_dashboard import render as dashboard
    from player_names import LABELS

    games = [json.loads(row) for row in board(1)]
    for game in games:
        game.update(candidate_mode=mode, screen=[{"decisions": 1, "capped": 3}] * 4)
        if live:
            game["candidate"] = "live"
        else:
            game["candidate_hash"] = "abcdef"
    path = tmp_path / "games.jsonl"
    path.write_text("".join(json.dumps(g) + "\n" for g in games))
    assert LABELS[mode] in render([path])
    assert LABELS[mode] in dashboard(games, 1)
