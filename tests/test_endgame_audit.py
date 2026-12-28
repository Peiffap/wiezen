import pytest

from experiments import endgame_audit as audit


@pytest.mark.parametrize("spot", range(4))
def test_cutoff_counts_both_root_cards(spot):
    row = audit.Reply(0, spot, 2, 0, 0, None, 0, (0,) * 4)
    paths = 2 * row.deals * 2 ** (3 - spot)
    assert row.fits(paths // 2)
    assert not row.fits(paths // 2 - 1)


def test_private_replies_are_grouped_by_game(monkeypatch):
    monkeypatch.setattr(audit, "BOARDS", 2)
    output = "\n".join(
        f"""test suffix ... probe {tag} 0 0 1 1 1 2 2 2 4 8 8
probe {tag} 0 2 3 0 1 unknown 4 6 7 8 8
probe {tag} 1 0 3 0 0 -1 4 4 3 2 1
probe {tag} 1 1 4 0 0 0 4 8 8 8 8"""
        for tag in [119, 123]
    )
    rows = audit.parse(output)[119].values()
    assert audit.compare(rows, 0, "guarantee") == (6, None, [1.5, 0])
    assert audit.compare(rows, 0, "dominance") == (8, None, [2.5, 0])
    # A model-optimal change can lose points on the actual deal.
    assert audit.compare(rows, 0, "uniform") == (10, 1, [1.5, -2])
    assert audit.compare(rows, 0, "bounded") == (0, None, [0, 0])
    assert audit.compare(rows, 1, "bounded") == (5, None, [1.5, 0])
    with pytest.raises(ValueError, match="repeated"):
        audit.parse(output + "\n" + output)
    with pytest.raises(ValueError, match="Missing"):
        audit.parse(output.splitlines()[0])
