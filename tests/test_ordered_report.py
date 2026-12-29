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
        void=True,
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


def test_held_choices_have_one_price_per_arm_and_role():
    games = [dict(cohort="natural", seed=13, partnership=True, joined=True)]
    row = fixture()
    row["stages"] = ["middle", "partner-asker"]
    row["played"] = 17
    for b in row["banks"]:
        b["observer"] = "asker"
    price = dict(
        id="one",
        arm="A",
        seed=13,
        stage="middle",
        choices=[[14, 14], [14, 14]],
        change=0,
        gain=0,
        loss_a=0.5,
        loss_b=0.5,
        opposed=0,
        risk=0,
        teacher_match=0.5,
        favorite_flip=1,
        repeat_a=0,
        repeat_b=0,
        visits=[500, 800],
        full=[22, 22],
        evidence_visits=300,
    )
    d = report([row], games, [price])
    panel = d["panels"]["natural"]
    assert sum(r["views"] for r in panel["partnership"]["views"]) == 1
    assert panel["stages"][0]["reviews"]["A"]["metrics"]["gain"]["mean"] == 0
    assert panel["stages"][1]["reviews"]["A"] is None
    with pytest.raises(ValueError, match="duplicate review"):
        report([row], games, [price, price])


def test_verify_rejects_mixed_builds_and_changed_batches(tmp_path):
    from experiments.ordered_report import verify
    from rl.measurement import digest

    batch = tmp_path / "batch"
    sealed = batch / "sealed"
    sealed.mkdir(parents=True)
    view = fixture()
    game = dict(seed=view["seed"], cohort=view["cohort"])
    panel = batch / "panel.jsonl"
    scores = batch / "scores.jsonl"
    panel.write_text(json.dumps(view))
    scores.write_text(json.dumps(view))
    (batch / "deals.jsonl").write_text(json.dumps(game))
    probe = {"sha": "a"}
    for kind, folder in (("labels", sealed), ("bank", batch), ("teacher", batch)):
        source = folder / (kind + ".in")
        source.write_text("test")
        (folder / (kind + ".manifest")).write_text(
            json.dumps(dict(binary=probe, source=digest(source)))
        )
    snapshot = dict(
        report([view], [game]),
        probe=probe,
        batches=[dict(path="batch", inputs=digest(panel), sha=digest(scores))],
    )
    (tmp_path / "metrics.json").write_text(json.dumps(snapshot))
    assert verify(tmp_path) == (1, 0)
    (batch / "bank.manifest").write_text(json.dumps({"binary": {"sha": "b"}}))
    with pytest.raises(ValueError, match="build"):
        verify(tmp_path)
    panel.write_text("stale")
    with pytest.raises(ValueError, match="batch"):
        verify(tmp_path)
