import json

import pytest

from experiments.ordered_report import render, report


def fixture(cohort="natural"):
    def arm(p):
        return dict(
            log=p, brier=-p, ess=20.0, peak=0.1, zeros=0, bins=[[1, 0.5, 1]] * 10
        )

    bank = dict(cards=13, n=32, unique=32, A=arm(-0.7), B=arm(-0.6), U=arm(-0.8))
    return dict(
        id="one",
        cohort=cohort,
        seed=13,
        stages=["middle", "void"],
        phase="play",
        contract="</script>",
        actor=3,
        bids=[[1, 53], [2, 54]],
        banks=[bank, bank],
    )


def test_cohort_counts_deduplicate_stage_and_keep_redeals():
    games = [
        dict(cohort="natural", seed=13),
        dict(cohort="natural", seed=14, redeal=True),
    ]
    raw = [fixture(), dict(fixture("stress"), id="two", seed=100, stages=["swapped"])]
    data = report(raw, games)
    p = data["panels"]["natural"]
    assert (p["roots"], p["redeal"], p["eligible"], p["games"]) == (1, 1, 1, 2)
    assert len(p["stages"]) == 2 and len(data["cases"]) == 2
    for stage in p["stages"]:
        assert stage["metrics"]["log"]["mean"][3] == pytest.approx(0.1)
        assert stage["metrics"]["log"]["low"] is None
        assert stage["support"]["B"]["median"] == 0.625
    html = render(data)
    assert html.count("</script>") == 1 and "__DATA__" not in html
    assert "1 Vraag" not in html and "2 Vraag" in html
    assert json.dumps(data, allow_nan=False)
    with pytest.raises(ValueError, match="Duplicate observation"):
        report(raw + raw, games)
    with pytest.raises(ValueError, match="Missing source"):
        report(raw, [])


def test_display_round_trip_preserves_adjacent_u64_seeds_and_separate_partner_views():
    base = 0xD981 << 48
    raw = []
    games = []
    for i, role in enumerate(("asker", "volunteer")):
        row = fixture()
        row.update(seed=base + i, id=str(i))
        for b in row["banks"]:
            b["observer"] = role
            for arm in "AUB":
                b[arm].update(partner_bias=2 * i - 1, partner_mae=1.0)
        raw.append(row)
        games.append(dict(cohort="natural", seed=base + i))
    html = render(report(raw, games))
    embedded = json.loads(html.split("const data=")[1].split(";\n")[0])
    downloaded = json.loads(json.dumps(embedded["cases"]))
    assert [r["seed"] for r in downloaded] == [str(base), str(base + 1)]
    assert [r["observer"] for r in downloaded] == ["asker", "volunteer"]
    roles = embedded["panels"]["natural"]["stages"][0]["partners"]
    assert roles["asker"]["partner_bias"]["n"] == 1
    assert roles["volunteer"]["partner_bias"]["mean"][2] == 1
    assert roles["asker"]["partner_bias"]["mean"][2] == -1
