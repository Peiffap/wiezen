import json
from pathlib import Path

import pytest

from experiments.mechanism import responder_metrics as metrics
from experiments.mechanism import responder_report as report
from experiments.mechanism import responder_seal as seal
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest


def fake_offer(cluster=1, actual=52, stream=(54, 52, 54)):
    forecasts = {}
    for n in (4, 8):
        for arm in metrics.ARMS:
            choices = stream if arm == "conditioned" else [52] * 3
            forecasts[f"{n}-{arm}"] = [
                dict(
                    choice=x,
                    ess=n,
                    max_share=1 / n,
                    margin=float(x == 54),
                    visits=13,
                    score_visits=5,
                    T=2.0,
                    H=3.0,
                )
                for x in choices
            ]
    return dict(
        cluster=cluster,
        turn=1,
        order=1,
        actor=1,
        asker=0,
        prefix=[53],
        legal=[52, 54],
        labels=[actual, 54, 52, 52],
        joined=actual == 54,
        forecasts=forecasts,
    )


def test_weight_per_hand_and_repeat_contrasts():
    rows = [fake_offer(), fake_offer(), fake_offer(2, 54)]
    records = metrics.metrics(rows, 4)
    assert records[0]["delta_base.join"] == pytest.approx(2 / 3)
    assert records[2]["delta_base.join"] == pytest.approx(-2 / 3)
    assert records[0]["delta_base.repeat_join"] == pytest.approx(2 / 9)
    assert records[0]["conditioned.pair_1_1"] == 1
    assert records[0]["conditioned.pair_0_1"] == 0
    assert records[0]["teacher_join"] == pytest.approx(0.5)
    scores = metrics.intervals(rows, records)["scores"]
    assert scores["delta_base.join"]["mean"] == pytest.approx(0)
    assert scores["delta_base.join"]["omit"] == pytest.approx([-2 / 3, 2 / 3])
    assert scores["delta_base.join"]["ci"] == pytest.approx([-2 / 3, 2 / 3])
    assert scores["delta_independent.repeat_join"]["mean"] == pytest.approx(2 / 9)


def test_action_changes_without_join_changes_and_neutral_views():
    assert metrics.losses(52, 55) == dict(join=0, false_join=0, miss=0, action=1)
    rows = [fake_offer(stream=(52,) * 3)]
    result = metrics.summarize(rows, 4)
    assert result["all"]["scores"]["delta_base.join"] == dict(
        mean=0.0, ci=None, omit=None
    )
    assert not result["adverse"] and result["margin"]["rank"] is None
    assert result["actor"][3] is None
    assert result["margin"]["menus"][0]["joined"] is None


def test_margin_rank_requires_matching_views_on_distinct_hands():
    rows = [
        fake_offer(1, 52, (52,) * 3),
        fake_offer(1, 54, (54,) * 3),
        fake_offer(2, 54, (54,) * 3),
    ]
    rows[-1]["prefix"] = [53, 52]
    assert metrics.discrimination(rows, metrics.metrics(rows, 4))["rank"] is None
    rows[-1]["prefix"] = [53]
    rank = metrics.discrimination(rows, metrics.metrics(rows, 4))["rank"]
    assert rank["comparisons"] == rank["pairs"] == 1
    assert rank["rates"] == [0.5, 0.5, 1.0, 0.5]


def test_strength_reads_only_asker_and_scores_each_forecast():
    rows = [
        w.split()
        for w in [
            "reply 4 base 52 -1 4 9 0 0 0 0 4 1",
            "weights 1 1 1 1",
            "prices",
            "stream",
        ]
    ]
    for seat in (0, 2, 3):
        for tag, width in (("T", 14), ("H", 38)):
            rows.append(
                [
                    "forecast",
                    "base",
                    str(seat),
                    tag,
                    *[f"{i}:{int(i == seat)}" for i in range(width)],
                ]
            )
    result = metrics.read_reply({"asker": 2}, rows, (1, 4))
    assert (result["T"], result["T_bias"], result["H"], result["H_bias"]) == (
        1,
        1,
        2,
        -2,
    )
    assert result["max_share"] == 0.25


@pytest.mark.parametrize(
    "line",
    [
        "facts 0 abc 1 2 4 7",
        "facts 0 xxx 1 0 4 7",
        "facts 1 abc 1 0 4 7",
        "facts 0 abc 1 0 14 7",
        "facts 0 abc 1 0 4 38",
    ],
)
def test_mixed_truth_views_rejected(tmp_path, line):
    path = tmp_path / "facts"
    lines(path, [line, "verified 1"])
    with pytest.raises(ValueError):
        seal.facts(path, [dict(actor=1, asker=0, observation="abc")])


def test_no_truth_before_verified_completion(tmp_path, monkeypatch):
    monkeypatch.setattr(
        seal, "run", lambda *_a, **_k: pytest.fail("Unexpected native execution")
    )
    out = tmp_path / "truth"
    put(tmp_path / "complete.json", {})
    with pytest.raises(ValueError, match="Wrong completion"):
        seal.release(tmp_path, "wrong", out)
    assert not out.exists()


def test_explicit_export_only_and_immutable_audit(tmp_path, monkeypatch):
    root = tmp_path / "study"
    root.mkdir()
    out = tmp_path / "truth"
    offers = [
        dict(
            seed=1, actor=1, asker=0, observation="abc", cluster=0, turn=1, prefix=[53]
        )
    ]
    monkeypatch.setattr(
        seal, "verified", lambda root, pin: ({"remaining": 700}, offers)
    )
    monkeypatch.setattr(seal.subprocess, "check_output", lambda *a, **k: "")
    (root / "probe").write_text("placeholder")
    put(root / "probe.json", dict(sha=digest(root / "probe")))
    (root / "replies-0").mkdir()
    lines(
        root / "replies-0" / "replies.in",
        seal.study.reply_requests(offers, seal.study.ASSESS, 0),
    )

    def fake(cmd, env, stdout, **kwargs):
        assert cmd[1:3] == ["--exact", "table::responder::private_truth"]
        assert env["WIEZEN_VISIT_CAP"] == "700"
        lines(
            Path(env["WIEZEN_ORDERED_OUTPUT"]), ["facts 0 abc 1 0 3 12", "verified 1"]
        )
        print("charged 0 700\n1 passed;", file=stdout)

    monkeypatch.setattr(seal.subprocess, "run", fake)
    pin = seal.release(root, "complete", out)
    monkeypatch.setattr(
        seal.subprocess, "run", lambda *_a, **_k: pytest.fail("Unexpected second call")
    )
    assert seal.load(root, "complete", out, pin)[1] == [(3, 12)]
    with pytest.raises(FileExistsError):
        seal.release(root, "complete", out)
    (out / "truth.out").write_text("changed")
    with pytest.raises(ValueError, match="Changed truth"):
        seal.load(root, "complete", out, pin)


def test_report_preserves_primary_and_repeats(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "clean_revision", lambda: "fixture")
    support = dict(openers=2, deals=3, offers=2)
    rows = [fake_offer(), fake_offer(2, 54)]
    monkeypatch.setattr(
        report, "load", lambda *_: ([], [], dict(support=support, visits=100))
    )
    monkeypatch.setattr(report, "unpack", lambda *_: rows)
    out = tmp_path / "summary"
    report.report(None, "complete", None, "pin", out)
    data = json.loads((out / "summary.json").read_text())
    assert data["4"]["all"]["scores"]["delta_base.join"]["mean"] == pytest.approx(0)
    assert len(data["4"]["adverse"]) == 2 and len(read(out / "offers.jsonl")) == 2
    assert "Conditioned minus baseline" in (out / "report.md").read_text()


def test_truth_preserves_one_asker_per_deal(tmp_path):
    p = tmp_path / "facts"
    offers = [dict(actor=i, asker=0, cluster=4, observation="abc") for i in [1, 2]]
    lines(p, ["facts 0 abc 1 0 3 12", "facts 1 abc 2 0 4 12", "verified 2"])
    with pytest.raises(ValueError, match="within one hand"):
        seal.facts(p, offers)


def test_wrong_assessment_cannot_request_truth(tmp_path, monkeypatch):
    folder = tmp_path / "root"
    folder.mkdir()
    put(folder / "complete.json", dict(ledger="absent"))
    put(folder / "freeze.json", dict(design={}, probe={}))
    with pytest.raises(ValueError, match="Wrong completion"):
        seal.release(folder, digest(folder / "complete.json"), tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_dirty_reader_rejected_before_output(tmp_path, monkeypatch):
    monkeypatch.setattr(
        seal.subprocess, "check_output", lambda *_a, **_kw: b" M score.py"
    )
    monkeypatch.setattr(report, "load", lambda *_: pytest.fail("Read sealed labels"))
    out = tmp_path / "report"
    with pytest.raises(ValueError, match="Dirty reader"):
        report.report(None, "complete", None, "pin", out)
    assert not out.exists()


def test_reader_revision_must_not_change_before_writing(tmp_path, monkeypatch):
    revisions = iter(("before", "after"))
    monkeypatch.setattr(report, "clean_revision", lambda: next(revisions))
    monkeypatch.setattr(report, "load", lambda *_: ([], [], {}))
    monkeypatch.setattr(report, "unpack", lambda *_: [])
    monkeypatch.setattr(report, "summarize", lambda *_: {})
    out = tmp_path / "report"
    with pytest.raises(ValueError, match="changed during scoring"):
        report.report(None, "complete", None, "pin", out)
    assert not out.exists()
