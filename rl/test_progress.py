"""Protect the benchmark recommendation when combining separate batches."""

import json

import progress
import pytest
from evaluate import rotations


def board(seed, order=0, clock=100, card=100):
    for i, seats in enumerate(rotations(order)):
        yield (
            json.dumps(
                dict(
                    reference="live",
                    reference_mode="rust_a",
                    candidate_mode="observer_puct_v1",
                    candidate="0016384.safetensors",
                    simulations=0,
                    card_ms=card,
                    bid_ms=card * 25,
                    reference_card_ms=clock,
                    reference_bid_ms=25 * clock,
                    board=order,
                    seed=seed,
                    rotation=i,
                    mask=sum(1 << p for p in seats[:2]),
                    scores=[5 if p in seats[:2] else -5 for p in range(4)],
                    contract="Piccolo",
                )
            )
            + "\n"
        )


def test_append_separate_batches_and_split_by_clock(tmp_path):
    (tmp_path / "settings.json").write_text(
        json.dumps(dict(search="observer_puct_v1", parameters=71060, simulations=24))
    )
    (tmp_path / "training.jsonl").write_text(
        '{"games":2,"decisions":12,"seconds":0.5,"contracts":{"Redeal":1,"Troel":1}}\n'
    )
    (tmp_path / "first.jsonl").write_text("".join(board(1)))
    (tmp_path / "second.jsonl").write_text("".join(board(2)) + next(board(3)) + '{"see')
    (tmp_path / "tougher.jsonl").write_text("".join(board(1, clock=250)))
    assert [gaps for _, _, gaps, _, _ in progress.matches(tmp_path)] == [[10, 10], [10]]
    page = progress.render(tmp_path, True)
    assert 'http-equiv="refresh"' in page and "16,384 run deals" in page
    assert page.count("Against Rust · full rollouts") == 2 and "250 ms per card" in page
    assert "50.0% redeals" in page
    (tmp_path / "repeat.jsonl").write_text("".join(board(1)))
    with pytest.raises(ValueError, match="Duplicate rotation"):
        list(progress.matches(tmp_path))


def test_only_balanced_seating_can_recommend_a_challenger(tmp_path):
    (tmp_path / "settings.json").write_text('{"search":"observer_puct_v1"}')
    (tmp_path / "training.jsonl").touch()
    path = tmp_path / "match.jsonl"
    path.write_text("".join(line for i in range(60) for line in board(i)))
    page = progress.render(tmp_path)
    assert "unbalanced" in page and "Add a longer" not in page
    path.write_text(
        "".join(line for i in range(102) for line in board(i, i, 1000, 1000))
    )
    assert "Add a longer" in progress.render(tmp_path)


def test_new_dashboard_shows_ask_outcomes_and_actual_declarer_settlement():
    section = progress.auction_report(
        [
            {
                "contracts": {"Redeal": 1, "Solo": 1},
                "join_available": 2,
                "auction": {
                    "asked": 2,
                    "declined": 1,
                    "overbid": 1,
                    "Solo": 1,
                    "Solo_one": 1,
                    "Solo_played": 1,
                    "Solo_points": -75,
                },
            }
        ],
        192,
    )
    assert "0.52%" in section and "Declined alone<strong>1" in section
    assert "Outbid before joining<strong>1" in section
    assert "0 / 1" in section and "-75.0" in section


def test_dashboard_reads_bid_temperature_from_settings(tmp_path):
    settings = dict(
        search="observer_puct_v1", parameters=71060, simulations=48, bid_temperature=0.5
    )
    (tmp_path / "settings.json").write_text(json.dumps(settings))
    row = dict(
        games=1,
        decisions=4,
        seconds=0.5,
        contracts={"Redeal": 1},
        auction={},
        join_available=0,
    )
    (tmp_path / "training.jsonl").write_text(json.dumps(row) + "\n")
    page = progress.render(tmp_path)
    assert "Bid temperature 0.5" in page and "squared visits" in page
    assert "0.52%" not in page
    old = tmp_path / "earlier run"
    old.mkdir()
    (old / "settings.json").write_text("{}")
    linked = progress.render(tmp_path, related=old)
    assert "View earlier run · bid temperature 1" in linked
    assert (old / "progress.html").resolve().as_uri() in linked


def test_training_watcher_stops_refreshing_after_last_batch(tmp_path, monkeypatch):
    import sys

    settings = dict(
        search="observer_puct_v1", rounds=2, games=64, parameters=71060, simulations=48
    )
    (tmp_path / "settings.json").write_text(json.dumps(settings))

    def write_batch(n):
        with (tmp_path / "training.jsonl").open("a") as out:
            print(
                json.dumps(
                    dict(
                        games=n,
                        decisions=100,
                        contracts={"Redeal": 64},
                        seconds=n / 100,
                    )
                ),
                file=out,
            )

    write_batch(64)
    page = tmp_path / "progress.html"

    def publish(_):
        assert 'http-equiv="refresh"' in page.read_text()
        assert "64 of 128" in page.read_text()
        write_batch(128)

    monkeypatch.setattr(progress.time, "sleep", publish)
    monkeypatch.setattr(sys, "argv", ["progress.py", str(tmp_path), "--until-trained"])
    progress.main()
    assert (
        "128 of 128" in page.read_text()
        and 'http-equiv="refresh"' not in page.read_text()
    )


def test_redeal_trend_splits_reasons_and_uses_actual_contract_count():
    first = {"auction": {"declined": 2}, "contracts": {"Redeal": 5, "Troel": 5}}
    last = {
        "auction": {"Vraag alleen_points": -12, "Meegaan_points": 6},
        "contracts": {"Redeal": 1, "Vraag alleen": 2, "Vraag + meegaan": 3, "Troel": 4},
    }
    section = progress.redeal_trend([first, first, last])
    assert "First 10" in section and "Latest 10" in section
    assert "50.0%" in section and "30.0%" in section and "20.0%" in section
    assert "10.0%" in section and "-6.00" in section and "+2.00" in section
    assert "—" in section and not progress.redeal_trend([first])


def test_request_denominators_and_partial_coverage():
    rows = [
        {
            "contracts": {
                "Vraag alleen": 3,
                "Redeal": 4,
                "Vraag + meegaan": 2,
                "Troel": 10,
            },
            "auction": {
                "asked": 8,
                "joined": 3,
                "declined": 1,
                "joined_overbid": 1,
                "overbid": 1,
            },
            "join_available": 12,
        }
    ]
    sample = {
        "0": {
            "deals": 5,
            "auction": {"Troel_played": 2, "Troel_won": 1, "Troel_points": -2},
        }
    }
    page = progress.auction_report(rows, 192, sample)
    assert "3 / 8 (37.5%)" in page and "1 / 4 (25.0%)" in page
    assert "1 / 2 (sample)" in page and "-1.0 (sample)" in page
    rows[0]["auction"].update(Troel_played=10, Troel_won=4, Troel_points=14)
    page = progress.auction_report(rows, 192, sample)
    assert "4 / 10" in page and "1 / 2 (sample)" not in page
    rows[0]["auction"].update(return_offers=6, return_joined=2, return_points=-5)
    page = progress.auction_report(rows, 192, sample)
    assert "2 / 6 (33.3%)" in page and "-2.50" in page
    assert "earlier passers" in page


def test_abondance_levels_and_preference_tables_include_unpicked_bids():
    row = {
        "contracts": {"Abondance 9": 2},
        "join_available": 0,
        "bid_visits": {
            "Pass_expected": 3,
            "Abondance 10": 5,
            "Abondance 10_visits": 13,
            "Abondance 10_expected": 0.23,
        },
        "auction": {
            "Abondance 9": 2,
            "Abondance 9_played": 2,
            "Abondance 9_preferred_played": 1,
            "Abondance 9_preferred_won": 1,
            "Abondance 9_preferred_points": 15,
            "Abondance 9_exploratory_played": 1,
            "Abondance 9_exploratory_points": -15,
            "Abondance 10_favored": 1,
        },
    }
    page = " ".join(progress.auction_report([row], 192, bid_temperature=0.5).split())
    assert "Abondance (all levels)" not in page
    assert "Abondance 10</td><td>5</td><td>2.60</td> <td>1</td><td>0.23</td>" in page
    assert "Abondance 11" in page and "Abondance 12" in page
    assert "100.0%</td><td>+15.00</td><td>1</td><td>0.0%</td><td>-15.00" in page
    del row["bid_visits"]
    row["auction"] = {"Abondance": 2}
    legacy = progress.auction_report([row], 192)
    assert "Abondance (all levels)" in legacy
    assert "Predicted bid count" not in legacy and "Exploratory pick" not in legacy


def test_match_page_counts_only_complete_boards_and_checks_pairing():
    from match_dashboard import render as match_page

    games = list(map(json.loads, board(100)))
    assert "Waiting" in match_page(games[:3], 2)
    partial = match_page(games + [json.loads(next(board(101, 1)))], 2)
    assert "LIVE · 1 / 2 BOARDS" in partial and 'http-equiv="refresh"' in partial
    assert "1 / 0 / 0" in partial and "+5.00 per seat" in partial
    assert "+10.00 [unavailable]" in partial
    final = match_page(games, 1)
    assert "FINAL · 1 / 1 BOARDS" in final and 'http-equiv="refresh"' not in final
    assert ">+40</b>" in final and ">-40</b>" in final
    for change in (
        dict(mask=0),
        dict(seed=101),
        dict(reference_card_ms=200),
        dict(scores=[1] * 4),
        dict(candidate="other"),
    ):
        with pytest.raises(ValueError, match="Inconsistent"):
            match_page([*games[:3], games[3] | change], 1)


def test_practice_results_stay_out_of_ordinary_contract_statistics(tmp_path):
    settings = dict(
        search="observer_puct_v1", parameters=71060, simulations=48, bid_temperature=0.5
    )
    (tmp_path / "settings.json").write_text(json.dumps(settings))
    row = dict(
        games=1,
        decisions=4,
        seconds=0.5,
        contracts={"Redeal": 1},
        auction={},
        join_available=0,
        practice={
            "starts": 2,
            "revisits": 1,
            "examples": 19,
            "Abondance 9_played": 2,
            "Abondance 9_points": 0,
            "Abondance 9_won": 1,
            "Abondance 9_revisits": 1,
            "Abondance 9_visits": 47,
        },
    )
    (tmp_path / "training.jsonl").write_text(json.dumps(row) + "\n")
    page = progress.render(tmp_path)
    assert "100.0% redeals" in page and "2 contract starts" in page
    assert (
        "1 (50.0%)" in page
        and "47.0</td>" in page
        and "384 opening search trials" in page
    )
    assert "Abondance 9" not in page.split("<h2>Contracts played</h2>")[1]


def test_pool_only_whole_boards_from_compatible_batches(tmp_path):
    def records(seed, start):
        return [
            json.loads(row)
            | dict(
                started=start,
                first_seed=seed,
                workers=4,
                bid_simulations=0,
                planned_boards=102,
                build={"native": "abc"},
            )
            for row in board(seed, 0, 1000, 1000)
        ]

    def write(name, games):
        (tmp_path / name).write_text("".join(json.dumps(g) + "\n" for g in games))

    first = records(8, 1)
    write("a.jsonl", first[:2])
    write("b.jsonl", records(8, 2)[2:])
    with pytest.raises(ValueError, match="Inconsistent run"):
        list(progress.matches(tmp_path))
    write("b.jsonl", records(11, 2))
    write("a.jsonl", first)
    assert [gaps for _, _, gaps, _, _ in progress.matches(tmp_path)] == [[10, 10]]
    for change in (
        dict(started=2),
        dict(board=6),
        dict(first_seed=3),
        dict(planned_boards=101),
        dict(bid_simulations=4),
    ):
        write("a.jsonl", [*first[:3], first[-1] | change])
        with pytest.raises(ValueError, match="Inconsistent run"):
            list(progress.matches(tmp_path))
