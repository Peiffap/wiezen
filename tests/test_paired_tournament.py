import itertools
import json
from collections import Counter
from types import SimpleNamespace

import pytest

import strategy
from experiments import hindsight_audit, tournament_mc_paired


@pytest.mark.skipif(strategy._rust_core is None, reason="Needs Rust")
def test_rust_fixed_contract_and_both_review_modes(tmp_path):
    hands = [strategy.DECK[p * 13 : (p + 1) * 13] for p in range(4)]
    game = tournament_mc_paired.play_game(1, 0, 0, hands, range(4), [0.001] * 4, 17)
    assert len(game["decisions"]) == 52
    assert sum(game["tricks_won"]) == 13
    assert sum(game["score_changes"]) == 0
    assert Counter(d["agent"] for d in game["decisions"]) == {p: 13 for p in range(4)}
    original = tmp_path / "log.json"
    original.write_text(json.dumps({"games_detail": [game]}))
    game.pop("deck_id")
    game.pop("permutation_id")
    older = tmp_path / "unpaired.json"
    older.write_text(json.dumps({"games_detail": [game]}))
    result = tmp_path / "audit.json"
    tournament_mc_paired.run(
        SimpleNamespace(
            audit_existing=older, audit_seconds=0.001, seed=33, output=result
        )
    )
    audit = json.loads(result.read_text())["posthoc_audit"]
    assert len(audit) == 52 and all("estimated_regret" in row for row in audit)
    reviewed = json.loads(hindsight_audit.audit(original).read_text())
    assert len(reviewed["revealed_deal_hindsight"]["decisions"]) == 52


def test_all_24_hand_permutations_are_unique_and_balanced():
    permutations = list(itertools.permutations(range(4)))
    assert len(permutations) == 24
    assert len(set(permutations)) == 24
    # Across all permutations, every original 13-card partition occupies
    # every physical seat exactly six times.
    counts = Counter(
        (seat, partition)
        for permutation in permutations
        for seat, partition in enumerate(permutation)
    )
    assert set(counts.values()) == {6}
    assert len(counts) == 16


def test_agents_are_balanced_across_seats_and_original_hand_partitions():
    from experiments.tournament_mc_paired import balanced_agent_mapping

    permutations = list(itertools.permutations(range(4)))
    seat_counts = Counter()
    partition_counts = Counter()
    for game_index, permutation in enumerate(permutations):
        mapping = balanced_agent_mapping(game_index, permutation)
        for seat, partition in enumerate(permutation):
            agent = mapping[seat]
            seat_counts[(agent, seat)] += 1
            partition_counts[(agent, partition)] += 1
    assert set(seat_counts.values()) == {6}
    assert set(partition_counts.values()) == {6}


def test_declarer_roles_are_balanced():
    from experiments.tournament_mc_paired import DECLARER_SEATS, balanced_agent_mapping

    roles = [Counter() for _ in range(4)]
    for i, perm in enumerate(itertools.permutations(range(4))):
        seat = DECLARER_SEATS[i]
        agents = balanced_agent_mapping(i, perm)
        for counts, role in zip(
            roles, (seat, perm[seat], agents[seat], agents[(seat + 1) % 4])
        ):
            counts[role] += 1
    assert all(counts == {s: 6 for s in range(4)} for counts in roles)
