"""Partial records are valid precisely when every remaining payout is known."""

import pytest

import rules
import strategy


@pytest.mark.parametrize(
    "name,target,won,players",
    [
        ("Abondance 9", 9, [9, 0, 0, 0], None),
        ("Abondance 9", 9, [0, 5, 0, 0], None),
        ("Solo", 13, [0, 1, 0, 0], None),
        ("Solo slim", 13, [0, 0, 1, 0], None),
        ("Piccolo", 1, [2, 1, 2, 2], [0, 2, 3]),
        ("Miserie", 0, [1, 0, 0, 0], None),
        ("Miserie op tafel", 0, [1, 1, 0, 0], [0, 1]),
    ],
)
def test_settled_prefix_matches_all_extreme_finishes(
    monkeypatch, name, target, won, players
):
    def score(totals):
        return strategy.score_game(name, target, totals, 0, miserie_players=players)[
            "score_changes"
        ]

    points = score(won)
    for p in range(4):
        finish = won.copy()
        finish[p] += 13 - sum(won)
        assert score(finish) == points
    monkeypatch.setattr(strategy, "_rust_core", None)
    assert score(won) == points


@pytest.mark.parametrize(
    "name,target,won,partner,players",
    [
        ("Abondance 9", 9, [8, 4, 0, 0], None, None),
        ("Piccolo", 1, [1, 9, 0, 0], None, None),
        ("Miserie", 0, [1, 0, 4, 0], None, [0, 1]),
        ("Vraag alleen", 5, [8, 4, 0, 0], None, None),
        ("Vraag + meegaan", 8, [8, 4, 0, 0], 2, None),
        ("Troel", 8, [9, 0, 1, 0], 1, None),
        ("Troela", 9, [9, 0, 1, 0], 1, None),
    ],
)
def test_unsettled_short_record_rejected(name, target, won, partner, players):
    with pytest.raises(ValueError, match="change settlement"):
        strategy.score_game(name, target, won, 0, partner, players)
    if strategy._rust_core:
        with pytest.raises(ValueError, match="change settlement"):
            strategy.require_native().score_game_fast(
                name, target, won, 0, partner, players
            )


def test_partial_review_checks_settlement_and_keeps_unknown_cards_hidden(monkeypatch):
    monkeypatch.setattr(strategy, "require_native", lambda: None)
    monkeypatch.setattr(strategy, "recommend", lambda *a, **kw: [])
    record = dict(
        contract="Miserie",
        declarer=0,
        target=0,
        hand=list(rules.HEARTS),
        dealer=3,
        turned_card="S3",
        played_records=list(enumerate(["H2", "C2", "D2", "S2"])),
    )
    progress = []
    [row] = strategy.analyse_recorded_game(
        record, progress=lambda *args: progress.append(args)
    )
    assert progress == [(1, 1)] and row["chosen_card"] == "H2"
    assert row["hindsight_ranking"] == [] and row["hindsight_gap"] is None
    with pytest.raises(ValueError, match="change settlement"):
        strategy.analyse_recorded_game(dict(record, declarer=1))
    with pytest.raises(ValueError, match="ownership"):
        strategy.analyse_recorded_game(dict(record, turned_card="C2"))


@pytest.mark.skipif(strategy._rust_core is None, reason="Native extension required")
def test_already_failed_miserie_needs_no_deals():
    records = list(enumerate(["H2", "C2", "D2", "S2"]))
    rows = strategy.recommend(
        set(rules.HEARTS) - {"H2"},
        {c for p, c in records},
        records,
        [],
        [1, 0, 0, 0],
        0,
        0,
        None,
        {0: set(), 1: {"H"}, 2: {"H"}, 3: {"H"}},
        contract="Miserie",
        target=0,
        declarer=0,
        dealer=3,
        turned_card="S3",
    )
    assert len(rows) == 12
    assert all(
        r["expected_score"] == -21
        and r["samples"] == 0
        and r["positive_probability"] == 0
        for r in rows
    )
    assert strategy.require_native().last_tree_visits() == 0
