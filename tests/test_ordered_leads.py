import json

import pytest

from experiments.ordered_leads import breakdown, openings
from rl.measurement import digest


def view(seed, contract, played=0):
    return dict(
        seed=str(seed),
        id=f"{seed:016x}-4",
        phase="play",
        stages=["early"],
        played=played,
        actor=0,
        contract=contract,
        bids=[[2, 53]],
        observer=None,
        A={"log": -1},
        U={"log": -1},
        B={"log": -0.8, "support": 0.4},
    )


def teacher(contract, groups=5):
    return dict(contract=contract, groups=groups, actor=0, turn=4)


def test_separate_voluntary_opening_from_later_choice_and_redeal():
    first = {
        "1": teacher("Troel", 1),
        "2": teacher("Piccolo"),
        "3": None,
        "4": teacher("Vraag + meegaan"),
    }
    views = [
        view(1, "Troel", 2),
        view(2, "Piccolo"),
        dict(view(4, "Vraag + meegaan"), observer="volunteer"),
    ]
    rows = breakdown(views, first)
    assert (
        rows["games"] == 4 and rows["redeals"] == 1 and rows["forced"] == {"Troel": 1}
    )
    g = rows["groups"]
    assert g["Opening lead"]["deals"] == 2
    assert g["Opening lead"]["metrics"]["log"]["mean"][3] == pytest.approx(0.2)
    assert g["Asker"]["deals"] == 0 and g["Volunteer"]["deals"] == 1
    assert g["Overcalled Vraag"]["deals"] == g["Other auctions"]["deals"] == 1
    assert g["First voluntary after forced lead"]["deals"] == 1
    for bad in (views[1:] + views[1:2], [view(1, "Troel"), *views[1:]], views[:2]):
        with pytest.raises(ValueError, match="Unmatched"):
            breakdown(bad, first)
    with pytest.raises(ValueError, match="Wrong teacher"):
        breakdown([dict(views[1], actor=3), views[2]], first)


def test_both_reviewers_must_price_the_same_choices():
    v = view(1, "Piccolo")
    v["reviews"] = {"A": dict(choices=[[0, 1], [1, 1]])}
    first = {"1": teacher("Piccolo")}
    assert breakdown([v], first)["groups"]["Opening lead"]["reviews"]["A"] is None
    v["reviews"]["B"] = dict(choices=[[0, 1], [0, 0]])
    with pytest.raises(ValueError, match="different choices"):
        breakdown([v], first)


def test_teacher_fingerprint_and_contracted_single_group(tmp_path):
    p = tmp_path / "teacher.in"
    p.write_text("10 18 48 12 200\n11 19 48 12 200\n")
    out = tmp_path / "teacher.out"
    out.write_text(
        "step 0 4 Play abc 3 2 22 5 1 12 0 Piccolo 5,6 1\nend 0 Done\nend 1 Done\n"
    )
    (tmp_path / "teacher.manifest").write_text(
        json.dumps(dict(binary="pin", source=digest(p)))
    )
    (tmp_path / "teacher.done").write_text(json.dumps(dict(output=digest(out))))
    result = openings(tmp_path, "pin")
    assert result == {"10": dict(teacher("Piccolo", 1), actor=3), "11": None}
    assert breakdown([], result)["forced"] == {"Piccolo": 1}
    out.write_text("")
    with pytest.raises(ValueError, match="Changed teacher"):
        openings(tmp_path, "pin")
