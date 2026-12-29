"""Fixed outputs only. No game rules or simulated decisions here."""

import math

import pytest

from experiments.aware_report import report


def fixture(folder):
    def cases(i):
        return [(str(i + 10), str(i * 10 + k), str(i * 10 + k + 1)) for k in (0, 2)]

    def source(row):
        return "source " + " ".join(row)

    for i in range(3):
        (folder / f"cases{i}.in").write_text(
            "".join(f"{d} 53 {s} {p} 2 2\n" for d, s, p in cases(i))
        )

    def panel(arm, i, name):
        ancestors = {"G1": [0], "G2": [0, 1]}.get(arm, [])
        rows = [f"arm {arm}", *(source(r) for j in ancestors for r in cases(j))]
        for k, r in enumerate(cases(i)):
            rows.extend(
                [
                    source(r),
                    f"case {k} abc 1 53 52 2 2 1.6",
                    "price 54 -4 2 .3 1 4 2",
                    "price 52 0 2 0 0 0 2",
                    "vraag 0 0 0 0",
                ]
            )
            for width in (16 if arm in ("G16", "V16") else 4, 1):
                rows.append(f"fit {width} 52 54:0.25 52:0.75")
                rows.append(f"proxy {width} 52 0 0 54:-4:0.25:0.25 52:0:0.75:0.75")
            rows.append(f"work 100 8 20 4 10 1 10 1 6 2 0 1 0 5 {500 - 105 * k}")
        rows.append("done 2 395")
        (folder / name).write_text("\n".join(rows) + "\n")

    panel("G0", 0, "fit0.out")
    panel("G1", 1, "fit1.out")
    for arm in ("A", "V2", "G0", "G1", "G2", "V16", "G16"):
        panel(arm, 2, arm + ".out")


def test_fixed_cross_policy_probabilities_and_noise(tmp_path):
    fixture(tmp_path)
    x = report(tmp_path)
    assert x["requests"] == 2 and x["deals"] == 1
    assert x["forecasts"][4]["G2"]["cross"]["A"]["mean"] == pytest.approx(
        [math.log(0.75), 0.125, 0, 0]
    )
    assert x["work"]["G0"]["totals"]["inner"] == 40
    assert x["returns"]["mean"] == 0


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("done 2 395", "done 2 7"),
        ("source 10 0 1", "source 11 0 1"),
        ("abc", "def"),
        ("52:0:0.75:0.75", "52:0:0.75:0.5"),
        ("work 100 8", "work 100 88"),
        ("price 54", "price 52"),
    ],
)
def test_bad_provenance_pricing_or_work_rejected(tmp_path, a, b):
    fixture(tmp_path)
    p = tmp_path / "G2.out"
    p.write_text(p.read_text().replace(a, b, 1))
    with pytest.raises(ValueError):
        report(tmp_path)


def test_mixed_seed_notation_cannot_hide_overlap(tmp_path):
    fixture(tmp_path)
    p = tmp_path / "cases2.in"
    p.write_text(p.read_text().replace("12 53 20", "010 53 20"))
    with pytest.raises(ValueError, match="Ambiguous source"):
        report(tmp_path)


def test_common_review_both_repeats_and_reversed_price_order(tmp_path):
    from experiments.aware_report import parse, sources
    from experiments.aware_review import compare, inputs

    fixture(tmp_path)
    assert len(set(inputs(tmp_path))) == 2
    path = tmp_path / "G0.out"
    p = "price 54 -4 2 .3 1 4 2\nprice 52 0 2 0 0 0 2"
    path.write_text(path.read_text().replace(p, "\n".join(reversed(p.splitlines()))))
    rows = parse(path, "G0", sources(tmp_path / "cases2.in"), [])
    selections = [dict(rows[0], choice="54"), rows[1]]
    got = compare(dict(G0=rows, V2=selections), rows)
    assert got["V2"]["summary"]["mean"] == [2, 0, -2, 0, 0]
    with pytest.raises(ValueError, match="Mismatched"):
        compare(dict(G0=rows, V2=selections), rows[:1])
