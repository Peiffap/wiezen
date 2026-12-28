import pytest

import strategy
from experiments import tournament_four_player


def test_tournaments_require_native_before_play(monkeypatch):
    monkeypatch.setattr(strategy, "_rust_core", None)
    with pytest.raises(RuntimeError, match="Rust"):
        tournament_four_player.play_game(0, 7, tournament_four_player.CONFIGS)


def test_four_player_redeal_and_simultaneous_play(monkeypatch):
    observed = []
    native = strategy._rust_core

    def auction(hands, dealer, turned, configs, game_seed):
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
    monkeypatch.setattr(strategy, "require_native", lambda: native)
    monkeypatch.setattr(strategy, "recommend", recommend)
    result = tournament_four_player.play_game(0, 7, tournament_four_player.CONFIGS)
    assert observed == [0, 1]
    assert result["dealer"] == 1 and result["redeals"] == 1
    assert result["miserie_players"] == [2, 0]
    assert len(result["played_records"]) == 4 * sum(result["tricks"]) < 52
    assert all(result["tricks"][p] > 0 for p in (2, 0))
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
        assert args[3] == "C2"
        assert troel == {"contract": "Troel", "declarer": 0}
        return dict(seat=args[6], action="Pass"), 0, 0

    monkeypatch.setattr(tournament_four_player, "_auction_decision", auction_decision)
    spec, bids, _, _ = tournament_four_player._auction(hands, 1, "C2", [{}] * 4, 0)
    assert len(bids) == 4
    assert spec["declaration"] == ("Troel", 0, 3)
    assert spec["forced_card"] == "SA" and spec["leader"] == 3
