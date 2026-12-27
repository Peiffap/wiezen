import strategy
from experiments import tournament, tournament_four_player, tournament_mc


class FirstLegalClient:
    def __init__(self, agent_id):
        self.agent_id = agent_id

    def choose(self, observation):
        assert observation["legal_cards"]
        assert set(observation["legal_cards"]).issubset(set(observation["hand"]))
        return observation["legal_cards"][0]


def test_public_prompt_contains_no_opponents_hidden_hands():
    hands = {p: set(strategy.DECK[p * 13 : (p + 1) * 13]) for p in range(4)}
    observation = tournament._public_observation(
        0, hands, [], [], [0, 0, 0, 0], "H", 0, {p: set() for p in range(4)}
    )
    assert "hand" in observation
    assert "opponent_hands" not in observation
    assert "hands" not in observation
    assert len(observation["hand"]) == 13


def test_agent_rotation_balances_monte_carlo_seat_and_llm_seats():
    mc_counts = [0] * 4
    llm_seat_counts = {f"LLM-{i}": [0] * 4 for i in range(1, 4)}
    for game in range(100):
        mc_seat = game % 4
        mc_counts[mc_seat] += 1
        for seat, identity in tournament.assign_agents(game, mc_seat).items():
            llm_seat_counts[identity][seat] += 1
    assert mc_counts == [25, 25, 25, 25]
    assert all(
        sum(count) == 100 and max(count) - min(count) <= 3
        for count in llm_seat_counts.values()
    )


def test_tournament_game_completes_and_scores_zero_sum():
    clients = {seat: FirstLegalClient(seat) for seat in (1, 2, 3)}
    result = tournament.play_game(
        game_index=2,
        seed=111,
        mc_seat=0,
        declarer=2,
        trump="S",
        clients=clients,
        mc_samples=1,
        mc_budget=0.01,
        opening_leader=3,
    )
    assert len(result["decisions"]) == 52
    assert sum(result["tricks_won"]) == 13
    assert sum(result["score_changes"]) == 0
    assert result["mc_calls"] == 13
    assert result["llm_fallbacks"] == 0


def test_mc_budget_agents_rotate_and_play_complete_game():
    horizons = [0.001, 0.002, 0.004, 0.008]
    result = tournament_mc.play_game(0, 12345, horizons)
    assert len(result["decisions"]) == 52
    assert sum(result["tricks_won"]) == 13
    assert sum(result["score_changes"]) == 0
    assert [sum(d["agent"] == a for d in result["decisions"]) for a in range(4)] == [
        13
    ] * 4
    assert all(d["chosen_card"] in d["legal_cards"] for d in result["decisions"])


def test_posthoc_auditor_compares_with_same_information_set():
    game = tournament_mc.play_game(0, 54321, [0.001] * 4)
    rows = tournament_mc.audit_games([game], 0.001, 777)
    assert len(rows) == 52
    assert all("reference_best" in row and "estimated_regret" in row for row in rows)


def test_four_player_redeal_and_simultaneous_play(monkeypatch):
    observed = []
    native = strategy._rust_core

    def auction(hands, dealer, turned, configs, native, game_seed):
        observed.append(dealer)
        spec = None
        if len(observed) == 2:
            spec = dict(
                contract="Miserie",
                declarer=2,
                partner=None,
                target=0,
                miserie_players=[2, 0],
                leader=2,
                trump=None,
                declaration=None,
                forced_card=None,
                turned_card=turned,
            )
        return spec, [], [0] * 4, [0] * 4

    def recommend(hand, played, records, trick, *args, **kwargs):
        assert kwargs["miserie_players"] == [2, 0]
        return [dict(card=min(strategy.legal_cards(hand, trick, None)), samples=1)]

    monkeypatch.setattr(tournament_four_player, "_auction", auction)
    monkeypatch.setattr(strategy, "recommend", recommend)
    result = tournament_four_player.play_game(
        0, 7, [{"engine": "python", "budget": 0.01}] * 4, native
    )
    assert observed == [0, 1]
    assert result["dealer"] == 1 and result["redeals"] == 1
    assert result["miserie_players"] == [2, 0]
    assert len(result["played_records"]) == 52
    assert sum(result["score_changes"]) == 0
    assert strategy._rust_core is native


def test_tournament_hides_troel_partner_until_resolution(monkeypatch):
    hands = {p: set(strategy.DECK[p * 13 : (p + 1) * 13]) for p in range(4)}
    for seat, give in [(1, "H2"), (2, "H3")]:
        ace = next(c for c in hands[seat] if c.endswith("A"))
        hands[seat].remove(ace)
        hands[0].add(ace)
        hands[0].remove(give)
        hands[seat].add(give)

    def auction_decision(*args, troel):
        assert args[4] == "C2"
        assert troel == {"contract": "Troel", "declarer": 0}
        return dict(seat=args[7], action="Pass"), 0, 0

    monkeypatch.setattr(tournament_four_player, "_auction_decision", auction_decision)
    spec, bids, _, _ = tournament_four_player._auction(
        hands, 1, "C2", [{}] * 4, None, 0
    )
    assert len(bids) == 4
    assert spec["declaration"] == ("Troel", 0, 3)
    assert spec["forced_card"] == "SA" and spec["leader"] == 3
