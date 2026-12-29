import pytest

from experiments.mechanism.scale_audit import compare, menus
from experiments.mechanism.volunteer import key
from experiments.ordered_study.costs import FIELDS
from experiments.ordered_study.files import lines, put
from rl.measurement import digest


def arm(root, scale, probs, *, seed_offset=0):
    """One sealed actor menu with two tied leaders and a third legal action."""
    view = dict(
        actor=1,
        cluster=0,
        seed=10,
        prefix=[53],
        turn=1,
        legal=[54, 52, 72],
        phase="bid",
        observation="abc",
    )
    folder = root / f"prices-{scale}-0"
    folder.mkdir()
    info = {"harness": "fixture"}
    src, out, meter = (folder / f for f in ("bank.in", "bank.out", "prices"))
    request, price = key(0xDCA5, 0, 1), key(0xDCA8, 0, 1) + seed_offset
    lines(src, [f"10 53 actor 1 {request} {price} 4 2 {scale} 0.05 0.5"])
    prices = ["case 0 Auction abc"]
    charges = [" ".join(FIELDS)]
    for a, ev, p in zip(view["legal"], [2, 2, 0], probs, strict=True):
        prices.append(f"price 1 {a} {ev} {p}")
        charges.append(
            f"0 0 1 1 1 - {a} actor 4 100 8 4 0 1 4 30 4 0 0 0 0 0 {ev} {p} 0123456789abcdef"
        )
    lines(out, prices)
    lines(meter, charges)
    put(
        folder / "bank.manifest",
        dict(
            binary=info,
            revision=info["harness"],
            meter=0,
            source=digest(src),
            cmd=[
                "probe",
                "ordered_bank",
                "--ignored",
                "--nocapture",
                "--test-threads=1",
            ],
        ),
    )
    put(folder / "bank.done", dict(output=digest(out), prices=digest(meter)))
    (record,) = menus(root, info, [view], scale, 0)
    return record


def test_matched_ties_and_inclusive_visits(tmp_path):
    two = arm(tmp_path, 2, [0.4, 0.4, 0.2])
    one = arm(tmp_path, 1, [0.45, 0.45, 0.1])
    assert compare(two, one) == (3, 3, 300)
    with pytest.raises(ValueError, match="identical probabilities"):
        compare(two, two)


@pytest.mark.parametrize("field", ["tickets", "iv", "visits", "cache", "trials"])
def test_any_charge_or_sampler_change_fails(tmp_path, field):
    two = arm(tmp_path, 2, [0.4, 0.4, 0.2])
    one = arm(tmp_path, 1, [0.45, 0.45, 0.1])
    one[1][-1][field] += "0"
    with pytest.raises(ValueError, match="Work or ticket"):
        compare(two, one)


def test_same_float_is_not_raw_parity(tmp_path):
    two = arm(tmp_path, 2, [0.4, 0.4, 0.2])
    one = arm(tmp_path, 1, [0.45, 0.45, 0.1])
    one[0][1][3] = one[1][0]["points"] = "2.0"
    with pytest.raises(ValueError, match="Price changed"):
        compare(two, one)


def test_second_tied_leader_cannot_lose_probability(tmp_path):
    two = arm(tmp_path, 2, [0.4, 0.4, 0.2])
    one = arm(tmp_path, 1, [0.5, 0.39, 0.11])
    with pytest.raises(ValueError, match="lost mass"):
        compare(two, one)


def test_request_and_probability_gates(tmp_path):
    with pytest.raises(ValueError, match="request"):
        arm(tmp_path, 1, [0.45, 0.45, 0.1], seed_offset=1)
    with pytest.raises(ValueError, match="Incomplete menu"):
        arm(tmp_path, 2, [0.4, 0.4, 0.1])
