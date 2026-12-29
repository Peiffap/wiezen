"""Saved versions and live estimates on synthetic, isolated tables."""

from datetime import datetime

import pytest
from test_review_runs import queue as queue
from test_review_storage import redeal

import practice_review as review
import scoreboard
import strategy


def test_pick_one_immutable_position_and_preserve_estimate_origins(queue, monkeypatch):
    path, launches, calls = queue
    review.save(path, "a", redeal())
    review.save(path, "b", redeal())
    first = review.request_position(path, "a", 1, 0, bid_seconds=5)
    review._worker(path)
    original = review.selected(path, "a")
    source = original["provenance"][1, 0, False]
    assert source["run"] == first and source["seconds"] == 5
    assert source["scope"] == "position" and source["build"] == "engine-A"
    assert datetime.fromisoformat(source["generated_utc"]).tzinfo
    everyone = review.request_review(path, "a", 5, 2, scope="everyone")
    review._worker(path)
    later = review.request_position(
        path, "a", 1, 0, bid_seconds=7, model="ordered_outer_v2"
    )
    other = review.request_position(path, "b", 1, 0, bid_seconds=7)
    review._worker(path)
    pending = review.request_position(path, "a", 2, 0, bid_seconds=8)
    before = path.read_bytes(), len(launches), len(calls)
    monkeypatch.setattr(strategy, "_rust_core", None)
    monkeypatch.setattr(review, "decisions", lambda *_: pytest.fail("replayed"))

    def select(pair=None):
        return review.selected(
            path, "a", everyone, include_positions=False, position_runs=pair
        )

    base = select()
    assert base["provenance"][1, 0, False] == source
    assert base["positions"][1, 0]["published"] is None
    assert base["game"]["others"][1][0]["actual"] == 5
    latest = select({(1, 0): later})
    assert latest["provenance"][1, 0, True]["model"] == "ordered_outer_v2"
    assert latest["game"]["others"][1][0]["fixed"]["actual"] == 7
    prior = select({(1, 0): first})
    assert prior["positions"][1, 0]["published"]["run"] == first
    assert prior["game"]["others"] == base["game"]["others"]
    assert review.selected(path, "a")["positions"][1, 0]["published"]["run"] == later
    for pair in (
        {(1, 0): other},
        {(2, 0): first},
        {(2, 0): pending},
        {(1, 0): everyone},
        {(1, 0): True},
    ):
        with pytest.raises(ValueError):
            select(pair)
    assert before == (path.read_bytes(), len(launches), len(calls))


def test_assist_advice_uses_recorded_turns_and_never_guesses_old_settings(
    tmp_path, monkeypatch
):
    path = tmp_path / "test.db"
    row = dict(action="Vraag", expected_score=1.5, samples=6)
    game = dict(
        redeal(),
        source="manual",
        contract="Vraag alleen",
        records=[(0, "H2"), (1, "C2"), (2, "D2"), (3, "S2")],
        auction_log=[
            dict(phase="auction", bid_index=0, advice=[row]),
            dict(
                phase="ask_alone",
                bid_index=4,
                advice=[dict(row, action="Vraag alleen")],
                model="rust_a",
                generated_utc="2026-03-01T10:00:00+00:00",
                settings={"seconds": 5},
            ),
            dict(phase="auction", bid_index=1, advice=[row]),
        ],
        decision_log=[
            dict(
                trick_number=1,
                chosen_card="H2",
                recommendations=[dict(card="H2", expected_score=1)],
            )
        ],
    )
    game["bids"][0] = (0, "Vraag", "S")
    review.save(path, "game", game)
    monkeypatch.setattr(strategy, "_rust_core", None)
    live = review.selected(path, "game")["at_play"]
    assert set(live) == {(0, 0), (0, 1), (0, 2)}
    assert live[0, 0]["model"] is live[0, 0]["generated_utc"] is None
    assert live[0, 0]["settings"] == {}
    assert (
        live[0, 1]["chosen"] == "Vraag alleen"
        and live[0, 1]["settings"]["seconds"] == 5
    )
    assert live[0, 2]["options"][0]["name"] == "H2"
    assert live[0, 2]["options"][0]["samples"] is None


def test_play_captures_only_saved_estimates_and_exact_build(queue, monkeypatch):
    path, launches, calls = queue
    monkeypatch.setattr(review, "HISTORY", path)
    board = scoreboard.Board("practice", setup={"checkpoints": [None, "net-123", None]})
    bot = dict(
        seat=1,
        phase="auction",
        index=1,
        engine="rust_a",
        policy="paired_screen_v2",
        chosen="Pass",
        bid_ms=1000,
        card_ms=250,
        generated_ms=1000,
        rows=[dict(action="Pass", expected_score=1.5, samples=6)],
    )
    game = dict(
        redeal(),
        bot_decisions=[
            bot,
            dict(
                bot,
                seat=2,
                index=2,
                engine="neural",
                policy="observer_puct_v1",
                rows=None,
                expected_score=-0.5,
            ),
        ],
        at_play=[
            dict(
                actor=0,
                phase="auction",
                index=0,
                model="rust_a",
                settings={"seconds": 8},
                options=[dict(name="Pass", ev=1)],
            )
        ],
    )
    review.archive_play("a", game, board, [])
    monkeypatch.setattr(
        review, "engine_build", lambda: pytest.fail("used current build")
    )
    snap = review.selected(path, "a")
    live = snap["at_play"]
    assert set(live) == {(0, 0), (1, 0), (2, 0)}
    assert live[0, 0]["chosen"] == "Pass"
    assert live[1, 0]["settings"]["build"] == "engine-A"
    assert live[1, 0]["settings"]["seconds"] == 1
    assert live[1, 0]["generated_utc"] == "1970-01-01T00:00:01+00:00"
    assert live[2, 0]["settings"]["checkpoint"] == "net-123"
    assert live[2, 0]["options"] == [] and live[2, 0]["positive_probability"] is None
    assert not calls and not launches and not snap["runs"]


def test_saved_generation_is_unknown_even_after_reuse(queue):
    import review_store

    path, _, _ = queue
    review.save(path, "x", redeal())
    run = review.request_position(path, "x", 0, 0, bid_seconds=5)
    review._worker(path)
    with review_store.write(path) as db:
        db.execute(
            """UPDATE review_estimates SET result=json_remove(result,'$.generated_utc') WHERE run=?""",
            (run,),
        )
        db.execute(
            "UPDATE review_runs SET completed_utc='2025-01-02T03:04:05+00:00' WHERE run=?",
            (run,),
        )
    later = review.request_review(path, "x", 5, 3)
    review._worker(path)
    result = review.selected(path, "x", later, include_positions=False)
    producer = result["provenance"][0, 0, False]
    assert producer["run"] == run and producer["generated_utc"] is None
    assert producer["completed_utc"] == "2025-01-02T03:04:05+00:00"
    assert result["runs"][0]["completed_utc"] != producer["completed_utc"]


def test_partial_or_cancelled_advice_cannot_break_an_old_archive(tmp_path, monkeypatch):
    example = dict(action="Pass", expected_score=2, samples=6)
    old = dict(
        redeal(),
        source="manual",
        auction_log=[
            None,
            {},
            dict(phase="auction", bid_index=0, advice=[None, example]),
            dict(
                phase="auction",
                bid_index=0,
                advice=[dict(action="Pass", expected_value=5)],
            ),
            dict(phase="auction", bid_index=0, advice=[example], cancelled=True),
        ],
        decision_log=[dict(trick_number=3, chosen_card=[])],
    )
    path = tmp_path / "old.db"
    review.save(path, "x", old)
    monkeypatch.setattr(strategy, "_rust_core", None)
    before = path.read_bytes()
    snapshot = review.selected(path, "x")
    assert snapshot["at_play"] == {}
    assert snapshot["game"]["auction_log"] == old["auction_log"]
    assert path.read_bytes() == before


def test_bot_unjoined_choice_occupies_its_own_turn_before_cards(tmp_path, monkeypatch):
    import practice_coach as coach

    path = tmp_path / "play.db"
    data = dict(
        phase="Done",
        hand=[],
        dealer=3,
        turned="S2",
        scores=[3, -9, 3, 3],
        contract="Vraag alleen",
        records=[(0, "H2"), (1, "C2")],
        remaining={0: [], 1: [], 2: [], 3: []},
        bids=[(p, "Pass", None) for p in range(4)],
    )
    data["bids"][1] = (1, "Vraag", "S")
    data["bot_decisions"] = [
        dict(
            seat=1,
            phase=phase,
            index=i,
            chosen=chosen,
            expected_score=-2,
            engine="rust_a",
        )
        for phase, i, chosen in [
            ("auction", 1, "Vraag"),
            ("ask_alone", 4, "Vraag alleen"),
            ("play", 1, "C2"),
        ]
    ]
    review.save(path, "x", data)
    snapshot = review.selected(path, "x")
    records = snapshot["at_play"]
    assert [records[1, i]["chosen"] for i in range(3)] == [
        "Vraag",
        "Vraag alleen",
        "C2",
    ]

    index = snapshot["index"]
    assert index.response == (1, 1)
    assert index.cards == [(0, 1), (1, 2)]
    assert index.clock(1, 1) == "bid_seconds" and index.clock(1, 2) == "move_seconds"
    for fixed, run in [(False, 13), (True, 16)]:
        snapshot["provenance"][1, 2, fixed] = dict(run=run)
    snapshot["positions"][1, 2] = dict(saved=[dict(run=16, move_seconds=7)])
    game = snapshot["game"]
    game["others"] = {1: [{}, {}, dict(actual=1, fixed=dict(actual=2))]}
    payload = coach.replay(game, [], index=index, read_only=True)
    saved = coach._sources(payload, snapshot)
    card = payload["events"][-2]
    assert card["live"]["chosen"] == "C2"
    assert card["analysis_origin"]["run"] == 13 and card["fixed_origin"]["run"] == 16
    assert saved[16][0] == (1, 2) and "7s" in saved[16][1]

    monkeypatch.setattr(strategy, "_rust_core", None)
    offline = review.selected(path, "x")
    assert offline["at_play"] == records
    assert offline["index"].cards == index.cards


@pytest.mark.parametrize("label", ["Alleen", "Vraag", "Vraag alleen (S)"])
def test_archived_alias_uses_one_response_slot_for_replay_and_export(
    tmp_path, monkeypatch, label
):
    import game_review
    import practice_coach as coach

    path = tmp_path / "old.db"
    game = dict(
        redeal(),
        contract=label,
        side=[0],
        trump="S",
        source="manual",
        bids=[(0, "Vraag", None)],
        records=[(0, "H2")],
        at_play=[
            dict(phase="ask_alone", index=1, chosen="Vraag alleen", expected_score=2),
            dict(phase="ask_alone", index=1, chosen="Redeal", expected_score=9),
        ],
    )
    game.pop("remaining")
    game["hand"].remove("H2")
    review.save(path, "old", game)
    before = path.read_bytes()
    snap = review.selected(path, "old")
    index = snap["index"]
    assert index.response == (0, 1) and index.cards == [(0, 2)]
    assert index.clock(0, 1) == "bid_seconds" and index.clock(0, 2) == "move_seconds"
    assert snap["at_play"][0, 1]["expected_score"] == 2
    assert review.cards(path)["old"]["total"] == index.personal == 3
    payload = coach.replay(snap["game"], [], index=index)
    assert [event["action"] for event in payload["events"][:-1]] == [
        "Vraag",
        "Vraag alleen",
        "H2",
    ]
    assert payload["contract"] == label
    monkeypatch.setattr(strategy, "_rust_core", None)
    offline = review.selected(path, "old")
    assert offline["index"] == index
    assert offline["at_play"] == snap["at_play"]
    raw = [dict(rows=[], seed=i) for i in range(3)]
    monkeypatch.setattr(
        review, "unjoined_asker", lambda *_: pytest.fail("Scanned bids again")
    )
    report = game_review.personal_report(game, {}, raw, index)
    assert [(b["phase"], b["bid_index"]) for b in report["posthoc_auction"]] == [
        ("auction", 0),
        ("ask_alone", 1),
    ]
    (play,) = report["posthoc_analysis"]
    assert (play["record_index"], play["chosen_card"], play["seed"]) == (0, "H2", 2)
    assert path.read_bytes() == before


def test_matching_many_saved_views_never_rescans_the_auction(queue, monkeypatch):
    path, _, _ = queue
    review.save(
        path,
        "x",
        dict(
            phase="Done",
            contract="Redeal",
            bids=[(p, "Pass", None) for p in range(4)],
            records=[],
            remaining={},
        ),
    )
    snap = review.selected(path, "x")
    old = dict(
        review._settings(5, 3),
        scope="everyone",
        views=[(seat, 0, fixed) for seat in range(4) for fixed in (0, 1)],
    )
    snap["coverage"] = dict.fromkeys(range(12), old)
    monkeypatch.setattr(
        review, "unjoined_asker", lambda *_: pytest.fail("Scanned bids again")
    )
    assert review.matching_positions(snap, 5, 1) == {(p, 0) for p in range(4)}
    assert not review.matching_positions(snap, 6, 3)
