"""Cross-engine invariants with explicit expected outcomes."""

import random

import pytest

import rules
import strategy
from wiezen_core import _wiezen_core


@pytest.fixture(params=["python", "native"])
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


def test_multiple_miserie_values_are_personal(engine):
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
        time_budget_seconds=0.001,
    )
    assert len(rows) == 13
    assert all(
        r["expected_value"] == -21 and r["success_probability"] == 0 for r in rows
    )


def test_multiple_miserie_replay_uses_personal_settlement(monkeypatch):
    seen = []

    def observe(*args, **kwargs):
        assert kwargs["exhaust_candidates"] is True
        seen.append(kwargs["miserie_players"])
        return []

    monkeypatch.setattr(strategy, "recommend", observe)
    records = [(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)]
    review = strategy.analyse_recorded_game(
        dict(
            hand=strategy.DECK[:13],
            played_records=records,
            contract="Miserie",
            target=0,
            declarer=1,
            miserie_players=[1, 2, 3],
            trump=None,
        )
    )
    assert seen == [(1, 2, 3)] * 13
    assert all(row["utility"] == -21 for d in review for row in d["hindsight_ranking"])


def test_history_preserves_exact_scores_and_reconstructs_missing_settlements(engine):
    game = dict(
        contract="Troela", target=9, tricks_won=[7, 6, 0, 0], declarer=0, partner=1
    )
    assert strategy.cumulative_scores([game]) == [24, 24, -24, -24]
    saved = dict(score_changes=[35, -21, -21, 7])
    assert strategy.cumulative_scores([saved]) == [35, -21, -21, 7]


@pytest.mark.skipif(_wiezen_core is None, reason="Native extension not installed")
def test_native_policy_parity_across_auction_contracts(monkeypatch):
    """Compare per-seat results on identical deals, independent of auction RNG."""
    monkeypatch.setattr(strategy, "_rust_core", None)
    rng = random.Random(26)
    deck = sorted(rules.DECK)
    for i in range(24):
        rng.shuffle(deck)
        hands = {p: deck[13 * p : 13 * (p + 1)] for p in range(4)}
        declarer = i % 4
        for name, trump in [
            ("Piccolo", None),
            ("Miserie", None),
            ("Miserie op tafel", None),
            ("Solo", None),
            ("Solo slim", "H"),
            ("Abondance 10", "C"),
        ]:
            leader = (declarer + 1) % 4 if name in rules.MULTI else declarer
            expected = strategy.rollout(hands, leader, trump, rng, declarer, None, name)
            actual = _wiezen_core.rollout_fast(
                hands, leader, trump, declarer, None, name
            )
            assert list(actual) == expected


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
def test_partner_can_only_lead_the_forced_card(engine, name, opening):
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
        time_budget_seconds=0.001,
    )
    assert [r["card"] for r in rows] == [opening]


@pytest.mark.parametrize("name,opening", [("Troel", "SA"), ("Troela", "HQ")])
def test_forced_card_rollout_matches_candidate(engine, name, opening):
    target = rules.TARGETS[name]
    declarer = {"CA", "DA", "HA", *[f"D{r}" for r in rules.RANKS[:8]]}
    declarer.update({"SA", "HK"} if name == "Troela" else {"S2", "S3"})
    partner = {opening, *[f"C{r}" for r in rules.RANKS[:-1]]}
    rest = sorted(rules.DECK - declarer - partner)
    hands = {0: declarer, 1: partner, 2: rest[:13], 3: rest[13:]}
    rng = random.Random(93)
    result = strategy.rollout(hands, 1, opening[0], rng, 0, 1, name, target)
    expected = strategy._simulate_candidate_to_end(
        hands, opening, 1, [], [0] * 4, 1, opening[0], 0, 1, name
    )
    assert result == expected
    with pytest.raises(ValueError):
        strategy.rollout(hands, 0, opening[0], rng, 0, 1, name, target)


def test_overcalled_troel_still_constrains_ace_ownership(engine):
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
            time_budget_seconds=0.001,
        )


def test_overcalled_troel_uses_turned_card_and_anonymous_partner(engine):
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
        time_budget_seconds=0.001,
    )
    rows = strategy.recommend(**args, declaration=("Troel", 1, None))
    assert len(rows) == 13
    with pytest.raises(ValueError, match="anonymous"):
        strategy.recommend(**args, declaration=("Troel", 1, 0))


def test_defender_prefers_to_beat_the_declarer_after_showing_void(engine):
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
        samples=400,
        time_budget_seconds=0.001,
        exhaust_candidates=True,
    )
    assert len({r["samples"] for r in rows}) == 1
    assert all(r["samples"] >= 400 and not r["pruned_early"] for r in rows)
    assert all(
        r["positive_probability"] == 1 and r["expected_score"] == r["expected_value"]
        for r in rows
    )
    assert [
        (r["card"], r["expected_value"], r["success_probability"]) for r in rows
    ] == [("SA", 10, 0), ("S7", 8, 0)]


def test_replay_exposes_every_declarer_before_the_first_card(monkeypatch):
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
    public = []

    def record(*args, **kwargs):
        public.append((kwargs["open_hands"], kwargs["turned_card"]))
        return []

    monkeypatch.setattr(strategy, "recommend", record)
    strategy.analyse_recorded_game(game)
    exposed = {int(p): set(h) for p, h in game["open_hands"].items()}
    assert public[0] == (exposed, "S2")
    assert public[1] == ({1: exposed[1] - {"C2"}, 2: exposed[2] - {"D2"}}, "S2")
    assert public[-1] == ({1: {"CA"}, 2: {"DA"}}, "S2")
    game["played_records"][4] = (2, "H3")
    with pytest.raises(ValueError):
        strategy.analyse_recorded_game(game)


def test_fallback_sampler_preserves_conditioned_declaration():
    rng = random.Random(7)
    for name in ("Troel", "Troela"):
        draw = strategy._deal_sampler({}, [], [], {}, name, 1, 2)
        for _ in range(25):
            deal = draw(rng)
            assert all(len(h) == 13 for h in deal.values())
            assert set.union(*deal.values()) == rules.DECK
            assert rules.forced_card(deal, name, 1, 2) in deal[2]


def test_piccolo_seeks_exactly_one_trick():
    hand = {"HK", "H2"}
    args = (hand, [], None, 0, 0, None, "Piccolo")
    assert strategy._choose_card(*args, tricks_taken=0) == "HK"
    assert strategy._choose_card(*args, tricks_taken=1) == "H2"


def test_open_hands_required_and_used_for_first_trick(engine):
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
        time_budget_seconds=0.001,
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


def test_simulated_exchange_keeps_original_deal_and_allows_refusal():
    hands = {p: set(strategy.DECK[p * 13 : (p + 1) * 13]) for p in range(4)}
    hands[0].remove("H2")
    hands[1].remove("C2")
    hands[0].add("C2")
    hands[1].add("H2")
    spec = dict(contract="Miserie", declarer=0)
    swapped, exchange = strategy.simulate_exchange(hands, 0, "HQ", spec)
    assert exchange == ("HQ", "H2", 1)
    assert "HQ" in hands[0] and "H2" in hands[1]
    assert "HQ" in swapped[1] and "H2" in swapped[0]
    spec["miserie_players"] = [0, 1]
    assert strategy.simulate_exchange(hands, 0, "HQ", spec) == (hands, None)


def test_public_exchange_and_refusal_condition_recommendations(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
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
        time_budget_seconds=0.001,
        exchange=("HQ", "C2", 1),
        miserie_players=[0, 2],
        refused=[("D2", 2)],
    )
    seen = []

    def observe(deal, *args):
        seen.append((deal[1], deal[2]))
        return [0, 13, 0, 0]

    monkeypatch.setattr(strategy, "_simulate_candidate_to_end", observe)
    rows = strategy.recommend(**args)
    assert len(rows) == 13
    assert all("HQ" in owner and "D2" in refuser for owner, refuser in seen)
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, contract="Piccolo"))
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, refused=[("D2", 1)]))
    with pytest.raises(ValueError):
        strategy.recommend(**dict(args, hand=strategy.DECK[:13]))


def test_replay_preserves_public_exchange_and_refusal(monkeypatch):
    records = [(p, s + r) for r in rules.RANKS for p, s in enumerate(rules.SUITS)]
    seen = []

    def observe(*args, **kwargs):
        seen.append((kwargs["exchange"], kwargs["refused"]))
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
    )
    strategy.analyse_recorded_game(game)
    assert seen == [(game["exchange"], game["refused"])] * 13
    with pytest.raises(ValueError):
        strategy.analyse_recorded_game(dict(game, exchange=["D2", "S2", 1]))


def test_displaced_pass_does_not_downgrade_original_strength():
    deal = {p: strategy.DECK[p * 13 : (p + 1) * 13] for p in range(4)}
    bids = [dict(seat=0, action="Vraag"), dict(seat=1, action="Abondance 9", trump="C")]
    weight = strategy.bidding_likelihood(deal, [], bids, "H")
    assert weight == strategy.bidding_likelihood(
        deal, [], [*bids, dict(seat=0, action="Pass")], "H"
    )
    assert weight > strategy.bidding_likelihood(
        deal, [], [bids[0], dict(bids[1], trump="D")], "H"
    )
    assert (
        strategy.bidding_likelihood(
            deal, [], [dict(seat=0, action="Pass")], "H", base_contract="Troel"
        )
        == 1
    )


def test_first_bid_weights_solo_trump_and_no_trump():
    deal = {p: strategy.DECK[p * 13 : (p + 1) * 13] for p in range(4)}

    def weight(action, suit):
        return strategy.bidding_likelihood(
            deal, [], [dict(seat=0, action=action, trump=suit)], "H"
        )

    assert weight("Solo", "H") > weight("Solo", None)
    assert weight("Solo", "H") == weight("Solo slim", None)


def test_likelihood_uses_only_pre_exchange_hand():
    before = {p: set(strategy.DECK[p * 13 : (p + 1) * 13]) for p in range(4)}
    after = {p: cards.copy() for p, cards in before.items()}
    after[0].remove("HA")
    after[1].remove("C2")
    after[0].add("C2")
    after[1].add("HA")
    bids = [dict(seat=1, action="Pass"), dict(seat=0, action="Miserie")]
    expected = strategy.bidding_likelihood(before, [], bids, "H")
    assert expected != strategy.bidding_likelihood(after, [], bids, "H")
    after[1].remove("HA")
    assert expected == strategy.bidding_likelihood(
        after, [(1, "HA")], bids, "H", dealer=0, exchange=("HA", "C2", 1)
    )


@pytest.mark.parametrize(
    "contract, players, points",
    [
        ("Miserie", [1, 2], 0),
        ("Piccolo", [1, 2, 3], 15),
    ],
)
def test_bystander_probability_requires_strictly_positive_settlement(
    engine, contract, players, points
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
        time_budget_seconds=0.001,
    )
    assert row["expected_score"] == points
    assert row["positive_probability"] == int(points > 0)


@pytest.mark.skipif(_wiezen_core is None, reason="Native extension not installed")
def test_native_replay_including_exchange_has_no_python_simulation(monkeypatch):
    assert strategy.require_native() is _wiezen_core

    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected Python simulation")

    for name in ("_simulate_candidate_to_end", "_deal_sampler", "_individual_changes"):
        monkeypatch.setattr(strategy, name, forbidden)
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
    updates = []
    rows = strategy.analyse_recorded_game(
        game,
        time_budget_per_move=0.001,
        progress=lambda done, total: updates.append((done, total)),
    )
    assert updates == [(n, 13) for n in range(1, 14)]
    for row in rows:
        assert row["chosen_expected_score"] == pytest.approx(-14)
        assert row["best_expected_score"] == pytest.approx(-14)
        assert (
            row["chosen_positive_probability"] == row["best_positive_probability"] == 0
        )
        assert row["score_gap"] == pytest.approx(0)
        assert row["hindsight_gap"] == 0
        assert row["chosen_hindsight_score"] == row["best_hindsight_score"] == -14
        assert all(r["score"] == -14 for r in row["hindsight_ranking"])


@pytest.mark.skipif(_wiezen_core is None, reason="Native extension not installed")
@pytest.mark.parametrize("name", sorted(rules.MULTI))
def test_native_multiplayer_rollout_and_candidate_parity(monkeypatch, name):
    rng = random.Random(26)
    deck = sorted(rules.DECK)
    for players in ([2, 0], [3, 0, 1]):
        rng.shuffle(deck)
        hands = {p: deck[13 * p : 13 * (p + 1)] for p in range(4)}
        play = dict(
            first_leader=0,
            trump=None,
            declarer=players[0],
            contract=name,
            miserie_players=players,
        )
        compare = dict(
            hands=hands,
            legal=hands[0],
            trick=[],
            tricks_won=[0] * 4,
            leader=0,
            trump=None,
            declarer=players[0],
            partner=None,
            contract=name,
            target=rules.TARGETS[name],
            multi=players,
        )
        monkeypatch.setattr(strategy, "_rust_core", None)
        expected = strategy.rollout(hands, **play)
        ranked = strategy._hindsight_ranking(**compare)
        monkeypatch.setattr(strategy, "_rust_core", _wiezen_core)
        assert strategy.rollout(hands, **play) == expected
        assert strategy._hindsight_ranking(**compare) == ranked


def test_replay_progress_and_actor_point_gaps(engine, monkeypatch):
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

    def rank(remaining, *args, **kwargs):
        return [
            dict(
                card=card,
                expected_value=i,
                expected_score=3 * i,
                positive_probability=1.0,
            )
            for i, card in reversed(
                list(enumerate(sorted(remaining, key=strategy.DECK.index)))
            )
        ]

    monkeypatch.setattr(strategy, "recommend", rank)
    updates = []
    first, *_, last = strategy.analyse_recorded_game(
        game, progress=lambda done, total: updates.append((done, total))
    )
    assert updates == [(n, 13) for n in range(1, 14)]
    assert first["regret_estimate"] == 12
    assert first["score_gap"] == first["best_expected_score"] == 36
    assert first["chosen_expected_score"] == 0
    assert first["chosen_hindsight_score"] == first["best_hindsight_score"] == 75
    assert first["hindsight_gap"] == last["score_gap"] == 0


def test_open_miserie_continuation_leaves_declarer_on_lead(engine):
    # The last defender should let the exposed king take the trick. All
    # players must still play out the final trick after the contract fails.
    rows = strategy._hindsight_ranking(
        {0: ["CK", "H2"], 1: ["C7", "H3"], 2: ["CQ", "H4"], 3: ["C4", "CA"]},
        ["CK"],
        [],
        [0, 11, 0, 0],
        0,
        None,
        0,
        None,
        "Miserie op tafel",
        0,
        (),
    )
    assert rows[0]["tricks_won"] == [1, 11, 1, 0]
    assert rows[0]["score"] == -42


def test_private_cards_do_not_reach_the_open_miserie_policy(monkeypatch):
    visible = []

    def inspect(hand, player, trick, public, won):
        visible.append(public)
        return next(iter(hand))

    monkeypatch.setattr(strategy, "_open_miserie_card", inspect)
    hands = {0: {"S3", "C6"}, 1: {"H2", "S2"}, 2: {"C9", "D6"}, 3: {"D4", "H3"}}
    for contract in ("Piccolo", "Miserie", "Miserie op tafel"):
        context = strategy._policy_context(1, None, contract, [1, 2])
        strategy._policy_card(hands, 0, [], None, 1, None, contract, context, [0] * 4)
    assert visible == [{1: hands[1], 2: hands[2]}]
