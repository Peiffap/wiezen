import random
import strategy


def test_full_games_are_legal_and_complete():
    for seed in range(25):
        rng = random.Random(seed)
        deck = strategy.DECK[:]
        rng.shuffle(deck)
        hands = {p: set(deck[p * 13:(p + 1) * 13]) for p in range(4)}
        won = [0] * 4
        leader = seed % 4
        for _ in range(13):
            trick = []
            for offset in range(4):
                p = (leader + offset) % 4
                legal = strategy.legal_cards(hands[p], trick, 'H')
                card = strategy._choose_card(hands[p], trick, 'H', rng, p, 0, 2,
                                             'Vraag + meegaan', 8)
                assert card in legal
                hands[p].remove(card)
                trick.append((p, card))
            leader = strategy.trick_winner(trick, 'H')
            won[leader] += 1
        assert sum(won) == 13
        assert all(not hand for hand in hands.values())


def test_sampled_deals_respect_voids_and_card_conservation():
    rng = random.Random(12)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13:(p + 1) * 13]) for p in range(4)}
    played_records = []
    played = set()
    voids = {p: set() for p in range(4)}
    leader = 0
    for _ in range(4):
        trick = []
        for offset in range(4):
            p = (leader + offset) % 4
            card = rng.choice(strategy.legal_cards(hands[p], trick, 'S'))
            if trick and card[0] != trick[0][1][0]:
                voids[p].add(trick[0][1][0])
            hands[p].remove(card)
            played.add(card)
            played_records.append((p, card))
            trick.append((p, card))
        leader = strategy.trick_winner(trick, 'S')
    deal = strategy.sample_deal({leader: hands[leader]}, played, played_records,
                                voids, rng)
    assert deal is not None
    assert set.union(*deal.values()) | played == set(strategy.DECK)
    for p in range(4):
        assert not any(card[0] in voids[p] for card in deal[p])


def test_candidate_evaluation_simulates_the_entire_hand():
    rng = random.Random(2026)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13:(p + 1) * 13]) for p in range(4)}

    # Play three complete tricks, then one card of the fourth trick.
    played_records = []
    played = set()
    won = [0] * 4
    leader = 0
    for _ in range(3):
        trick = []
        for offset in range(4):
            p = (leader + offset) % 4
            card = rng.choice(strategy.legal_cards(hands[p], trick, 'H'))
            hands[p].remove(card)
            played.add(card)
            played_records.append((p, card))
            trick.append((p, card))
        leader = strategy.trick_winner(trick, 'H')
        won[leader] += 1

    # User/seat 0 is next to play; enter a partial trick led by seat 0.
    leader = 0
    first = rng.choice(strategy.legal_cards(hands[leader], [], 'H'))
    hands[leader].remove(first)
    played.add(first)
    played_records.append((leader, first))
    partial = [(leader, first)]
    actor = 1
    candidate = rng.choice(strategy.legal_cards(hands[actor], partial, 'H'))

    deal = {p: set(hands[p]) for p in range(4)}
    # The current trick's first card is already removed from the sampled hands.
    result = strategy._simulate_candidate_to_end(
        deal, candidate, actor, partial, won, leader, 'H', rng,
        declarer=0, partner=2, contract='Vraag + meegaan', target=8)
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


def test_bidding_advice_returns_ranked_contract_estimates():
    hand = {"HA", "HK", "HQ", "HJ", "H10", "H9", "CA", "CK", "CQ", "DA", "DK", "S2", "C2"}
    advice = strategy.bidding_advice(hand, trump="H", dealer=3, samples=2, time_budget=0.5, min_samples=8)
    assert advice
    assert advice[0]["expected_value"] >= advice[-1]["expected_value"]
    assert any(item["contract"] == "Vraag alleen (turned-up trump)" for item in advice)
    assert all(0 <= item["success_probability"] <= 1 for item in advice)


def test_bidding_advice_respects_fixed_vraag_trump_and_troel_overcalls():
    hand = {"HA", "HK", "HQ", "HJ", "H10", "H9", "CA", "CK", "CQ", "DA", "DK", "S2", "C2"}
    advice = strategy.bidding_advice(
        hand, trump="D", turned_card="D7", dealer=3,
        time_budget=0.5, min_samples=8, seed=7,
    )
    names = [item["contract"] for item in advice]
    assert "Vraag alleen (turned-up trump)" in names
    assert not any(name.startswith("Vraag") and name != "Vraag alleen (turned-up trump)" for name in names)
    assert all("(D)" not in name for name in names if name.startswith("Vraag"))
    assert any(name.startswith("Abondance") and "(H)" in name for name in names)
    assert any(name.startswith("Solo slim (D") for name in names)

    overcalls = strategy.bidding_advice(
        hand, trump=None, dealer=3, turned_card=None,
        time_budget=0.5, min_samples=8, seed=7, troel_overcall=True,
    )
    overcall_names = [item["contract"] for item in overcalls]
    assert not any(name.startswith(("Vraag", "Piccolo", "Miserie (")) for name in overcall_names)
    assert "Miserie op tafel" in overcall_names
    assert any(name.startswith("Abondance 11") for name in overcall_names)
    assert not any(name.startswith("Abondance 9") or name.startswith("Abondance 10") for name in overcall_names)
    assert not any(name.startswith("Solo slim") for name in overcall_names)


def test_second_chance_cycles_back_to_earlier_passers():
    order = [1, 2, 3, 0]
    bids = [
        {"seat": 1, "action": "Pass"},
        {"seat": 2, "action": "Pass"},
        {"seat": 3, "action": "Pass"},
        {"seat": 0, "action": "Vraag"},
    ]
    assert strategy.second_chance_join_order(order, bids) == [1, 2, 3]


def test_second_chance_starts_after_asker_and_skips_non_passers():
    order = [1, 2, 3, 0]
    bids = [
        {"seat": 1, "action": "Pass"},
        {"seat": 2, "action": "Vraag"},
        {"seat": 3, "action": "Pass"},
        {"seat": 0, "action": "Pass"},
    ]
    assert strategy.second_chance_join_order(order, bids) == [3, 0, 1]


def test_posthoc_analysis_reconstructs_all_user_moves_and_hindsight():
    rng = random.Random(44)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13:(p + 1) * 13]) for p in range(4)}
    original_user_hand = sorted(hands[0])
    records = []
    leader = 1
    trump = "H"
    for _ in range(13):
        trick = []
        for offset in range(4):
            player = (leader + offset) % 4
            card = strategy._choose_card(hands[player], trick, trump, rng, player,
                                         0, 2, "Vraag + meegaan", 8)
            hands[player].remove(card)
            trick.append((player, card))
            records.append((player, card))
        leader = strategy.trick_winner(trick, trump)
    game = {
        "hand": original_user_hand, "played_records": records,
        "contract": "Vraag + meegaan", "declarer": 0, "partner": 2,
        "trump": trump, "target": 8, "opening_leader": 1, "bids": [],
    }
    analysis = strategy.analyse_recorded_game(game, time_budget_per_move=0.1)
    assert len(analysis) == 13
    assert all(item["hindsight_ranking"] for item in analysis)
    assert all(item["chosen_card"] in {r["card"] for r in item["recommendations"]}
               for item in analysis)


def test_automatic_score_calculation_for_partnership_vraag():
    # Exactly eight partnership tricks: +2 per opponent, doubled for each
    # member of the declaring partnership under the table's settlement.
    result = strategy.score_game('Vraag + meegaan', 8, [4, 4, 3, 2], 0, 1)
    assert result['utility_per_opponent'] == 2
    assert result['score_changes'] == [4, 4, -4, -4]
    assert sum(result['score_changes']) == 0


def test_automatic_score_calculation_for_solo_contracts():
    vraag = strategy.score_game('Vraag alleen', 5, [5, 3, 3, 2], 0)
    assert vraag['utility_per_opponent'] == 2
    assert vraag['score_changes'] == [6, -2, -2, -2]

    miserie = strategy.score_game('Miserie', 0, [0, 5, 4, 4], 0)
    assert miserie['score_changes'] == [21, -7, -7, -7]

    open_miserie = strategy.score_game('Miserie op tafel', 0, [0, 5, 4, 4], 0)
    assert open_miserie['score_changes'] == [42, -14, -14, -14]

    solo = strategy.score_game('Solo', 13, [13, 0, 0, 0], 0)
    assert solo['score_changes'] == [75, -25, -25, -25]


def test_abondance_and_piccolo_scoring():
    abondance = strategy.score_game('Abondance 10', 10, [10, 1, 1, 1], 0)
    assert abondance['utility_per_opponent'] == 7
    assert abondance['score_changes'] == [21, -7, -7, -7]

    piccolo = strategy.score_game('Piccolo', 1, [1, 4, 4, 4], 0)
    assert piccolo['score_changes'] == [15, -5, -5, -5]


def test_cumulative_scores_rebuild_and_legacy_migration():
    history = [
        {'contract': 'Vraag + meegaan', 'target': 8, 'tricks_won': [4, 4, 3, 2],
         'declarer': 0, 'partner': 1, 'score_changes': [4, 4, -4, -4]},
        {'contract': 'Vraag alleen', 'target': 5, 'tricks_won': [5, 3, 3, 2],
         'declarer': 2, 'partner': None, 'points_per_opponent': 2},
    ]
    assert strategy.cumulative_scores(history) == [2, 2, 2, -6]


def test_all_tricks_in_vraag_partnership_doubles_settlement():
    result = strategy.score_game('Vraag + meegaan', 8, [7, 6, 0, 0], 0, 1)
    assert result['utility_per_opponent'] == 14
    assert result['score_changes'] == [28, 28, -28, -28]


def test_tournament_harness_completes_game_with_legal_agent_moves():
    import tournament

    clients = {}
    for seat in range(4):
        if seat == 0:
            continue  # Monte Carlo seat
        client = tournament.DemoLLMClient()
        client.agent_id = seat
        clients[seat] = client
    result = tournament.play_game(
        game_index=0, seed=73, mc_seat=0, declarer=1, trump="H",
        clients=clients, mc_samples=1, mc_budget=0.01, opening_leader=1)
    assert sum(result["tricks_won"]) == 13
    assert len(result["decisions"]) == 52
    assert result["mc_calls"] == 13
    assert len(result["score_changes"]) == 4
    assert sum(result["score_changes"]) == 0


def test_contract_utility_normalizes_named_abondance_contracts_everywhere():
    # The live recommendation path passes the full bid label, not just the
    # family name. A 7- or 8-trick result must never count as Abondance 9 success.
    assert strategy.contract_utility('Abondance 9', 9, 7, 7) == -4
    assert strategy.contract_utility('Abondance 9', 9, 8, 8) == -4
    assert strategy.contract_utility('Abondance 9', 9, 9, 9) == 4
    assert strategy.contract_utility('Abondance 10', 10, 9, 9) == -7
    assert strategy.contract_utility('Abondance 10', 10, 10, 10) == 7
    assert strategy.contract_utility('Abondance 11 (H)', 11, 10, 10) == -8
    assert strategy.contract_utility('Abondance 11 (H)', 11, 11, 11) == 8
    assert strategy.contract_utility('Abondance 12 (S)', 12, 12, 12) == 9


def test_contract_utility_rejects_unknown_labels_instead_of_using_generic_fallback():
    import pytest
    with pytest.raises(ValueError, match='Unsupported Wiezen contract'):
        strategy.contract_utility('Abondance 9 (H) typo', 9, 7, 7)
    with pytest.raises(ValueError, match='Unsupported Wiezen contract'):
        strategy.contract_utility('Unknown contract', 0, 7, 7)
    with pytest.raises(ValueError, match='Unsupported Abondance target'):
        strategy.contract_utility('Abondance', 8, 8, 8)


def test_named_contract_labels_score_consistently_with_family_labels():
    named = strategy.score_game('Abondance 9', 9, [7, 2, 2, 2], 0)
    family = strategy.score_game('Abondance', 9, [7, 2, 2, 2], 0)
    assert {k: v for k, v in named.items() if k != 'contract'} == {
        k: v for k, v in family.items() if k != 'contract'
    }
    assert named['utility_per_opponent'] == -4
    assert named['score_changes'] == [-12, 4, 4, 4]


def test_troel_all_tricks_uses_special_settlement():
    result = strategy.contract_utility('Troel', 8, 13, 7)
    assert result == 20


def test_troel_all_tricks_settlement_is_zero_sum():
    result = strategy.score_game('Troel', 8, [7, 6, 0, 0], 0, 1)
    assert result['utility_per_opponent'] == 20
    assert result['score_changes'] == [40, 40, -40, -40]
    assert sum(result['score_changes']) == 0
