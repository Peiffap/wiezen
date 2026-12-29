"""Independent prices and paired costs stay separate."""

import pytest

from experiments.ordered_decisions import decision, price
from experiments.ordered_measure import blocks


def example():
    return [
        "case 0 Play abc",
        "decision A review 0 0 1 1 2 0 4 1 0",
        "work 300 10 5 0",
        "cost outer 0 0 0 0",
        "cost inner 0 0 0 0",
        "paired 0 exact 2 0 0 1",
        "paired 1 exact 2 0 0 1",
        "paired 5 play 2 3 1 0",
        "action 0 0 0 2 2 2 - - - - - 2 2 2",
        "action 1 0 0 2 2 2 - - - - - 2 2 2",
        "action 5 5 0 2 2 2 - - - - - 0 -4 2",
        "gap_se 0 0",
        "gap_se 1 0",
        "gap_se 5 1",
    ]


def parse(lines):
    case = dict(phase="play", observation="abc", actor=0, legal=[0, 1, 5])
    return decision(case, next(blocks(lines)), "A", "review", 2)


def test_same_representative_costs_once():
    assert parse(example())["full"] == 4
    for old, new in [
        ("2 0 4 1", "2 0 6 1"),
        ("1 0 0 2 2 2", "1 0 0 3 2 2"),
        ("action 1 0", "action 1 1"),
        ("paired 1 exact 2 0", "paired 1 exact 2 3"),
    ]:
        with pytest.raises(ValueError):
            parse([line.replace(old, new) for line in example()])


def test_opposed_reviewers_and_ties_are_included():
    r = parse(example())
    s = parse(example())
    s["choice"] = 5
    s["actions"][5][0]["value"] = 2
    a = dict(r, mode="select")
    b = dict(a, choice=5, arm="B")
    diff, tie = price([(a, b), (a, dict(b, choice=0))], [r, s])
    assert diff["gain"] == -1 and diff["opposed"] and diff["risk"]
    assert diff["loss_a"] - diff["loss_b"] == diff["gain"]
    assert tie["gain"] == 0 and not tie["change"]
