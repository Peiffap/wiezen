import pytest

from experiments.ordered_panel import replay, select, specification


def test_select_before_first_public_void_and_skip_equivalent_cards():
    rows = [dict(phase="bid", prefix=[52] * i, groups=2) for i in range(5)]
    rows += [
        dict(
            phase="play",
            prefix=[],
            groups=1 if i in (0, 3) else 2,
            played=i,
            choice=14 if i == 2 else 1,
        )
        for i in range(36)
    ]
    result = list(select(rows))
    assert [r["stages"] for r in result] == [
        ["later"],
        ["early"],
        ["void"],
        ["middle"],
        ["late"],
    ]
    assert [r["played"] for r in result[1:]] == [1, 4, 16, 32]
    assert result[0]["prefix"] == [52, 52]


def test_empty_settlement_stays_in_denominator():
    seed, stream, *_ = specification("natural", 2)

    def view(s, prefix):
        assert s == seed
        return prefix, len(prefix), [53, 52], "bid", "Auction", 0, "abc"

    rows = [
        f"step 0 {t} Auction abc {t} 2 {stream + t} 52 100 48 0 Auction 53,52 2"
        for t in range(4)
    ]
    games, cases = replay([*rows, "end 0 Done"], "natural", 2, 1, view)
    assert games[0]["redeal"] and len(cases) == 1
    assert cases[0]["prefix"] == [52, 52] and cases[0]["turn"] == 2
    for bad in (rows, [rows[1]], [rows[0].replace("abc", "def")]):
        with pytest.raises(ValueError):
            replay(bad, "natural", 2, 1, view)


def test_first_partner_turn_preserves_original_stages():
    auction = [
        dict(phase="bid", prefix=[53, 54, 52, 52][:i], actor=i, choice=a, groups=3)
        for i, a in enumerate((53, 54, 52, 52))
    ]
    cards = [
        dict(
            phase="play",
            prefix=[],
            contract="Vraag + meegaan",
            actor=i % 4,
            choice=i,
            played=i,
            groups=1 if i == 1 else 2,
        )
        for i in range(10)
    ]
    main = list(select(auction + cards))
    extra = list(select(auction + cards, partnership=True))
    assert [r["stages"] for r in main] == [["later"], ["early"]]
    assert [r["stages"] for r in extra] == [
        ["later"],
        ["early", "partner-asker"],
        ["partner-volunteer"],
    ]
    assert extra[-1]["played"] == 5
