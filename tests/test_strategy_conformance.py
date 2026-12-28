"""Manual and native scoring vectors, simulation invariants and replay."""

import random

import pytest

import rules
import strategy
from wiezen_core import _wiezen_core

native = pytest.mark.skipif(
    _wiezen_core is None, reason="Native extension not installed"
)


@pytest.fixture(params=["manual", "native"])
def engine(request, monkeypatch):
    if request.param == "native" and _wiezen_core is None:
        pytest.skip("Compiled Wiezen extension unavailable")
    monkeypatch.setattr(
        strategy, "_rust_core", _wiezen_core if request.param == "native" else None
    )


# Independent score vectors indexed by the final number of declaring-side tricks.
EXPECTED = {
    "Vraag alleen": [-12, -10, -8, -6, -4, 2, 3, 4, 5, 6, 7, 8, 9, 20],
    "Vraag + meegaan": [-20, -18, -16, -14, -12, -10, -8, -6, 2, 3, 4, 5, 6, 14],
    "Troel": [-20, -18, -16, -14, -12, -10, -8, -6, 4, 6, 8, 10, 12, 28],
    "Troela": [-22, -20, -18, -16, -14, -12, -10, -8, -6, 4, 6, 8, 10, 24],
    "Piccolo": [-5, 5] + [-5] * 12,
    "Miserie": [7] + [-7] * 13,
    "Miserie op tafel": [14] + [-14] * 13,
    "Abondance 9": [-5] * 9 + [5] * 5,
    "Abondance 10": [-6] * 10 + [6] * 4,
    "Abondance 11": [-8] * 11 + [8] * 3,
    "Abondance 12": [-9] * 12 + [9] * 2,
    "Solo": [-25] * 13 + [25],
    "Solo slim": [-30] * 13 + [30],
}


@pytest.mark.parametrize("name", EXPECTED)
def test_all_score_boundaries_and_seat_changes(engine, name):
    partner = 3 if name in ("Vraag + meegaan", "Troel", "Troela") else None
    target = rules.TARGETS[name]
    for n, u in enumerate(EXPECTED[name]):
        shared = n // 2 if partner else 0
        won = [13 - n, n - shared, 0, shared]
        assert strategy.contract_utility(name, target, n, n - shared) == u
        result = strategy.score_game(name, target, won, 1, partner)
        assert result["utility_per_opponent"] == u
        assert result["score_changes"] == (
            [-u, u, -u, u] if partner else [-u, 3 * u, -u, -u]
        )
        assert sum(result["score_changes"]) == 0


@pytest.mark.parametrize(
    "contract,players,won,expected",
    [
        ("Miserie", [2, 3], [6, 7, 0, 0], [-14, -14, 14, 14]),
        ("Miserie", [2, 3], [5, 4, 3, 1], [14, 14, -14, -14]),
        ("Miserie", [2, 3], [6, 6, 1, 0], [0, 0, -28, 28]),
        ("Miserie", [0, 1, 2], [1, 1, 1, 10], [-7, -7, -7, 21]),
        ("Miserie", [0, 1, 2], [0, 4, 4, 5], [35, -21, -21, 7]),
        ("Miserie", [0, 1, 2], [0, 0, 6, 7], [21, 21, -35, -7]),
        ("Miserie", [0, 1, 2], [0, 0, 0, 13], [7, 7, 7, -21]),
        ("Miserie op tafel", [2, 3], [6, 6, 1, 0], [0, 0, -56, 56]),
        ("Piccolo", [2, 3], [6, 6, 1, 0], [0, 0, 20, -20]),
        ("Piccolo", [0, 1, 2], [1, 1, 2, 9], [15, 15, -25, -5]),
    ],
)
def test_simultaneous_settlement(engine, contract, players, won, expected):
    result = strategy.score_game(
        contract, rules.TARGETS[contract], won, players[0], miserie_players=players
    )
    assert result["score_changes"] == expected
    assert result["utility_per_opponent"] is None
    assert strategy.cumulative_scores([result]) == expected


@pytest.mark.parametrize("players", [[0, 0], [0, 1, 2, 3], [1, 0], [0, 5]])
def test_miserie_requires_distinct_and_complete_declarers(players):
    with pytest.raises(ValueError):
        strategy.score_game("Miserie", 0, [0, 0, 0, 13], 0, miserie_players=players)


@native
def test_multiple_miserie_values_are_personal():
    # Seat zero holds all hearts and leads each of the 13 tricks, so it
    # loses against all three other declarers, regardless of the hidden deal.
    rows = strategy.recommend(
        strategy.DECK[:13],
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        None,
        {},
        contract="Miserie",
        target=0,
        declarer=1,
        miserie_players=[1, 2, 3],
        samples=1,
        time_budget_seconds=0.5,
    )
    assert len(rows) == 13
    assert all(
        r["expected_value"] == -21 and r["success_probability"] == 0 for r in rows
    )


@native
def test_multiple_miserie_replay_uses_personal_settlement(monkeypatch, review_report):
    seen = []

    def observe(*args, **kwargs):
        assert kwargs["focus"] in kwargs["hand"]
        assert not kwargs.get("exhaust_candidates")
        seen.append((tuple(kwargs["miserie_players"]), "fixed_hands" in kwargs))
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    records = [(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)]
    review = review_report(
        dict(
            hand=strategy.DECK[:13],
            played_records=records,
            contract="Miserie",
            target=0,
            declarer=1,
            miserie_players=[1, 2, 3],
            trump=None,
            dealer=3,
            score_changes=[-21, 7, 7, 7],
        )
    )["posthoc_analysis"]
    assert len(review) == 13
    assert seen == [((1, 2, 3), False), ((1, 2, 3), True)] * 13


def test_history_preserves_exact_scores_and_reconstructs_missing_settlements(engine):
    game = dict(
        contract="Troela", target=9, tricks_won=[7, 6, 0, 0], declarer=0, partner=1
    )
    assert strategy.cumulative_scores([game]) == [24, 24, -24, -24]
    saved = dict(score_changes=[35, -21, -21, 7])
    assert strategy.cumulative_scores([saved]) == [35, -21, -21, 7]


@pytest.mark.parametrize(
    "name,target,partner,won",
    [
        ("Solo", 13, 1, [13, 0, 0, 0]),
        ("Vraag + meegaan", 8, None, [5, 3, 3, 2]),
        ("Troel", 8, 0, [4, 4, 3, 2]),
        ("Troela", 8, 1, [4, 4, 3, 2]),
        ("Abondance 10", 9, None, [9, 3, 1, 0]),
        ("Miserie", 0, None, [-1, 5, 4, 5]),
        ("Piccolo", 1, None, [1.5, 4.5, 4, 3]),
    ],
)
def test_invalid_settlements_fail_before_scoring(engine, name, target, partner, won):
    with pytest.raises(ValueError):
        strategy.score_game(name, target, won, 0, partner)


@pytest.mark.parametrize("name,opening", [("Troel", "SA"), ("Troela", "HQ")])
@native
def test_partner_can_only_lead_the_forced_card(name, opening):
    partner_hand = {opening, *[f"C{r}" for r in rules.RANKS[:-1]]}
    rows = strategy.recommend(
        partner_hand,
        [],
        [],
        [],
        [0] * 4,
        1,
        1,
        None,
        {},
        contract=name,
        target=rules.TARGETS[name],
        declarer=3,
        partner=1,
        samples=2,
        time_budget_seconds=0.5,
    )
    assert [r["card"] for r in rows] == [opening]


@pytest.mark.parametrize("name,opening", [("Troel", "SA"), ("Troela", "HQ")])
@native
def test_hindsight_enforces_forced_opening(name, opening):
    target = rules.TARGETS[name]
    declarer = {"CA", "DA", "HA", *[f"D{r}" for r in rules.RANKS[:8]]}
    declarer.update({"SA", "HK"} if name == "Troela" else {"S2", "S3"})
    partner = {opening, *[f"C{r}" for r in rules.RANKS[:-1]]}
    rest = sorted(rules.DECK - declarer - partner)
    hands = {0: declarer, 1: partner, 2: rest[:13], 3: rest[13:]}

    args = dict(
        hand=partner,
        played=[],
        played_records=[],
        trick=[],
        tricks_won=[0] * 4,
        seat=1,
        leader=1,
        trump=opening[0],
        voids={},
        declarer=0,
        partner=1,
        contract=name,
        target=target,
        fixed_hands={p: sorted(h) for p, h in hands.items()},
        samples=1,
        exhaust_candidates=True,
        time_budget_seconds=0.5,
    )
    (row,) = strategy.recommend(**args)
    assert row["card"] == opening
    with pytest.raises(ValueError, match="partner must lead"):
        strategy.recommend(**dict(args, leader=0, seat=0, hand=declarer))


@native
def test_overcalled_troel_still_constrains_ace_ownership():
    # This defender holds an ace despite being neither declarer nor partner.
    with pytest.raises(ValueError):
        strategy.recommend(
            strategy.DECK[:13],
            [],
            [],
            [],
            [0] * 4,
            0,
            0,
            "S",
            {},
            contract="Solo",
            target=13,
            declarer=0,
            declaration=("Troel", 1, None),
            dealer=3,
            turned_card="CA",
            samples=1,
            time_budget_seconds=0.5,
        )


@native
def test_overcalled_troel_uses_turned_card_and_anonymous_partner():
    args = dict(
        hand=strategy.DECK[:13],
        played=[],
        played_records=[],
        trick=[],
        tricks_won=[0] * 4,
        seat=0,
        leader=0,
        trump=None,
        voids={},
        contract="Solo",
        target=13,
        declarer=0,
        dealer=0,
        turned_card="HA",
        samples=1,
        time_budget_seconds=0.5,
    )
    rows = strategy.recommend(**args, declaration=("Troel", 1, None))
    assert len(rows) == 13
    with pytest.raises(ValueError, match="anonymous"):
        strategy.recommend(**args, declaration=("Troel", 1, 0))


@native
@pytest.mark.parametrize("group", [False, True])
def test_table_defender_matches_the_private_open_miserie_endgame(group):
    # Same position as simulated_defender_uses_the_same_tie_rule_as_the_table.
    # Seat 3 has won 11 tricks. C5 must win a club lead and return a spade.
    # Either lead forces seat 0 to take SA, but a spade settles one trick sooner.
    cards = """H5 H2 H3 H4   H9 H6 H7 H8   HK H10 HJ HQ
               D5 D2 D3 D4   D9 D6 D7 D8   DK D10 DJ DQ
               C8 C3 C6 C7   CQ C9 C10 CJ  S9 S6 S7 S8
               SK S10 SJ SQ  HA DA CA CK""".split()
    records = [((3 + i) % 4, card) for i, card in enumerate(cards)]
    rows = strategy.recommend(
        ["S2", "C2"],
        cards,
        records,
        [],
        [0, 0, 0, 11],
        3,
        3,
        None,
        {},
        contract="Miserie op tafel",
        declarer=0,
        open_hands={0: ["C4", "SA"]},
        contract_ranks=group,
        time_budget_seconds=0.5,
    )
    assert rows[0]["card"] == "C2"
    assert {row["expected_score"] for row in rows} == {14}
    assert {row["positive_probability"] for row in rows} == {1}


@native
@pytest.mark.parametrize("group", [False, True])
def test_contraction_preserves_all_cards_and_protects_the_turned_card(group):
    # The turned H6 splits the consecutive run in two. Other ranks share a
    # search with the lowest private card in their respective run.
    hand = [f"H{r}" for r in rules.RANKS]
    rows = strategy.recommend(
        hand,
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        "H",
        {},
        dealer=0,
        turned_card="H6",
        contract="Abondance 9",
        target=9,
        declarer=0,
        contract_ranks=group,
        time_budget_seconds=0.25,
        samples=1,
    )
    by_card = {r["card"]: r for r in rows}
    assert set(by_card) == set(hand)
    assert sum(r["evaluated_samples"] > 0 for r in rows) == 3
    for i, c in enumerate(hand):
        rep = "H2" if i < 4 else "H6" if i == 4 else "H7"
        assert by_card[c]["representative"] == rep
        assert by_card[c]["expected_score"] == by_card[rep]["expected_score"]
        assert by_card[c]["samples"] == by_card[rep]["samples"]
        assert by_card[c]["evaluated_samples"] == (
            by_card[c]["samples"] if c == rep else 0
        )


@native
def test_contraction_preserves_exposed_open_cards():
    hand = strategy.DECK[:13]
    rows = strategy.recommend(
        hand,
        [],
        [],
        [],
        [0] * 4,
        0,
        0,
        None,
        {},
        contract="Miserie op tafel",
        declarer=0,
        contract_ranks=True,
        time_budget_seconds=0.25,
        samples=1,
    )
    assert len(rows) == 13
    assert all(r["card"] == r["representative"] for r in rows)


@native
def test_reference_groups_mixed_gaps_by_suit_and_preserves_every_live_boundary():
    cards = "H10 H6 H8 H9 C10 C4 C6 C7".split()
    hand = "H5 H7 HJ HQ HA C3 C5 C8 C9 D2 D3".split()

    def run(**kwargs):
        rows = strategy.recommend(
            hand,
            cards,
            [(i % 4, c) for i, c in enumerate(cards)],
            [],
            [2, 0, 0, 0],
            0,
            0,
            "C",
            {},
            dealer=0,
            turned_card="C8",
            contract="Abondance 9",
            declarer=0,
            samples=1,
            time_budget_seconds=0.25,
            **kwargs,
        )
        return {r["card"]: r["representative"] for r in rows}

    # H8 through H10 are spent, HK is live. The turned C8 splits the
    # clubs, even though C6 and C7 were played and C9 is adjacent.
    expected = dict(zip(hand, "H5 H5 H5 H5 HA C3 C3 C8 C9 D2 D2".split(), strict=True))
    assert run() == run(exhaust_candidates=True) == expected
    profile = _wiezen_core.SearchProfile()
    assert run(exhaust_candidates=True, profile=profile) == expected
    assert profile.read()[0] == hand
    assert run(contract_ranks=True) == dict(
        zip(hand, "H5 H7 HJ HJ HA C3 C5 C8 C9 D2 D2".split(), strict=True)
    )


@native
@pytest.mark.parametrize("lead", ["H6", "H6 HK", "H2 H6 HK"])
def test_review_keeps_every_rank_in_the_current_trick_live(lead):
    cards = lead.split()
    trick = [(p, c) for p, c in enumerate(cards)]
    rows = strategy.recommend(
        "H5 H7 C2 C3 C4 C5 C6 C7 C8 C9 C10 CJ CQ".split(),
        cards,
        trick,
        trick,
        [0] * 4,
        len(cards),
        0,
        None,
        {},
        contract="Piccolo",
        declarer=0,
        exhaust_candidates=True,
        samples=1,
        time_budget_seconds=0.15,
    )
    assert {r["representative"] for r in rows} == {"H5", "H7"}


@native
def test_review_preserves_hearts_revealed_by_troela_lead():
    rows = strategy.recommend(
        "HJ HQ HK HA CA DA SA C2 C3 C4 D2 D3 D4".split(),
        ["H10"],
        [(3, "H10")],
        [(3, "H10")],
        [0] * 4,
        0,
        3,
        "H",
        {},
        contract="Troela",
        declarer=0,
        partner=3,
        exhaust_candidates=True,
        samples=1,
        time_budget_seconds=0.25,
    )
    assert {r["representative"] for r in rows} == {"HJ", "HQ", "HK", "HA"}


@native
def test_defender_prefers_to_beat_the_declarer_after_showing_void():
    # Seat 1 took trick one with HA and showed out of hearts on trick three.
    # Now SA beats declarer's SK. All possible hidden deals give the same values.
    leaders = [0, 1, 2, 3, 3, 1, 3, 1, 0, 2, 1, 2]
    cards = """HK HA H3 H6   S6 SJ S4 S3   H7 HJ H2 D6   D10 D7 D4 D3
             C9 C6 CK C7   S8 S9 S10 S2  C2 C8 CJ C4   D9 D2 DK DA
             C3 C10 S5 CQ  H4 H8 HQ SQ   D5 DJ D8 H10  DQ CA SK""".split()
    records = [((leaders[i // 4] + i % 4) % 4, c) for i, c in enumerate(cards)]
    rows = strategy.recommend(
        ["S7", "SA"],
        cards,
        records,
        records[-3:],
        [1, 4, 3, 3],
        1,
        2,
        "S",
        {1: {"H"}},
        contract="Vraag alleen",
        target=5,
        declarer=0,
        samples=100_000_000,
        time_budget_seconds=0.5,
        exhaust_candidates=True,
    )
    assert len({r["samples"] for r in rows}) == 1
    assert all(r["samples"] == 0 and not r["pruned_early"] for r in rows)
    assert all(
        r["positive_probability"] == 1 and r["expected_score"] == r["expected_value"]
        for r in rows
    )
    assert [
        (r["card"], r["expected_value"], r["success_probability"]) for r in rows
    ] == [("SA", 10, 0), ("S7", 8, 0)]


@native
def test_replay_exposes_every_declarer_before_the_first_card(
    monkeypatch, review_report
):
    # Each player has one suit. Seat zero leads and wins each trick.
    records = [
        (s, suit + rank) for rank in rules.RANKS for s, suit in enumerate(rules.SUITS)
    ]
    game = dict(
        played_records=records,
        hand=strategy.DECK[:13],
        contract="Miserie op tafel",
        trump=None,
        target=0,
        declarer=1,
        dealer=3,
        turned_card="S2",
        miserie_players=[1, 2],
        open_hands={
            "1": [f"C{r}" for r in rules.RANKS],
            "2": [f"D{r}" for r in rules.RANKS],
        },
    )
    game["score_changes"] = [-28, 28, 28, -28]
    public = []

    def record(*args, **kwargs):
        if "fixed_hands" not in kwargs:
            public.append(
                (
                    {p: set(h) for p, h in kwargs["open_hands"].items()},
                    kwargs["turned_card"],
                )
            )
        return []

    monkeypatch.setattr(strategy, "recommend", record)
    review_report(game)
    exposed = {int(p): set(h) for p, h in game["open_hands"].items()}
    assert public[0] == (exposed, "S2")
    assert public[1] == ({1: exposed[1] - {"C2"}, 2: exposed[2] - {"D2"}}, "S2")
    assert public[-1] == ({1: {"CA"}, 2: {"DA"}}, "S2")
    game["played_records"][4] = (2, "H3")
    with pytest.raises(ValueError):
        review_report(game)


@native
def test_open_hands_required_and_used_for_first_trick():
    args = dict(
        hand=strategy.DECK[:13],
        played=[],
        played_records=[],
        trick=[],
        tricks_won=[0] * 4,
        seat=0,
        leader=0,
        trump=None,
        voids={},
        contract="Miserie op tafel",
        declarer=1,
        dealer=3,
        turned_card="S2",
        samples=1,
        time_budget_seconds=0.5,
    )
    with pytest.raises(ValueError, match="expose"):
        strategy.recommend(**args)
    visible = {1: strategy.DECK[13:26]}
    rows = strategy.recommend(**args, open_hands=visible)
    assert len(rows) == 13
    assert all(r["expected_value"] == -14 for r in rows)
    with pytest.raises(ValueError, match="expose"):
        strategy.recommend(**args, open_hands=visible, miserie_players=[1, 2])
    visible[2] = strategy.DECK[26:39]
    rows = strategy.recommend(**args, open_hands=visible, miserie_players=[1, 2])
    assert all(r["expected_value"] == -28 for r in rows)
    visible[3] = strategy.DECK[39:]
    rows = strategy.recommend(**args, open_hands=visible, miserie_players=[1, 2, 3])
    assert all(r["expected_value"] == -42 for r in rows)


@native
def test_public_exchange_and_refusal_condition_recommendations():
    # The dealer traded HQ for C2. Seat 2 refused a previous request for D2.
    args = dict(
        hand=set(strategy.DECK[:13]) - {"HQ"} | {"C2"},
        played=[],
        played_records=[],
        trick=[],
        tricks_won=[0] * 4,
        seat=0,
        leader=0,
        trump=None,
        voids={},
        contract="Miserie",
        declarer=0,
        dealer=0,
        turned_card="HQ",
        samples=1,
        time_budget_seconds=0.5,
        exchange=("HQ", "C2", 1),
        miserie_players=[0, 2],
        refused=[("D2", 2)],
    )
    rows = strategy.recommend(**args)
    assert {row["card"] for row in rows} == args["hand"]
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, refused=[("C2", 2)]))
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, contract="Piccolo"))
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, refused=[("D2", 1)]))
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, hand=strategy.DECK[:13]))


@native
def test_replay_preserves_public_exchange_and_refusal(monkeypatch, review_report):
    records = [(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)]
    seen = []

    def observe(*args, **kwargs):
        seen.append((list(kwargs["exchange"]), kwargs["refused"]))
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    game = dict(
        hand=strategy.DECK[:13],
        played_records=records,
        contract="Miserie",
        declarer=3,
        miserie_players=[3, 1],
        dealer=3,
        turned_card="D2",
        exchange=["D2", "S2", 2],
        refused=[["C2", 1]],
        score_changes=[-14, 14, -14, 14],
        trump=None,
    )
    review_report(game)
    assert seen == [(game["exchange"], game["refused"])] * 26
    with pytest.raises(ValueError):
        review_report(dict(game, exchange=["D2", "S2", 1]))


@pytest.mark.parametrize(
    "contract, players, points",
    [
        ("Miserie", [1, 2], 0),
        ("Piccolo", [1, 2, 3], 15),
    ],
)
@native
def test_bystander_probability_requires_strictly_positive_settlement(
    contract, players, points
):
    # Seat one wins all thirteen tricks, leaving seat zero one forced discard.
    records = [(p, rules.SUITS[p] + r) for r in rules.RANKS for p in (1, 2, 3, 0)][:-1]
    (row,) = strategy.recommend(
        ["HA"],
        [c for _, c in records],
        records,
        records[-3:],
        [0, 12, 0, 0],
        0,
        1,
        None,
        {},
        contract=contract,
        declarer=1,
        miserie_players=players,
        dealer=0,
        turned_card="HA",
        samples=1,
        time_budget_seconds=0.5,
    )
    assert row["expected_score"] == points
    assert row["positive_probability"] == int(points > 0)


@pytest.mark.skipif(_wiezen_core is None, reason="Native extension not installed")
def test_native_replay_including_exchange_has_no_python_simulation(
    monkeypatch, review_report
):
    assert strategy.require_native() is _wiezen_core

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected Python simulation")

    monkeypatch.setattr(strategy, "_individual_changes", forbidden)
    records = [(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)]
    game = dict(
        hand=strategy.DECK[:13],
        played_records=records,
        contract="Miserie",
        declarer=3,
        miserie_players=[3, 1],
        dealer=3,
        turned_card="D2",
        exchange=["D2", "S2", 2],
        refused=[["C2", 1]],
        bids=[dict(seat=1, action="Miserie"), dict(seat=3, action="Miserie")],
    )
    game.update(trump=None, score_changes=[-14, 14, -14, 14])
    rows = review_report(game, seconds=0.5)["posthoc_analysis"]
    assert len(rows) == 13
    for row in rows:
        assert row["chosen_expected_score"] == pytest.approx(-14)
        assert row["best_expected_score"] == pytest.approx(-14)
        assert (
            row["chosen_positive_probability"] == row["best_positive_probability"] == 0
        )
        assert row["score_gap"] == pytest.approx(0)
        assert row["hindsight_gap"] == 0
        assert row["chosen_hindsight_score"] == row["best_hindsight_score"] == -14
        assert all(r["expected_score"] == -14 for r in row["hindsight_ranking"])


@pytest.mark.skipif(_wiezen_core is None, reason="Native extension not installed")
@pytest.mark.parametrize("name", sorted(rules.MULTI))
def test_hindsight_scores_every_independent_declarer_continuation(name):
    rng = random.Random(26)
    deck = sorted(rules.DECK)
    for players in ([2, 0], [3, 0, 1]):
        rng.shuffle(deck)
        hands = {p: deck[13 * p : 13 * (p + 1)] for p in range(4)}
        ranked = strategy.recommend(
            hands[0],
            [],
            [],
            [],
            [0] * 4,
            0,
            0,
            None,
            {},
            declarer=players[0],
            contract=name,
            target=rules.TARGETS[name],
            miserie_players=players,
            open_hands={p: hands[p] for p in players}
            if name == "Miserie op tafel"
            else {},
            fixed_hands=hands,
            samples=1,
            seed=26,
            exhaust_candidates=True,
            time_budget_seconds=0.5,
        )
        assert len(ranked) == 13
        assert {row["card"] for row in ranked} == set(hands[0])
        assert len({row["samples"] for row in ranked}) == 1
        assert all(row["expected_score"] == row["expected_value"] for row in ranked)
        assert all(
            row["positive_probability"] == row["success_probability"] for row in ranked
        )


@native
def test_replay_actor_point_gaps(monkeypatch, review_report):
    records = [(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)]
    game = dict(
        hand=strategy.DECK[:13],
        played_records=records,
        contract="Solo",
        declarer=0,
        dealer=3,
        turned_card="S2",
        trump="H",
    )

    calls = []

    def rank(hand, **kwargs):
        calls.append(kwargs)
        if "fixed_hands" in kwargs:
            assert hand == kwargs["fixed_hands"][0]
            assert (
                sum(map(len, kwargs["fixed_hands"].values()))
                + len(kwargs["played_records"])
                == 52
            )
            return [
                dict(
                    card=card,
                    expected_score=75,
                    expected_value=25,
                    positive_probability=1.0,
                )
                for card in hand
            ]
        return [
            dict(
                card=card,
                expected_value=i,
                expected_score=3 * i,
                positive_probability=1.0,
            )
            for i, card in reversed(
                list(enumerate(sorted(hand, key=strategy.DECK.index)))
            )
        ]

    monkeypatch.setattr(strategy, "recommend", rank)
    game["score_changes"] = [75, -25, -25, -25]
    first, *_, last = review_report(game, seconds=strategy.REVIEW_CARD_SECONDS)[
        "posthoc_analysis"
    ]
    assert len(calls) == 26
    for private, fixed in zip(calls[::2], calls[1::2], strict=True):
        assert "fixed_hands" not in private
        assert private == {k: v for k, v in fixed.items() if k != "fixed_hands"}
        assert private["time_budget_seconds"] == strategy.REVIEW_CARD_SECONDS
        assert private["focus"] == records[len(private["played_records"])][1]
        assert not private.get("exhaust_candidates")
    assert first["regret_estimate"] == 36
    assert first["score_gap"] == first["best_expected_score"] == 36
    assert first["chosen_expected_score"] == 0
    assert first["chosen_hindsight_score"] == first["best_hindsight_score"] == 75
    assert first["hindsight_gap"] == last["score_gap"] == 0


@native
def test_open_miserie_hindsight_uses_exact_settled_result():
    prefix = [(p, s + r) for r in rules.RANKS[:11] for p, s in enumerate(rules.SUITS)]
    hands = {p: [s + "K", s + "A"] for p, s in enumerate(rules.SUITS)}
    rows = strategy.recommend(
        hands[0],
        [c for _, c in prefix],
        prefix,
        [],
        [11, 0, 0, 0],
        0,
        0,
        None,
        {},
        dealer=3,
        turned_card="S2",
        contract="Miserie op tafel",
        target=0,
        declarer=0,
        fixed_hands=hands,
        exhaust_candidates=True,
        time_budget_seconds=0.5,
    )
    assert len(rows) == 2
    assert all(row["samples"] == 0 for row in rows)
    assert all(
        row["expected_score"] == -42 and row["positive_probability"] == 0
        for row in rows
    )


def test_every_partial_settlement_against_final_score_vectors(monkeypatch):
    """Check all four-seat totals without using either implementation's cutoff."""
    from itertools import combinations_with_replacement

    monkeypatch.setattr(strategy, "_rust_core", None)
    for name, vector in EXPECTED.items():
        partner = 0 if name in ("Vraag + meegaan", "Troel", "Troela") else None
        groups = [None]
        if name in ("Piccolo", "Miserie", "Miserie op tafel"):
            groups.extend(([2, 0], [2, 0, 3]))
        for players in groups:
            outcomes = {}
            for n in range(13, -1, -1):
                for seats in combinations_with_replacement(range(4), n):
                    won = tuple(seats.count(p) for p in range(4))
                    if n == 13:
                        if partner is not None:
                            u = vector[won[0] + won[2]]
                            result = (u, -u, u, -u)
                        else:
                            units = [0] * 4
                            for p in players or [2]:
                                units[p] = vector[won[p]]
                            result = tuple(4 * u - sum(units) for u in units)
                    else:
                        # Any seat could receive the next trick. A single
                        # unresolved child also makes this prefix unresolved.
                        children = {
                            outcomes[won[:p] + (won[p] + 1,) + won[p + 1 :]]
                            for p in range(4)
                        }
                        result = children.pop() if len(children) == 1 else None
                    outcomes[won] = result
                    args = (name, rules.TARGETS[name], won, 2, partner, players)
                    assert strategy.payouts_fixed(*args[:4], players) == (
                        result is not None
                    )
                    if result is not None:
                        assert strategy.score_game(*args)["score_changes"] == list(
                            result
                        )
                    if _wiezen_core is not None:
                        try:
                            _, actual = _wiezen_core.score_game_fast(*args)
                        except ValueError as exc:
                            assert result is None and "change settlement" in str(exc)
                        else:
                            assert tuple(actual) == result
