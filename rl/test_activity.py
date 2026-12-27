import torch
from activity import group, measure
from model import Net


def test_separate_exchange_auction_and_relative_roles():
    assert group("Redeal", [928]) == "Auction"
    assert group("Miserie", [930]) == "Exchange"
    for flag in (908, 912, 916):
        assert group("Example", [931, flag]) == "Example declaring"
    assert group("Example", [931, 909, 913, 917]) == "Example defending"


def test_identical_decisions_even_when_a_network_has_no_active_units():
    model = Net(8)
    with torch.no_grad():
        model.hidden.weight.zero_()
        model.hidden.bias.zero_()
    wide = model.widen(12)
    with torch.no_grad():
        wide.hidden.weight.zero_()
        wide.hidden.bias[8:] = 1
    old, new = measure([model, wide], 730010000, 3)
    assert old.keys() == new.keys() and "Auction" in old
    for name, row in old.items():
        assert row["inactive"] == new[name]["decisions"] == row["decisions"]
        assert new[name]["inactive"] == 0 and new[name]["mean_active"] == 4
        assert row["mae"] == new[name]["mae"]
