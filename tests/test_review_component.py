"""Navigation data must stay aligned with the actual seat at every turn."""

import practice_coach as coach
import practice_review as review
import rules


def auction():
    return dict(
        dealer=3,
        turned="S2",
        declaration=None,
        contract="Redeal",
        bids=[(p, "Vraag" if p == 1 else "Pass", None) for p in (0, 1, 2, 3, 0)],
        hand=["H" + r for r in rules.RANKS],
        scores=[0] * 4,
        records=[],
        exchange=None,
        refused=[],
        remaining={
            str(p): [s + r for r in rules.RANKS] for p, s in enumerate(rules.SUITS)
        },
    )


def test_actor_order_partial_analysis_and_final_alone_choice():
    game = auction()
    game["others"] = {1: [{"actual": 2, "fixed": {"actual": 3}}, {"actual": 0}]}
    record = coach.replay(game, [{"actual": -1}])
    assert record["available"] and record["turns"] == 6
    events = record["events"]
    assert [e["seat"] for e in events] == [0, 1, 2, 3, 0, 1, None]
    assert events[0]["analysis"]["actual"] == -1
    assert events[1]["analysis"] == {"actual": 2} and events[1]["fixed"] == {
        "actual": 3
    }
    assert "analysis" not in events[4]
    assert events[5]["label"] == "Unjoined Vraag"
    assert events[5]["analysis"]["actual"] == 0
    assert events[6]["kind"] == "end"
    assert game["others"][1][0]["fixed"]["actual"] == 3


def test_manual_complete_and_early_finish_replay():
    record = dict(
        players=["North", "West", "South", "East"],
        dealer=3,
        turned_card="S2",
        hand=["H" + r for r in rules.RANKS],
        contract="Solo",
        declarer=0,
        trump=None,
        bids=[dict(seat=p, action="Pass" if p else "Solo") for p in range(4)],
        played_records=[
            (p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)
        ],
        score_changes=[75, -25, -25, -25],
    )
    complete = coach.replay(review.manual_view(record), [])
    assert complete["names"] == ["You", "West", "South", "East"]
    assert list(map(len, complete["hands"])) == [13] * 4
    assert complete["turns"] == 56
    assert complete["events"][7]["winner"] == 0
    assert complete["events"][-1]["won"] == [13, 0, 0, 0]
    record["played_records"] = record["played_records"][:4]
    partial = coach.replay(review.manual_view(record), [])
    assert not partial["available"]
    assert partial["turns"] == 2
    assert "context" not in partial["events"][5]


def test_refusals_and_swap_are_replayed_without_claiming_estimates():
    g = auction()
    g.update(
        contract="Miserie",
        # Only a co-declarer may refuse the request.
        side=[3, 1],
        trump=None,
        bids=[(p % 4, "Miserie" if p in (3, 5) else "Pass", None) for p in range(7)],
        refused=[("C4", 1)],
        exchange=("H2", 0),
        records=[(0, "S2"), (1, "C2"), (2, "D2"), (3, "S3")],
        hand=g["hand"][1:],
        scores=[7, 7, 7, -21],
    )
    del g["remaining"]
    record = coach.replay(g, [])
    assert "S2" in record["hands"][0] and "H2" not in record["hands"][0]
    actions = record["events"][7:11]
    assert [e["seat"] for e in actions] == [3, 1, 3, 0]
    assert all(e["kind"] == "exchange" and "analysis" not in e for e in actions)
    assert record["events"][11]["action"] == "S2"


def test_coaching_separates_disagreement_small_gaps_and_different_solo_stakes():
    turn = review.Turn("Bid 1", "Solo NT", "Opening auction", {})
    result = dict(best="Solo slim", flag=False, gap=1)
    assert "different moves" in coach.describe(
        turn, dict(result, repeat={"best": "Pass"})
    )
    assert "fell below" in coach.describe(
        turn, dict(result, repeat={"best": "Solo slim"})
    )
    assert "could not resolve" in coach.describe(
        turn, dict(result, repeat={"best": "Solo slim", "unresolved": True})
    )
    assert "tied" in coach.describe(turn, dict(result, gap=0))
    assert "90 points" in coach.describe(turn, dict(result, flag=True))


def test_revisit_needs_two_paired_player_view_results_even_offline():
    game = auction()
    repeat = dict(best="Vraag", paired=True)
    for evidence, expected in (
        ({}, "Earlier flag"),
        (dict(paired=True), "Earlier flag"),
        (dict(paired=True, repeat=dict(repeat, best="Piccolo")), "Earlier flag"),
        (dict(paired=True, repeat=dict(repeat, paired=False)), "Earlier flag"),
        (dict(paired=True, repeat=dict(repeat, unresolved=True)), "Earlier flag"),
        (dict(unresolved=True, paired=True, repeat=repeat), "Earlier flag"),
        (dict(paired=True, repeat=repeat), "Revisit"),
    ):
        result = dict(flag=True, best="Vraag", actual=0, **evidence)
        event = coach.replay(game, [result], read_only=True)["events"][0]
        assert event["coaching"] == expected
        assert event["analysis"] == result
    for result in (dict(fixed=dict(flag=True)), dict(forced=True, flag=True)):
        assert (
            "coaching" not in coach.replay(game, [result], read_only=True)["events"][0]
        )
