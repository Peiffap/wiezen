import json

import pytest

from experiments.ordered_study import costs, files
from experiments.ordered_study.cost_report import paired
from rl.measurement import digest


def test_reject_incomplete_or_wrong_sources(tmp_path):
    files.lines(tmp_path / "panel.jsonl", [dict(cohort="natural", stages=["later"])])
    with pytest.raises(ValueError, match="Wrong source"):
        list(costs.chosen(tmp_path, "deeper"))
    with pytest.raises(ValueError, match="Insufficient"):
        list(costs.chosen(tmp_path, "natural"))


def test_pooled_ratios_cluster_by_deal():
    rows = [
        dict(seed=1, measures=(2, 2)),
        dict(seed=1, measures=(0, 6)),
        dict(seed=2, measures=(1, 2)),
    ]
    assert paired(rows, lambda r: r) == "30.00% [25.00%, 50.00%]"


def fixture(root, changed=None):
    files.lines(root / "actor.jsonl", [dict(text="input", seed=0, effort=4, rep=0)])
    files.put(root / "probe.json", dict(sha="fixture"))
    for arm, setting in (("full", 0), ("share", 2)):
        folder = root / ("actor-" + arm)
        folder.mkdir()
        files.lines(folder / "bank.in", ["input"])
        files.lines(folder / "bank.out", ["case 0 actor"])
        files.put(
            folder / "bank.manifest",
            dict(
                binary=dict(sha="fixture"),
                source=digest(folder / "bank.in"),
                meter=setting,
            ),
        )
        row = dict.fromkeys(costs.FIELDS, "0")
        row.update(
            observed="-",
            action="79",
            status="actor",
            worlds="4",
            visits="0" if setting else "12",
            trials="0" if setting else "4",
            proved="1" if setting else "0",
            probability="1",
            tickets="abc",
        )
        if changed and setting:
            row.update(changed)
        files.lines(folder / "prices", [" ".join(costs.FIELDS), " ".join(row.values())])
        files.put(
            folder / "bank.done",
            dict(prices=digest(folder / "prices"), output=digest(folder / "bank.out")),
        )


def test_solo_slim_belongs_to_high_and_charges_reconcile(tmp_path):
    fixture(tmp_path)
    result = costs.meter(tmp_path, "actor", "share")
    assert result["cost"]["4"]["High"]["saved"] == 12
    assert result["cost"]["4"]["Solo slim"]["direct"] == 12
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize(
    "change",
    [{"tickets": "other"}, {"points": "3"}, {"proved": "0"}, {"probability": "0"}],
)
def test_must_match_stream_menu_and_proof(tmp_path, change):
    fixture(tmp_path, change)
    with pytest.raises(ValueError):
        costs.meter(tmp_path, "actor", "share")
