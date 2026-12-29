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
