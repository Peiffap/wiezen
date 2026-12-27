import strategy


def _hand():
    return {f"H{rank}" for rank in strategy.RANKS}


def test_auction_tree_returns_ranked_initial_actions_with_shared_samples():
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2", time_budget=0.08, seed=7
    )
    assert rows
    assert rows[0]["expected_score"] >= rows[-1]["expected_score"]
    assert {row["action"] for row in rows} >= {"Pass", "Vraag", "Solo"}
    assert len({row["samples"] for row in rows}) == 1
    assert rows[0]["samples"] > 0


def test_join_tree_compares_pass_and_meegaan():
    rows = strategy.auction_tree_advice(
        _hand(), dealer=3, turned_card="D2",
        bids=[{"seat": 1, "action": "Vraag"},
              {"seat": 2, "action": "Pass"},
              {"seat": 3, "action": "Pass"}],
        phase="join_round", bid_order=[0, 1, 2, 3],
        time_budget=0.08, seed=8,
    )
    assert {row["action"] for row in rows} == {"Pass", "Meegaan"}
