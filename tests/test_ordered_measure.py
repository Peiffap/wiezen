"""Small synthetic banks with analytic expectations."""

import math

import pytest

from experiments.ordered_measure import bank, blocks, estimate, labels, score

CASE = dict(
    phase="play",
    prefix=[53, 54, 52, 52],
    actor=0,
    legal=[1, 2],
    played=0,
    contract="Vraag + meegaan",
    observation="abc",
)


def fixture(accepted=False):
    rows = ["case 0 Play abc"]
    for i, p in enumerate([0.25, 0.75]):
        rows.append(f"event {i} 0 0 53 own 0 0 0 0 53 52")
        for j, act in enumerate([52 if accepted else 54, 52, 52], 1):
            q = p if j == 1 else 1
            menu = (
                f"{act}:0:{p} {54 if accepted else 52}:0:{1 - p}"
                if j == 1
                else "52:0:1"
            )
            rows.append(f"event {i} {j} {j} {act} include a {math.log(q)} 4 35 {menu}")
        if accepted:
            rows.append(f"event {i} 4 0 80 own 0 0 0 0 80 81")
        rows.append(f"world {i} h{i} 0 {math.log(p) / math.sqrt(3)} 0 0 12 105")
    rows.append("support 0 2 2")
    for arm in "AUB":
        x = (1 / 3) ** (1 / math.sqrt(3)) if arm == "B" else 1.0
        shift = math.log(0.75) / math.sqrt(3) if arm == "B" else 0
        # Card 12 belongs to seat 1 in the higher-weight proposal.
        w = 1 / (1 + x)
        rows.extend(
            [
                f"mass {arm} {shift} {1 + x} {1 + x * x} {w} {(1 + x) ** 2 / (1 + x * x)} 2 0",
                f"owner {arm} 12 0 {w} {1 - w} 0",
                f"owner {arm} 25 0 {1 - w} {w} 0",
                f"owner {arm} 26 0 0 0 1",
            ]
        )
    return rows


def replay():
    known = " ".join(f"{i}:{i // 13}" for i in range(52) if i not in (12, 25, 26))
    return [
        "case 0 Play abc",
        "public 0 3 2 - - 0 1",
        "voids 0 0 0 0",
        "legal 1 2",
        "bids 0:53 1:54 2:52 3:52",
        f"known {known}",
        "truth 12:1 25:2 26:3",
        "feasible 12:6 25:6 26:8",
    ]


def test_repeated_shared_bank_and_hard_support():
    a = bank(CASE, next(blocks(fixture())), 2)
    truth = labels(CASE, next(blocks(replay())))
    s = score(CASE, a, truth)
    assert s["cards"] == 2 and s["unique"] == 2
    assert s["A"] == s["U"]
    assert s["A"]["log"] == pytest.approx(math.log(0.5))
    assert s["A"]["brier"] == 0.5 and s["A"]["accuracy"] == 0.5
    assert s["B"]["log"] > s["A"]["log"] and s["B"]["brier"] < 0.5
    assert s["observer"] == "asker" and s["A"]["partner_bias"] == -0.5
    assert s["B"]["ess"] < s["A"]["ess"] == 2
    assert a["work"] == [0, 0, 24, 210]
    truth["feasible"][12] = 2
    with pytest.raises(ValueError, match="impossible"):
        score(CASE, a, truth)


@pytest.mark.parametrize(
    "old,new",
    [
        ("own 0 0 0 0", "own 0 0 4 0"),
        ("case 0", "case 1"),
        ("Play abc", "Play def"),
        ("world 0", "world 1"),
        ("support 0 2 2", "support 0 2 1"),
        (" 0 0 0 1", " 0 0 0 2"),
        ("include a", "fixed a"),
    ],
)
def test_bad_event_or_bank_fails(old, new):
    with pytest.raises(ValueError):
        bank(CASE, next(blocks([s.replace(old, new) for s in fixture()])), 2)


def test_invalid_labels_and_deal_weighting():
    with pytest.raises(ValueError, match="Infeasible"):
        labels(CASE, next(blocks([s.replace("12:6", "12:4") for s in replay()])))
    row = estimate([(9, 1), (9, 3), (10, 8)])
    assert row == dict(n=2, mean=5.0, low=2.0, high=8.0)
    assert estimate([(9, 2)])["low"] is None


def test_observers_unjoined_acceptance_must_belong_to_public_asker():
    case = dict(CASE, prefix=[53, 52, 52, 52, 80], contract="Vraag alleen")
    rows = fixture(accepted=True)
    f = bank(case, next(blocks(rows)), 2)
    truth = labels(case, next(blocks([s.replace("1:54", "1:52") for s in replay()])))
    assert score(case, f, truth)["cards"] == 2
    for wrong in ([], [(1, 80)], [(0, 80), (0, 80)]):
        with pytest.raises(ValueError, match="actor"):
            score(case, dict(f, events=f["events"][:-1] + wrong), truth)
    with pytest.raises(ValueError, match="acceptance"):
        score(case, f, dict(truth, events=truth["events"] + [(1, 80)]))
