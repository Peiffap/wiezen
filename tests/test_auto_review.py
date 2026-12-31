"""Public practice advice, postgame worlds, and the durable review queue."""

import os
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import practice_coach as coach
import practice_review as review
import rules
import strategy


def solo():
    return dict(
        players=["You", "Left", "Across", "Right"],
        game_no=71,
        dealer=3,
        turned_card="S2",
        contract="Solo",
        declarer=0,
        partner=None,
        trump=None,
        hand=strategy.DECK[:13],
        bids=[dict(seat=p, action="Pass" if p else "Solo") for p in range(4)],
        played_records=[
            (p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)
        ],
        score_changes=[75, -25, -25, -25],
    )


def exchanged():
    hands = {p: [s + r for r in rules.RANKS] for p, s in enumerate(rules.SUITS)}
    hands[0][0], hands[3][0] = hands[3][0], hands[0][0]
    return dict(
        phase="Done",
        hand=hands[0][1:],
        dealer=3,
        turned="S2",
        contract="Miserie",
        side=[3],
        trump=None,
        declaration=None,
        exchange=("H2", 0),
        refused=[],
        bids=[(p % 4, "Miserie" if p == 3 else "Pass", None) for p in range(7)],
        records=[(0, "S2"), (1, "C2"), (2, "D2"), (3, "S3")],
        remaining={
            p: [c for c in cards if c not in {"S2", "C2", "D2", "S3"}]
            for p, cards in hands.items()
        },
        scores=[7, 7, 7, -21],
    )


@pytest.mark.skipif(strategy._rust_core is None, reason="Native postgame review")
def test_winning_run_keeps_physical_cards_in_replay_and_search():
    game = dict(
        phase="Play",
        actor=0,
        hand="C10 CJ CQ CK H2 H4 H6 S4 S8 D2 D5 DJ".split(),
        dealer=0,
        turned="S4",
        contract="Vraag + meegaan",
        side=[2, 3],
        trump="S",
        declaration=None,
        exchange=None,
        refused=[],
        bids=[
            (s, a, None)
            for s, a in zip(
                (1, 2, 3, 0, 1),
                ("Pass", "Vraag", "Meegaan", "Pass", "Pass"),
                strict=True,
            )
        ],
        records=[(1, "C2"), (2, "C3"), (3, "CA"), (0, "C4"), (3, "C9")],
    )
    pending = review.live_turn(game)
    assert len(pending.groups) == 4
    assert all(card == rep for card, rep in pending.groups)
    rows = strategy.recommend(
        **pending.inputs,
        seed=571,
        samples=1,
        time_budget_seconds=0.25,
        exhaust_candidates=True,
    )
    assert {row["card"] for row in rows} == {"C10", "CJ", "CQ", "CK"}
    assert all(row["card"] == row["representative"] for row in rows)
    assert len({row["evaluated_samples"] for row in rows}) == 1
    assert rows[0]["evaluated_samples"] > 0


def test_public_live_turn_has_no_fixed_or_future_information(monkeypatch):
    game = exchanged()
    live = dict(
        game,
        phase="Auction",
        actor=0,
        bids=[],
        records=[],
        hand=solo()["hand"],
        exchange=None,
    )
    opening = review.live_turn(live)
    assert opening.chosen is None and not opening.inputs["bids"]
    assert opening.inputs["hand"] == sorted(solo()["hand"])
    assert "fixed_hands" not in opening.inputs
    alone = review.live_turn(
        dict(
            live,
            phase="Alone",
            contract="Vraag alleen",
            bids=[(p, "Pass" if p else "Vraag", None) for p in range(4)],
        )
    )
    assert alone.chosen is None and alone.inputs["phase"] == "ask_alone"
    play = review.live_turn(
        dict(game, phase="Play", actor=0, records=[], hand=[*game["hand"], "S2"])
    )
    assert play.inputs == list(review.decisions(game))[-1].inputs
    assert play.chosen is None and not play.inputs["played_records"]
    assert "fixed_hands" not in play.inputs
    with pytest.raises(ValueError):
        review.live_turn(dict(live, actor=1))
    calls = []

    def bid(**kw):
        calls.append(kw)
        return [
            {
                "action": "Pass",
                "expected_score": 2.5,
                "positive_probability": 0.75,
                "standard_error": 0.12,
                "elapsed_ms": 480,
                "tree_visits": 18,
                "samples": 9,
            }
        ]

    def card(**kw):
        calls.append(kw)
        return [
            {
                "card": "S2",
                "expected_score": 4,
                "positive_probability": 0.6,
                "samples": 8,
            }
        ]

    monkeypatch.setattr(strategy, "auction_tree_advice", bid)
    monkeypatch.setattr(strategy, "recommend", card)
    forecast = review.search(opening, bid_seconds=0.5)[0]
    assert forecast["ev"] == 2.5
    assert forecast["positive_probability"] == forecast["positive"] == 0.75
    assert forecast["standard_error"] == 0.12
    assert forecast["elapsed_ms"] == 480
    assert forecast["tree_visits"] == 18
    assert review.search(play, card_seconds=0.1)[0]["positive"] == 0.6
    assert calls[0]["time_budget"] == 0.5 and calls[1]["time_budget_seconds"] == 0.1
    assert calls[1]["samples"] == 1
    assert not calls[1].get("exhaust_candidates")
    review.search(list(review.decisions(game))[-1])
    assert not calls[2].get("exhaust_candidates")


def test_manual_private_results_and_fixed_results_are_separate(tmp_path, monkeypatch):
    path = tmp_path / "reviews.db"
    game = review.manual_view(solo())
    assert game["hand"] == [] and game["source"] == "manual"
    assert game["players"] == solo()["players"]
    review.save(path, "manual", game)
    calls = []

    def search(turn, seed, seconds):
        fixed = turn.inputs.get("fixed_hands")
        calls.append((turn.actor, turn.label, bool(fixed)))
        if fixed:
            assert fixed[0] == strategy.codec.mask(turn.inputs["hand"])
            assert (
                sum(len(strategy.codec.labels(h)) for h in fixed.values())
                + len(turn.inputs.get("played", []))
                == 52
            )
        field = "card" if turn.card else "action"
        option = dict(
            expected_score=1, positive_probability=0.5, samples=10, confirmed=None
        )
        option[field] = turn.chosen
        if (fixed or turn.actor) and not turn.forced:
            return [dict(option, expected_score=3, **{field: "Other"}), option]
        return [option]

    monkeypatch.setattr(review, "_evaluate", search)
    review.review_deal(path, "manual")
    review.review_deal(path, "manual")
    snapshot = review.selected(path, "manual")
    game, rows = snapshot["game"], snapshot["results"]
    assert not list(review._updates(game, 0, rows))
    assert len(rows) == 14 and len(calls) == 4 * 2 * len(rows)
    for seat_rows in [rows, *game["others"].values()]:
        for i, row in enumerate(seat_rows):
            assert row["seconds"] == row["fixed"]["seconds"] == (30 if i == 0 else 10)
    assert coach.replay(game, rows)["complete"]
    assert not coach.replay(dict(game, others={}), rows)["complete"]
    assert set(game["others"]) == {1, 2, 3}
    for seat, other in game["others"].items():
        assert len(other) == len(rows)
        assert not any(row["flag"] or "repeat" in row for row in other)
        assert other[0]["gap"] == 2 and other[0]["seconds"] == review.BID_SECONDS
        assert other[-1]["forced"] and other[-1]["seconds"] == review.CARD_SECONDS
    assert rows[-1]["forced"] and rows[-1]["options"][0]["positive"] == 0.5
    assert rows[0]["gap"] == 0 and rows[0]["fixed"]["gap"] == 2
    assert not any(row["flag"] or row["fixed"]["flag"] for row in rows)


def test_partial_manual_log_reconstructs_only_public_cards():
    record = solo()
    record.update(
        played_records=record["played_records"][:4],
        contract="Miserie op tafel",
        bids=[
            dict(seat=p, action="Pass" if p else "Miserie op tafel") for p in range(4)
        ],
        open_hands={"0": record["hand"]},
        score_changes=[-42, 14, 14, 14],
    )
    game = review.manual_view(record)
    assert not review.fixed_available(game)
    _, lead = review.decisions(game)
    assert lead.inputs["open_hands"][0] == sorted(record["hand"])


def test_exchange_reversed_only_for_bidding_and_resume_skips_saved_work(
    tmp_path, monkeypatch
):
    path = tmp_path / "local.db"
    review.save(path, "practice", exchanged())
    seen = []

    def simulate(turn):
        hands = turn.inputs.get("fixed_hands")
        seen.append((turn.label, bool(hands)))
        if hands:
            hands = {p: sorted(strategy.codec.labels(h)) for p, h in hands.items()}
            if turn.card and turn.actor:
                assert "S2" in turn.inputs["played"]
                assert all("S2" not in hand for hand in hands.values())
            else:
                assert "S2" in hands[((0 if turn.card else 3) - turn.actor) % 4]
            assert "H2" in hands[((3 if turn.card else 0) - turn.actor) % 4]
            assert hands[0] == turn.inputs["hand"]
            if len(seen) == 2:
                raise RuntimeError("interrupted")
        return {"actual": len(seen)}

    monkeypatch.setattr(review, "review", simulate)
    with pytest.raises(RuntimeError, match="interrupted"):
        review.review_deal(path, "practice")
    snapshot = review.selected(path, "practice")
    game, saved = snapshot["game"], snapshot["results"]
    assert game["source"] == "practice"
    assert saved == [{"actual": 1}] and list(review._updates(game, 0, saved))
    review.review_deal(path, "practice")
    snapshot = review.selected(path, "practice")
    game, saved = snapshot["game"], snapshot["results"]
    assert not list(review._updates(game, 0, saved)) and saved[0]["actual"] == 1
    assert seen.count(("Bid 1", False)) == 1


@pytest.fixture
def local_worker(tmp_path, monkeypatch):
    """Drive the worker synchronously while keeping the real PID claim checks."""
    monkeypatch.setattr(review, "engine_build", lambda: "test")
    launches = []

    def spawn(*args, **kwargs):
        launches.append(kwargs["env"]["RAYON_NUM_THREADS"])
        return SimpleNamespace(pid=os.getpid(), wait=lambda: None)

    monkeypatch.setattr(review.subprocess, "Popen", spawn)
    return tmp_path / "reviews.db", launches


def test_queue_takes_new_deals_during_review_and_retries_only_errors(
    local_worker, monkeypatch
):
    path, launches = local_worker
    calls = []

    def run(db, key):
        calls.append(key)
        if key == "first":
            review.enqueue(db, "second", exchanged())
            assert review.status(db) == {"first": "running", "second": "queued"}
            raise RuntimeError("bad first game")

    monkeypatch.setattr(review, "review_deal", run)
    review.enqueue(path, "first", exchanged())
    review.enqueue(path, "first", exchanged())
    review._worker(path)
    assert launches == ["1"] and calls == ["first", "second"]
    assert review.status(path)["first"].startswith("error: RuntimeError")
    review.enqueue(path, "second", exchanged())
    assert len(launches) == 1 and len(review.cards(path)) == 2
    monkeypatch.setattr(review, "review_deal", lambda _, key: calls.append(key))
    review.resume(path, ["first"])
    review._worker(path)
    assert calls == ["first", "second", "first"]
    assert review.status(path) == {"first": "done", "second": "done"}


def test_resume_recovers_orphaned_job_and_preserves_old_archive(tmp_path, monkeypatch):
    path = tmp_path / "archive.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE deals (id TEXT PRIMARY KEY, game TEXT, results TEXT)")
        db.execute("""INSERT INTO deals VALUES ('old','{}','[{"actual":5}]')""")
    assert review.status(path) == {}
    snap = review.selected(path, "old")
    assert snap["game"] == {"source": "practice"} and snap["results"] == [{"actual": 5}]
    monkeypatch.setattr(
        review.subprocess,
        "Popen",
        lambda *a, **k: SimpleNamespace(pid=1234, wait=lambda: None),
    )
    review.resume(path, ["old"])

    def missing(pid, signal):
        assert pid == 1234
        raise ProcessLookupError

    monkeypatch.setattr(review.os, "kill", missing)
    monkeypatch.setattr(
        review.subprocess,
        "Popen",
        lambda *a, **k: SimpleNamespace(pid=os.getpid(), wait=lambda: None),
    )
    review.resume(path, [])
    monkeypatch.setattr(review, "review_deal", lambda *_: None)
    review._worker(path)
    assert review.status(path) == {"old": "done"}
    assert review.selected(path, "old")["results"] == [{"actual": 5}]


@pytest.mark.skipif(strategy._rust_core is None, reason="Native postgame review")
def test_native_forced_card_uses_personal_points_in_both_estimates(monkeypatch):
    game = review.manual_view(solo())
    turns = list(review.decisions(game))
    final = turns[-1]
    assert final.forced and final.chosen == "HA"
    monkeypatch.setattr(review, "CARD_SECONDS", 0.5)
    for turn in (final, review._fixed_turn(game, final)):
        result = review.review(turn)
        assert result["forced"] and result["actual"] == 75
        assert result["rows"][0]["positive_probability"] == 1
        assert result["rows"][0]["samples"] == 0
        assert result["rows"][0]["standard_error"] == 0

    # A hindsight bid cannot silently use a sampled deal if the supplied
    # hand contradicts the dealer's turned spade.
    opening = review._fixed_turn(game, turns[0])
    fixed = opening.inputs["fixed_hands"]
    fixed[1], fixed[3] = fixed[3], fixed[1]
    with pytest.raises(ValueError, match="fixed_hands"):
        review.search(opening, bid_seconds=0.5)


def test_opponent_turn_uses_public_exposure_and_clockwise_prefix():
    game = exchanged()
    game.update(
        contract="Miserie op tafel",
        side=[0],
        exchange=None,
        open={},
        bids=[(p, "Miserie op tafel" if p == 0 else "Pass", None) for p in range(4)],
        hand=strategy.DECK[1:13],
        records=[(0, "H2"), (1, "C2"), (2, "D2"), (3, "S2")],
        remaining={p: strategy.DECK[p * 13 + 1 : (p + 1) * 13] for p in range(4)},
    )
    bid, turn = review.decisions(game, 2)
    assert bid.actor == turn.actor == 2
    assert "open_hands" not in bid.inputs and "fixed_hands" not in bid.inputs
    assert bid.inputs["dealer"] == 1
    assert [b["seat"] for b in bid.inputs["bids"]] == [2, 3]
    assert turn.inputs["declarer"] == 2 and turn.inputs["leader"] == 2
    assert turn.inputs["played_records"] == [(2, "H2"), (3, "C2")]
    assert turn.inputs["hand"] == sorted(strategy.DECK[26:39])
    assert turn.inputs["open_hands"] == {2: sorted(game["hand"])}
    assert "fixed_hands" not in turn.inputs
    game.pop("remaining")
    with pytest.raises(ValueError, match="complete deal"):
        list(review.decisions(game, 1))


def test_worker_start_failure_preserves_deal(tmp_path, monkeypatch):
    monkeypatch.setattr(review, "engine_build", lambda: "test")

    def fail(*args, **kwargs):
        raise OSError("worker unavailable")

    monkeypatch.setattr(review.subprocess, "Popen", fail)
    path = tmp_path / "reviews.db"
    review.enqueue(path, "practice", exchanged())
    assert review.status(path) == {"practice": "error: worker unavailable"}
    assert review.selected(path, "practice")["game"]["contract"] == "Miserie"


def test_two_exposed_opponents_identify_last_hand_only_for_hindsight(
    monkeypatch, review_report
):
    record = solo()
    hands = [list(strategy.DECK[p * 13 : p * 13 + 13]) for p in range(4)]
    hands[0][1], hands[1][0] = hands[1][0], hands[0][1]
    hands[1][2], hands[2][1] = hands[2][1], hands[1][2]
    record.update(
        hand=hands[0],
        score_changes=[28, -28, -28, 28],
        contract="Miserie op tafel",
        declarer=1,
        miserie_players=[1, 2],
        bids=[
            dict(seat=p, action="Miserie op tafel" if p in (1, 2) else "Pass")
            for p in (0, 1, 2, 3, 0)
        ],
        played_records=[
            (0, "H2"),
            (1, "H3"),
            (2, "D2"),
            (3, "S2"),
            (1, "C3"),
            (2, "C4"),
            (3, "S3"),
            (0, "C2"),
        ],
        open_hands={p: hands[p] for p in (1, 2)},
    )
    game = review.manual_view(record)
    assert review.fixed_available(game)
    assert set(game["remaining"][3]) == set(strategy.DECK[41:])
    opening, _, lead, _ = review.decisions(game)
    assert "fixed_hands" not in opening.inputs
    assert "open_hands" not in opening.inputs
    assert set(lead.inputs["open_hands"]) == {1, 2}
    assert review._fixed_turn(game, opening).inputs["fixed_hands"][
        3
    ] == strategy.codec.mask(strategy.DECK[39:])

    calls = []

    def observe(**kwargs):
        calls.append(kwargs)
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    monkeypatch.setattr(strategy, "auction_tree_advice", lambda **kw: [])
    review_report(record)
    assert len(calls) == 4
    for turn, private, fixed in zip(
        [turn for turn in review.decisions(game) if turn.card],
        calls[::2],
        calls[1::2],
        strict=True,
    ):
        assert "fixed_hands" not in private
        assert turn.inputs["hand"] == private["hand"]
        assert turn.inputs["open_hands"] == private["open_hands"]
        assert turn.inputs["played_records"] == private["played_records"]
        assert (
            review._fixed_turn(game, turn).inputs["fixed_hands"] == fixed["fixed_hands"]
        )


@pytest.mark.skipif(strategy._rust_core is None, reason="Native postgame review")
@pytest.mark.parametrize("fixed", [False, True])
def test_piccolo_review_shares_one_search_for_consecutive_private_clubs(fixed):
    hand = "C2 C4 C5 C6 C7 C8 H2 H4 H6 D4 D6 S4 S6".split()
    other = sorted(set(strategy.DECK) - set(hand))
    # Distribute the four aces evenly to avoid a compulsory declaration.
    aces = [s + "A" for s in rules.SUITS]
    rest = [c for c in other if c not in aces]
    other = [*aces[:2], *rest[:11], aces[2], *rest[11:23], aces[3], *rest[23:]]
    hands = {0: hand, 1: other[:13], 2: other[13:26], 3: other[26:]}
    turn = review.Turn(
        "Trick 1",
        "C8",
        "Piccolo",
        dict(
            hand=hand,
            played=[],
            played_records=[],
            trick=[],
            tricks_won=[0] * 4,
            seat=0,
            leader=0,
            trump=None,
            voids={},
            dealer=3,
            turned_card=hands[3][-1],
            contract="Piccolo",
            declarer=0,
            fixed_hands=strategy._hands(hands) if fixed else None,
        ),
    )
    rows = review._evaluate(turn, 53, 0.25)
    options = review._options(rows)
    clubs = [r for r in options if r["name"] in ("C4", "C5", "C6", "C7", "C8")]
    assert len(clubs) == 5 and len(options) == 13
    assert {r["representative"] for r in clubs} == {"C4"}
    assert next(r for r in options if r["name"] == "C2")["representative"] == "C2"
    assert (
        len(
            {(r["ev"], r["positive"], r["standard_error"], r["samples"]) for r in clubs}
        )
        == 1
    )
    assert sum(r["evaluated_samples"] for r in clubs) == clubs[0]["samples"] > 0
    result, verdict = review._grade(
        turn, [r for r in rows if r["representative"] == "C4"]
    )
    assert result["best"] == "C8" and result["gap"] == 0
    assert verdict == "equivalent"
    assert turn.seconds == 10


@pytest.mark.skipif(strategy._rust_core is None, reason="Native postgame review")
def test_completed_six_shares_five_and_seven_in_both_replay_views(review_report):
    # Solo fails on trick two. The defender can follow with either heart.
    plays = "H10 H3 H6 H4 H2 H7 H8 H9".split()
    hand = "H3 H5 H7 C2 C3 C4 C5 C6 C7 C8 C9 C10 CJ".split()
    other = sorted(set(strategy.DECK) - set(hand) - set(plays))
    remaining = {p: other[p - 1 :: 3] for p in (1, 2, 3)}
    remaining[0] = sorted(set(hand) - set(plays))
    record = dict(
        solo(),
        dealer=2,
        turned_card=remaining[2][0],
        declarer=3,
        hand=hand,
        bids=[dict(seat=p, action="Solo" if p == 3 else "Pass") for p in (3, 0, 1, 2)],
        played_records=[((i + 3) % 4, c) for i, c in enumerate(plays)],
        remaining=remaining,
        score_changes=[25, 25, 25, -75],
    )
    game = review.manual_view(record)
    turn = next(t for t in review.decisions(game) if t.chosen == "H7")
    for view in (turn, review._fixed_turn(game, turn)):
        rows = review._evaluate(view, 53, 0.15)
        options = review._options(rows)
        assert [o["name"] for o in options] == ["H5", "H7"]
        assert {o["representative"] for o in options} == {"H5"}
        result, verdict = review._grade(view, rows)
        assert result["best"] == "H7" and result["gap"] == 0
        assert verdict == "equivalent"

    _, result = review_report(record, seconds=0.15)["posthoc_analysis"]
    assert result["best_card"] == "H7"
    assert result["score_gap"] == result["hindsight_gap"] == 0
    for rows in (result["recommendations"], result["hindsight_ranking"]):
        low, high = rows
        assert low["representative"] == high["representative"] == "H5"
        assert low["evaluated_samples"] == low["samples"] > 0
        assert high == dict(low, card="H7", evaluated_samples=0)


def test_resume_orders_persisted_sources_and_preserves_old_job_positions(
    local_worker, monkeypatch
):
    path, launches = local_worker
    # Names and the repeated incoming view deliberately disagree with storage.
    for key, source in [
        ("manual-prefix", "unknown"),
        ("legacy", "practice"),
        ("second", "manual"),
        ("first", "manual"),
    ]:
        review.save(path, key, dict(exchanged(), source=source))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "UPDATE deals SET game=json_remove(game,'$.source') WHERE id='legacy'"
        )
        db.execute(
            "INSERT INTO jobs(id,state,pid) VALUES ('manual-prefix','running',1234)"
        )
        db.execute(
            "INSERT INTO jobs(id,state,pid) VALUES ('first','error: interrupted',NULL)"
        )
        db.execute("INSERT INTO jobs(id,state,pid) VALUES ('legacy','queued',NULL)")
        db.execute("INSERT INTO jobs(id,state,pid) VALUES ('second','queued',NULL)")

    def check(pid, signal):
        if pid == 1234:
            raise ProcessLookupError
        assert pid == os.getpid() and signal == 0

    monkeypatch.setattr(review.os, "kill", check)
    calls = []
    monkeypatch.setattr(review, "review_deal", lambda _, key: calls.append(key))
    review.resume(path, ["first"])
    assert review.status(path)["first"] == "running"
    review.enqueue(path, "legacy", dict(exchanged(), source="manual"))
    review._worker(path)
    assert launches == ["1"]
    assert calls == ["first", "second"]
    assert all(
        review.status(path)[key].startswith("paused:")
        for key in ("manual-prefix", "legacy")
    )
    review.resume(path, ["legacy", "manual-prefix"])
    review._worker(path)
    assert calls == ["first", "second", "manual-prefix", "legacy"]


def partial_manual():
    hand = solo()
    return review.manual_view(dict(hand, played_records=hand["played_records"][:4]))


def test_manual_arrivals_yield_only_at_durable_practice_checkpoints(
    local_worker, monkeypatch
):
    path, launches = local_worker
    manual = partial_manual()
    calls = []

    def estimate(turn):
        states = review.status(path)
        (key,) = [k for k, s in states.items() if s == "running"]
        step = key, turn.actor, turn.label, "fixed_hands" in turn.inputs
        assert step not in calls
        calls.append(step)
        if key == "bot" and len(calls) == 1:
            review.enqueue(path, "other bot", exchanged())
            review.enqueue(path, "assist", manual)
        elif key == "assist" and not turn.card:
            assert states["bot"] == "queued"
            assert review.selected(path, "bot")["results"] == [
                {"actual": 1, "options": []}
            ]
            review.enqueue(path, "another", manual)
        elif step == ("bot", 0, "Bid 5", False):
            review.enqueue(path, "late", manual)
        return {"actual": len(calls), "options": []}

    monkeypatch.setattr(review, "review", estimate)
    review.enqueue(path, "bot", exchanged())
    review._worker(path)
    assert launches == ["1"]
    assert [key for key, *_ in calls[:6]] == [
        "bot",
        "assist",
        "assist",
        "another",
        "another",
        "bot",
    ]
    assert calls[5][1:] == (0, "Bid 1", True)
    late = next(i for i, step in enumerate(calls) if step[0] == "late")
    assert calls[late - 1] == ("bot", 0, "Bid 5", False)
    assert calls[late + 2] == ("bot", 0, "Bid 5", True)
    order = [key for key, *_ in calls]
    assert order[order.index("other bot") :] == ["other bot"] * order.count("bot")
    assert set(review.status(path).values()) == {"done"}
    for key in review.status(path):
        saved = review.selected(path, key)
        assert coach.replay(saved["game"], saved["results"])["complete"]


def test_malformed_snapshot_fails_only_its_own_job(local_worker, monkeypatch):
    path, launches = local_worker
    for key in ("broken", "bot", "assist"):
        review.save(
            path,
            key,
            dict(exchanged(), source="manual" if key == "assist" else "practice"),
        )
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE deals SET game='{' WHERE id='broken'")
    monkeypatch.setattr(review, "review", lambda _: {"options": []})
    review.resume(path, ["broken", "bot", "assist"])
    assert review.status(path)["assist"] == "running"
    review._worker(path)
    states = review.status(path)
    assert states["broken"].startswith("error: JSONDecodeError")
    assert states["bot"] == states["assist"] == "done"
    assert launches == ["1"]


def test_manual_retry_waits_for_current_estimate_and_keeps_saved_work(
    local_worker, monkeypatch
):
    path, launches = local_worker
    manual = partial_manual()
    calls = []

    def estimate(turn):
        states = review.status(path)
        (key,) = [k for k, s in states.items() if s == "running"]
        calls.append(key)
        if len(calls) == 2:
            raise RuntimeError("interrupted manual review")
        if len(calls) == 3:
            assert states["assist"].startswith("error: RuntimeError")
            review.resume(path, ["assist"])
        return {"actual": len(calls), "options": []}

    monkeypatch.setattr(review, "review", estimate)
    review.enqueue(path, "bot", exchanged())
    review.enqueue(path, "assist", manual)
    review._worker(path)
    assert calls[:5] == ["assist", "assist", "bot", "assist", "bot"]
    assert launches == ["1"]
    assert review.status(path) == {"bot": "done", "assist": "done"}
    assert [r["actual"] for r in review.selected(path, "assist")["results"]] == [1, 4]


def test_public_cursor_hides_changed_opponents_until_their_play():
    source = dict(solo(), contract="Miserie", score_changes=[-21, 7, 7, 7])
    source["bids"][0]["action"] = "Miserie"
    left = review.manual_view(source)
    plays = list(source["played_records"])
    plays[5], plays[6] = (1, "D3"), (2, "C3")
    right = review.manual_view(dict(source, played_records=plays))
    a, b = list(review.decisions(left))[1:], list(review.decisions(right))[1:]
    assert a[:2] == b[:2]
    first = a[0]
    assert first.public == (0, 0, 0, strategy.codec.mask(["S2"]))
    assert first.groups == tuple((i, 0) for i in range(13))
    assert a[1].public == (0, 0, 0, 0)
    assert a[1].inputs["played_records"] == plays[:4]
    assert a[2].inputs["played_records"] != b[2].inputs["played_records"]
    assert (
        review._fixed_turn(left, a[1]).inputs != review._fixed_turn(right, b[1]).inputs
    )
    live = dict(left, phase="Play", actor=0, records=plays[:4], hand=source["hand"][1:])
    pending = review.live_turn(live)
    assert pending.inputs == a[1].inputs and pending.groups == a[1].groups
    assert pending.chosen is None
    # The first trick has already settled this example. Check the real
    # decision interface without depending on timing or a search budget.
    for turn in (a[1], b[1], pending):
        rows = review._evaluate(turn, 37, 1)
        assert [row["expected_score"] for row in rows] == [-21] * 12
        assert {row["card"]: row["representative"] for row in rows} == {
            strategy.DECK[card]: strategy.DECK[rep] for card, rep in turn.groups
        }


def test_unsettled_replay_matches_first_native_sweep():
    # Seed 13. Piccolo, three passes, H9 led by seat 3. Seat 0 follows suit.
    native = strategy.require_native()
    prefix = [55, 52, 52, 52, 7]
    _, actor, legal, phase, contract, played, fingerprint = native.position_view(
        13, prefix
    )
    assert (actor, phase, contract, played) == (0, "play", "Piccolo", 1)
    profile = native.SearchProfile()
    table = native.position_search(
        13, prefix, fingerprint, "rust_a", 1, 4, fixed=1, profile=profile
    )
    game = dict(
        phase="Play",
        actor=0,
        dealer=2,
        turned="C5",
        declaration=None,
        contract="Piccolo",
        side=[3],
        trump=None,
        exchange=None,
        refused=[],
        bids=[(3, "Piccolo", None), *((seat, "Pass", None) for seat in range(3))],
        hand="H3 H5 H6 H7 HK C8 CJ D6 D9 DQ S3 S8 SA".split(),
        records=[(3, "H9")],
    )
    pending = review.live_turn(game)
    obs = pending.inputs
    assert obs["hand"] == sorted(table["hand"])
    assert obs["seat"] == actor and obs["leader"] == obs["declarer"] == 3
    assert obs["dealer"] == table["dealer"] and obs["turned_card"] == table["turned"]
    assert obs["declaration"] is table["declaration"] is None
    assert [(b["seat"], b["action"], b["trump"]) for b in obs["bids"]] == game["bids"]
    assert obs["played_records"] == obs["trick"] == [(3, "H9")]
    assert obs["tricks_won"] == [0] * 4 and obs["open_hands"] == {}
    assert pending.public == (0, 0, strategy.codec.mask(["C5"]), 0)
    assert pending.groups == tuple(zip(legal, table["representatives"], strict=True))
    # H5, H6 and H7 contract to H5. H4 and the unplayed H10 separate the other hearts.
    assert pending.groups == ((1, 1), (3, 3), (4, 3), (5, 3), (11, 11))

    # The next two seats hold different hearts in these two legal continuations.
    # HK wins both. The other plays must first become visible on the next lead.
    def turns(left, across):
        after = dict(
            game,
            hand=[c for c in game["hand"] if c != "HK"],
            records=[*game["records"], (0, "HK"), (1, left), (2, across)],
        )
        return [t for t in review.decisions(after) if t.card]

    first, following = turns("H10", "H2")
    other, changed = turns("H2", "H10")
    assert first == other and first.inputs == pending.inputs
    assert first.groups == pending.groups and first.chosen == "HK"
    assert following.inputs["played_records"][2:] == [(1, "H10"), (2, "H2")]
    assert changed.inputs["played_records"][2:] == [(1, "H2"), (2, "H10")]

    def first_draw(trace):
        labels, frames = trace.read()
        # Profiling serializes complete sweeps. Ignore clocks and later draws.
        return labels, [(n, ev, visits) for n, _, ev, _, _, visits in frames[0][2]]

    labels, estimates = first_draw(profile)
    assert labels == ["H3", "H5", "H6", "H7", "HK"]
    assert [ev for _, ev, _ in estimates] == [5, -5, -5, -5, 5]
    assert [n for n, _, _ in estimates] == [1] * 5
    searched = [
        card for card, (_, _, visits) in zip(labels, estimates, strict=True) if visits
    ]
    assert searched == ["H3", "H5", "HK"]
    # Keep the first trick identical this time. The hands below are what
    # remains of deal 13 after two tricks and the next H3 lead. Reversing
    # S5 and S4 in the log exchanges their initial owners in the fixed views.
    remaining = {
        0: "H5 H6 H7 C8 CJ D6 D9 DQ S3 S8".split(),
        1: "HJ HA C2 C6 C7 D4 D5 D7 D8 DA SQ".split(),
        2: "H4 H8 C4 C5 C10 CQ CK CA D3 D10 S9".split(),
        3: "HQ C3 C9 D2 DJ DK S6 S7 S10 SJ SK".split(),
    }
    trick = [(3, "H9"), (0, "HK"), (1, "H10"), (2, "H2")]

    def recorded(left, across):
        return dict(
            game,
            phase="Done",
            hand=remaining[0],
            remaining=remaining,
            records=[*trick, (0, "SA"), (1, left), (2, across), (3, "S2"), (0, "H3")],
        )

    original, swapped = recorded("S5", "S4"), recorded("S4", "S5")
    a1, a2, a3 = (t for t in review.decisions(original) if t.card)
    b1, b2, b3 = (t for t in review.decisions(swapped) if t.card)
    for game_view in (original, swapped):
        display = [t for t in review.decisions(game_view, display_only=True) if t.card]
        for shown, full in zip(display[:2], (a1, a2), strict=True):
            assert shown.inputs == {k: full.inputs[k] for k in ("trick", "trump")}
            assert shown.groups == full.groups and shown.public == full.public
    assert first == a1 == b1 and a2 == b2
    assert (a1.chosen, a2.chosen) == ("HK", "SA")
    assert a3.inputs["played_records"][5:7] == [(1, "S5"), (2, "S4")]
    assert b3.inputs["played_records"][5:7] == [(1, "S4"), (2, "S5")]

    second = review.live_turn(
        dict(game, records=trick, hand=[c for c in game["hand"] if c != "HK"])
    )
    assert second.chosen is None and second.inputs["played_records"] == trick
    assert second.inputs["tricks_won"] == [1, 0, 0, 0]
    assert second.inputs == a2.inputs and second.public == a2.public
    next_prefix = [*prefix, 11, 8, 0]
    _, actor, menu, _, _, played, key = native.position_view(13, next_prefix)
    assert (actor, played) == (0, 4)
    next_profile = native.SearchProfile()
    lead = native.position_search(
        13, next_prefix, key, "rust_a", 1, 4, fixed=1, profile=next_profile
    )
    assert second.inputs["hand"] == sorted(lead["hand"])
    assert (
        second.groups
        == a2.groups
        == tuple(zip(menu, lead["representatives"], strict=True))
    )
    assert (table["choice"], lead["choice"]) == (1, 3)  # H3 and the H5 group
    for live, left, right, reference in (
        (pending, a1, b1, profile),
        (second, a2, b2, next_profile),
    ):
        assert "fixed_hands" not in live.inputs
        assert (
            review._fixed_turn(original, left).inputs["fixed_hands"]
            != review._fixed_turn(swapped, right).inputs["fixed_hands"]
        )
        expected = first_draw(reference)
        for turn in (live, left, right):
            trace = native.SearchProfile()
            strategy.recommend(
                **turn.inputs,
                samples=1,
                seed=4,
                focus=turn.chosen,
                time_budget_seconds=0.15,
                profile=trace,
            )
            assert first_draw(trace) == expected


def test_replay_skips_search_formatting_and_keeps_coaching_notes(monkeypatch):
    record = dict(
        solo(),
        contract="Miserie op tafel",
        declarer=1,
        miserie_players=[1, 2],
        bids=[
            dict(seat=p, action="Miserie op tafel" if p in (1, 2) else "Pass")
            for p in (0, 1, 2, 3, 0)
        ],
        open_hands={p: [rules.SUITS[p] + r for r in rules.RANKS] for p in (1, 2)},
        score_changes=[-28, 28, 28, -28],
    )
    game = review.manual_view(record)
    saved = [{}, {}, dict(verdict="revisit", best="H3")]
    decisions = review.decisions

    def full(view, seat=0, **kwargs):
        return decisions(view, seat)

    def render():
        codec = strategy.codec
        with (
            patch.object(codec, "labels", wraps=codec.labels) as labels,
            patch.object(codec, "remaining", wraps=codec.remaining) as remaining,
        ):
            payload = coach.replay(game, saved)
        return payload, labels.call_count, remaining.call_count

    with monkeypatch.context() as baseline:
        baseline.setattr(review, "decisions", full)
        expected, labels, remaining = render()
    assert (labels, remaining) == (4 + 2 * 52, 2 * 52)
    assert any(e.get("note") and e["action"] == "H2" for e in expected["events"])
    # Only the four hands actually shown by the viewer still need labels.
    assert render() == (expected, 4, 0)


def test_bidding_hands_use_the_restored_turn_even_after_exchange(monkeypatch):
    game = exchanged()
    payload = coach.replay(game, [])
    assert [set(h) for h in payload["bidding_hands"]] == [
        {suit + rank for rank in rules.RANKS} for suit in rules.SUITS
    ]
    assert "S2" in payload["hands"][0] and "H2" in payload["hands"][3]
    assert payload["exchange"] == ("H2", 0)

    partial = coach.replay(dict(game, remaining=None, source="manual"), [])
    assert partial["bidding_hands"] == [payload["bidding_hands"][0], [], [], []]
    assert coach.replay(review.manual_view(solo()), [])["bidding_hands"] is None
    monkeypatch.setattr(strategy, "_rust_core", None)
    offline = coach.replay(game, [])
    assert offline["exchange"] == ("H2", 0)
    assert offline["bidding_hands"] is None and "S2" in offline["hands"][0]


@pytest.mark.parametrize(
    "label,target,canonical,side",
    [
        ("Abondance", 10, "Abondance 10", [0]),
        ("Miserie", 0, "Miserie", [0, 1, 3]),
        ("Piccolo", 1, "Piccolo", [2, 0]),
        ("Vraag", 8, "Vraag + meegaan", [2, 0]),
    ],
)
def test_play_only_record_keeps_contract_across_seat_rotation(
    label, target, canonical, side
):
    game = dict(
        review.manual_view(solo()),
        bids=[],
        contract=label,
        target=target,
        side=side,
        trump="H" if target >= 8 else None,
    )
    for seat in (0, 1):
        inputs = next(review.decisions(game, seat)).inputs
        assert (inputs["contract"], inputs["target"]) == (canonical, target)
        rotated = [(p - seat) % 4 for p in side]
        assert inputs["declarer"] == rotated[0]
        assert inputs["partner"] == (rotated[1] if target == 8 else None)
        assert inputs["miserie_players"] == (rotated if target <= 1 else None)


@pytest.mark.parametrize("length", [1, 4])
def test_one_settled_auction_projection_per_actor(length, auction_projections):
    game = review.manual_view(solo())
    game["bids"] = game["bids"][:length]  # Older snapshots can omit closing passes.
    for seat in range(4):
        turns = list(review.decisions(game, seat))
        assert turns[-1].actor == seat
    assert auction_projections.count(length) == 4


def test_only_settled_matching_contract_accepts_missing_passes():
    game = review.manual_view(solo())
    game["bids"] = game["bids"][:1]
    with pytest.raises(ValueError, match="still needs a response"):
        list(review.decisions(dict(game, phase="Play")))
    with pytest.raises(ValueError, match="disagrees with the auction"):
        list(review.decisions(dict(game, contract="Piccolo")))


@pytest.mark.skipif(strategy._rust_core is None, reason="Native postgame review")
@pytest.mark.parametrize("declarers", [[0], [0, 2]])
def test_piccolo_settled_cards_beside_a_sampled_choice(declarers):
    # After winning hearts, the declarer can duck or take a second trick.
    # A second Piccolo player would still have a live contract.
    records = list(enumerate("HA H2 H3 H4".split()))
    records += list(enumerate("D2 DA D3 D4".split()))
    trick = [(1, "C7"), (2, "C4"), (3, "C5")]
    records += trick
    rows = strategy.recommend(
        "C2 C3 C9 C10 CQ S2 S3 S4 S5 S6 S7".split(),
        [card for _, card in records],
        records,
        trick,
        [1, 1, 0, 0],
        0,
        1,
        None,
        {},
        contract="Piccolo",
        target=1,
        declarer=0,
        miserie_players=declarers,
        time_budget_seconds=0.25,
        focus="CQ",
        samples=1,
        seed=42,
    )
    by_card = {r["card"]: r for r in rows}
    low = by_card["C2"]
    assert low["samples"] > 0 and not low["exact"]
    assert by_card["C3"]["evaluated_samples"] == 0
    assert by_card["C10"]["representative"] == "C9"
    for card in ("C9", "C10", "CQ"):
        high = by_card[card]
        if len(declarers) == 2:
            assert high["samples"] > 0 and not high["exact"]
            continue
        assert high["exact"] and high["expected_score"] == -15
        assert high["standard_error"] == high["positive_probability"] == 0
        assert high["attempts"] == high["samples"] == high["evaluated_samples"] == 0
        assert not high["pruned_early"]
        assert high["paired_samples"] == low["samples"]
        assert high["paired_gap"] == pytest.approx(low["expected_score"] + 15)
        assert high["paired_se"] == pytest.approx(
            (1 - 1 / low["samples"]) ** -0.5 * low["standard_error"]
        )


def test_exchange_requests_use_only_previous_replies_and_keep_card_slots():
    game = exchanged()
    game.update(side=[3, 1], refused=[("C4", 1)])
    game["bids"][5] = (1, "Miserie", None)
    index = review.DecisionIndex(game)
    assert index.cards == review.DecisionIndex(exchanged()).cards
    dealer = [t for t in review.decisions(game, 3) if t.label == "Exchange"]
    assert [t.chosen for t in dealer] == ["Request 4♣", "Request 2♥"]
    assert dealer[0].inputs["refused"] == []
    assert dealer[1].inputs["refused"] == [("C4", 2)]
    assert all(t.inputs["pending"] is None and "S2" in t.inputs["hand"] for t in dealer)
    reply = list(review.decisions(game, 1))[-1]
    assert reply.chosen == "Refuse 4♣" and reply.inputs["pending"] == "C4"
    assert reply.inputs["refused"] == []
    assert not any(t.label == "Exchange" for t in review.decisions(game, 0))
    assert set(index.exchanges) == {0, 1, 2}
    for turn, count in [(dealer[0], 40), (dealer[1], 40), (reply, 2)]:
        rows = review._evaluate(turn, 7, 0.5)
        names = [r["action"] for r in rows]
        assert len(rows) == count and turn.chosen in names
        assert len({r["samples"] for r in rows}) == 1 and rows[0]["samples"] > 0
        assert [r["expected_score"] for r in rows] == sorted(
            (r["expected_score"] for r in rows), reverse=True
        )
        if turn is dealer[1]:
            assert "Withdraw" in names and "Request 4♣" not in names
        review._grade(turn, rows)
    fixed = review._fixed_turn(game, dealer[1])
    assert len(review._evaluate(fixed, 11, 0.5)) == 40
