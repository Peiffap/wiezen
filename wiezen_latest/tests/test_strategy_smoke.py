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
