import random

import pytest

import strategy

native = pytest.mark.skipif(
    strategy._rust_core is None, reason="Native extension not installed"
)


def test_full_games_are_legal_and_complete():
    for seed in range(25):
        rng = random.Random(seed)
        deck = strategy.DECK[:]
        rng.shuffle(deck)
        hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}
        won = [0] * 4
        leader = seed % 4
        for _ in range(13):
            trick = []
            for offset in range(4):
                p = (leader + offset) % 4
                legal = strategy.legal_cards(hands[p], trick, "H")
                expected = {c for c in hands[p] if trick and c[0] == trick[0][1][0]}
                assert set(legal) == (expected or hands[p])
                card = rng.choice(legal)
                hands[p].remove(card)
                trick.append((p, card))
            leader = strategy.trick_winner(trick, "H")
            won[leader] += 1
        assert sum(won) == 13
        assert all(not hand for hand in hands.values())


@native
def test_sampled_deals_respect_voids_and_card_conservation():
    rng = random.Random(12)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}
    played_records = []
    played = set()
    voids = {p: set() for p in range(4)}
    leader = 0
    for _ in range(4):
        trick = []
        for offset in range(4):
            p = (leader + offset) % 4
            card = rng.choice(strategy.legal_cards(hands[p], trick, "S"))
            if trick and card[0] != trick[0][1][0]:
                voids[p].add(trick[0][1][0])
            hands[p].remove(card)
            played.add(card)
            played_records.append((p, card))
            trick.append((p, card))
        leader = strategy.trick_winner(trick, "S")
    samples = strategy.require_native().sample_deals_fast(
        {leader: sorted(hands[leader])},
        sorted(played),
        played_records,
        {p: sorted(suits) for p, suits in voids.items()},
        8,
        12,
    )
    assert len(samples) == 8
    for deal in samples:
        assert set(deal[leader]) == hands[leader]
        assert set().union(*deal.values()) | played == set(strategy.DECK)
        for p in range(4):
            assert len(deal[p]) == 9
            assert not any(card[0] in voids[p] for card in deal[p])


@native
def test_candidate_evaluation_simulates_the_entire_hand():
    rng = random.Random(2026)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}

    # Play three complete tricks, then one card of the fourth trick.
    played_records = []
    played = set()
    won = [0] * 4
    leader = 0
    for _ in range(3):
        trick = []
        for offset in range(4):
            p = (leader + offset) % 4
            card = rng.choice(strategy.legal_cards(hands[p], trick, "H"))
            hands[p].remove(card)
            played.add(card)
            played_records.append((p, card))
            trick.append((p, card))
        leader = strategy.trick_winner(trick, "H")
        won[leader] += 1

    first = rng.choice(strategy.legal_cards(hands[leader], [], "H"))
    hands[leader].remove(first)
    played.add(first)
    played_records.append((leader, first))
    partial = [(leader, first)]
    actor = (leader + 1) % 4
    candidate = rng.choice(strategy.legal_cards(hands[actor], partial, "H"))

    deal = {p: set(hands[p]) for p in range(4)}
    # The current trick's first card is already removed from the sampled hands.
    result = strategy.require_native().evaluate_candidates_fast(
        [{p: sorted(h) for p, h in deal.items()}],
        [candidate],
        actor,
        partial,
        won,
        leader,
        "H",
        0,
        2,
        "Vraag + meegaan",
        8,
    )[0][0]
    assert sum(result) == 13
    assert sum(map(len, deal.values())) == 39  # input deal is not mutated


def test_optimized_trick_winner_matches_reference():
    rng = random.Random(991)

    def reference(trick, trump):
        lead = trick[0][1][0]

        def key(item):
            _, card = item
            tier = 2 if trump and card[0] == trump else 1 if card[0] == lead else 0
            return tier, strategy.RV[card[1:]]

        return max(trick, key=key)[0]

    for _ in range(5000):
        cards = rng.sample(strategy.DECK, 4)
        trick = [(seat, card) for seat, card in enumerate(cards)]
        trump = rng.choice([None, *strategy.SUITS])
        assert strategy.trick_winner(trick, trump) == reference(trick, trump)


@native
def test_auction_advice_uses_turned_trump_and_ranks_logical_actions():
    hand = set(strategy.DECK[:13])
    rows = strategy.auction_tree_advice(
        hand, dealer=3, turned_card="D7", time_budget=0.15, seed=7
    )
    assert rows == sorted(
        rows,
        key=lambda row: (row["confirmed"] is not False, row["expected_score"]),
        reverse=True,
    )
    if rows[0]["confirmed"]:
        assert sum(r["confirmed"] for r in rows) == 4
        assert next(r for r in rows if r["action"] == "Pass")["confirmed"]
        assert (
            rows[0]["evaluated_samples"]
            == rows[0]["initial_samples"] + rows[0]["samples"]
        )
    assert all(0 <= row["success_probability"] <= 1 for row in rows)
    for action in ("Vraag", "Solo slim"):
        assert [row["trump"] for row in rows if row["action"] == action] == ["D"]
    assert {row["trump"] for row in rows if row["action"] == "Abondance 9"} == set(
        strategy.SUITS
    )


@native
def test_troel_overcalls_include_no_trump_solo_and_turned_solo_slim():
    hand = set(strategy.DECK[:13]) - {"H2", "H3"} | {"CA", "DA"}
    rows = strategy.auction_tree_advice(
        hand,
        dealer=3,
        turned_card="D7",
        time_budget=0.15,
        seed=7,
        troel_overcall=True,
        base_contract="Troel",
        base_declarer=0,
    )
    assert {(row["action"], row["trump"]) for row in rows} == {
        ("Pass", None),
        ("Miserie op tafel", None),
        ("Solo slim", "D"),
        ("Solo", None),
        *(("Solo", suit) for suit in strategy.SUITS),
    }


@native
def test_posthoc_analysis_reconstructs_all_user_moves_and_hindsight():
    rng = random.Random(44)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}
    original_user_hand = sorted(hands[0])
    records = []
    leader = 1
    trump = "H"
    for _ in range(13):
        trick = []
        for offset in range(4):
            player = (leader + offset) % 4
            card = rng.choice(sorted(strategy.legal_cards(hands[player], trick, trump)))
            hands[player].remove(card)
            trick.append((player, card))
            records.append((player, card))
        leader = strategy.trick_winner(trick, trump)
    game = {
        "hand": original_user_hand,
        "played_records": records,
        "contract": "Vraag + meegaan",
        "declarer": 0,
        "partner": 2,
        "trump": trump,
        "target": 8,
        "opening_leader": 1,
        "bids": [],
    }
    analysis = strategy.analyse_recorded_game(game, time_budget_per_move=0.1)
    assert len(analysis) == 13
    assert all(item["hindsight_ranking"] for item in analysis)
    assert all(
        item["chosen_card"] in {r["card"] for r in item["recommendations"]}
        for item in analysis
    )


def test_automatic_score_calculation_for_partnership_vraag():
    result = strategy.score_game("Vraag + meegaan", 8, [4, 4, 3, 2], 0, 1)
    assert result["utility_per_opponent"] == 2
    assert result["score_changes"] == [2, 2, -2, -2]
    assert sum(result["score_changes"]) == 0


def test_automatic_score_calculation_for_solo_contracts():
    vraag = strategy.score_game("Vraag alleen", 5, [5, 3, 3, 2], 0)
    assert vraag["utility_per_opponent"] == 2
    assert vraag["score_changes"] == [6, -2, -2, -2]

    miserie = strategy.score_game("Miserie", 0, [0, 5, 4, 4], 0)
    assert miserie["score_changes"] == [21, -7, -7, -7]

    open_miserie = strategy.score_game("Miserie op tafel", 0, [0, 5, 4, 4], 0)
    assert open_miserie["score_changes"] == [42, -14, -14, -14]

    solo = strategy.score_game("Solo", 13, [13, 0, 0, 0], 0)
    assert solo["score_changes"] == [75, -25, -25, -25]


def test_abondance_and_piccolo_scoring():
    abondance = strategy.score_game("Abondance 10", 10, [10, 1, 1, 1], 0)
    assert abondance["utility_per_opponent"] == 6
    assert abondance["score_changes"] == [18, -6, -6, -6]

    piccolo = strategy.score_game("Piccolo", 1, [1, 4, 4, 4], 0)
    assert piccolo["score_changes"] == [15, -5, -5, -5]


def test_cumulative_scores_rebuild():
    history = [
        {
            "contract": "Vraag + meegaan",
            "target": 8,
            "tricks_won": [4, 4, 3, 2],
            "declarer": 0,
            "partner": 1,
            "score_changes": [4, 4, -4, -4],
        },
        {
            "contract": "Vraag alleen",
            "target": 5,
            "tricks_won": [3, 3, 5, 2],
            "declarer": 2,
            "partner": None,
        },
    ]
    assert strategy.cumulative_scores(history) == [2, 2, 2, -6]


def test_all_tricks_in_vraag_partnership_doubles_settlement():
    result = strategy.score_game("Vraag + meegaan", 8, [7, 6, 0, 0], 0, 1)
    assert result["utility_per_opponent"] == 14
    assert result["score_changes"] == [14, 14, -14, -14]


@native
def test_tournament_harness_completes_game_with_legal_agent_moves():
    from experiments import tournament

    clients = {}
    for seat in range(4):
        if seat == 0:
            continue  # Monte Carlo seat
        client = tournament.DemoLLMClient()
        client.agent_id = seat
        clients[seat] = client
    result = tournament.play_game(
        game_index=0,
        seed=73,
        mc_seat=0,
        declarer=1,
        trump="H",
        clients=clients,
        mc_samples=1,
        mc_budget=0.1,
        opening_leader=1,
    )
    assert sum(result["tricks_won"]) == 13
    assert len(result["decisions"]) == 52
    assert result["mc_calls"] == 13
    assert len(result["score_changes"]) == 4
    assert sum(result["score_changes"]) == 0


def test_contract_utility_normalizes_named_abondance_contracts_everywhere():
    # The live recommendation path passes the full bid label, not just the
    # family name. A 7- or 8-trick result must never count as Abondance 9 success.
    assert strategy.contract_utility("Abondance 9", 9, 7, 7) == -5
    assert strategy.contract_utility("Abondance 9", 9, 8, 8) == -5
    assert strategy.contract_utility("Abondance 9", 9, 9, 9) == 5
    assert strategy.contract_utility("Abondance 10", 10, 9, 9) == -6
    assert strategy.contract_utility("Abondance 10", 10, 10, 10) == 6
    assert strategy.contract_utility("Abondance 11 (H)", 11, 10, 10) == -8
    assert strategy.contract_utility("Abondance 11 (H)", 11, 11, 11) == 8
    assert strategy.contract_utility("Abondance 12 (S)", 12, 12, 12) == 9


def test_contract_utility_rejects_unknown_labels_instead_of_using_generic_fallback():
    import pytest

    with pytest.raises(ValueError, match="Unsupported Wiezen contract"):
        strategy.contract_utility("Abondance 9 (H) typo", 9, 7, 7)
    with pytest.raises(ValueError, match="Unsupported Wiezen contract"):
        strategy.contract_utility("Unknown contract", 0, 7, 7)
    with pytest.raises(ValueError, match="Unsupported Abondance target"):
        strategy.contract_utility("Abondance", 8, 8, 8)


def test_named_contract_labels_score_consistently_with_family_labels():
    named = strategy.score_game("Abondance 9", 9, [7, 2, 2, 2], 0)
    family = strategy.score_game("Abondance", 9, [7, 2, 2, 2], 0)
    assert {k: v for k, v in named.items() if k != "contract"} == {
        k: v for k, v in family.items() if k != "contract"
    }
    assert named["utility_per_opponent"] == -5
    assert named["score_changes"] == [-15, 5, 5, 5]


def test_troel_all_tricks_uses_special_settlement():
    result = strategy.contract_utility("Troel", 8, 13, 7)
    assert result == 28


def test_troel_all_tricks_settlement_is_zero_sum():
    result = strategy.score_game("Troel", 8, [7, 6, 0, 0], 0, 1)
    assert result["utility_per_opponent"] == 28
    assert result["score_changes"] == [28, 28, -28, -28]
    assert sum(result["score_changes"]) == 0
