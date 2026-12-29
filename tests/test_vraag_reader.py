"""Invented probability vectors and replay records. No study files or subprocesses."""

import pytest

from experiments.mechanism import vraag_report as report
from experiments.mechanism import vraag_seal as seal
from experiments.mechanism import vraag_summary as summary
from experiments.mechanism import vraag_values as values
from experiments.ordered_study.files import put
from rl.measurement import digest


def example(*, target=False, singleton=False):
    events = [(3, 52, [52, 53])]
    if target:
        events = [(2, 53, [52, 53]), (3, 52, [52, 54])]
    case = dict(
        id="example",
        cluster=0,
        world=0,
        generator="strong",
        actor=0,
        phase="bid",
        contract="Auction",
        prefix=[a for _, a, _ in events],
        choice=52,
        legal=[52, 53],
        events=events,
    )
    label = dict(
        truth={3: 1},
        feasible={3: 2 if singleton else 6},
        events=[(p, a) for p, a, _ in events],
        declaration="-",
    )
    facts = {p: dict(T=3, H=5) for p in (1, 2, 3)}
    counts = {
        (p, k): tuple(float(j == 4) for j in range(width))
        for p in facts
        for k, width in (("T", 14), ("H", 38))
    }
    banks = []
    for j in range(4):
        records = {}
        for arm in values.ARMS:
            p = (
                0.5
                if arm == "U" or (target and arm == "C")
                else (0.25 if j < 2 else 0.75)
            )
            if singleton:
                p = 1.0
            records[arm] = (
                ({3: (0, p, 1 - p, 0)}, counts),
                (0, 128, 128, 1 / 128, 128),
            )
        banks.append(
            dict(
                eligible=target,
                keys=list(range(128)),
                records=records,
                stats=dict(non_ties=int(target), C_flips=int(target), I_flips=0),
            )
        )
    return case, banks, label, facts


def test_six_pairs_loss_order_and_calibration():
    r = values.view(*example(target=True))
    a = r["arms"]["A"]
    assert a["half_squared"] == [[0, 0.25, 0.25, 0.25, 0.25, 0]]
    assert a["values"]["variance"] == pytest.approx(1 / 6)
    assert a["values"]["brier"] == pytest.approx(0.625)
    assert a["values"]["error_T"] == 1 and a["values"]["error_H"] == -1
    assert a["values"]["T"] == a["values"]["H"] == 1
    assert r["differences"]["CA"]["loss"] < 0
    assert (
        r["arms"]["C"]["values"]["variance"]
        == r["arms"]["U"]["values"]["variance"]
        == 0
    )
    assert {"target", "target_pass", "C_flipped", "exposed"} <= set(r["tags"])
    cal = summary.calibration([r], "A")
    assert (
        cal["denominator"] == 8
        and cal["bins"][2]["n"] == 4
        and cal["bins"][7]["observed"] == 0.5
    )
    assert cal["bins"][0] == dict(bin=0, n=0, forecast=None, observed=None)


def test_sampling_zero_is_still_feasible():
    c, banks, label, facts = example(target=True)
    for b in banks:
        b["records"]["C"][0][0][3] = (0.0, 0.0, 1.0, 0.0)
    r = values.view(c, banks, label, facts)
    assert r["repeats"][0]["arms"]["C"]["zeros"] == [3]
    assert (
        r["arms"]["C"]["values"]["fine"]
        > r["arms"]["C"]["values"]["loss"]
        > r["arms"]["C"]["values"]["coarse"]
    )
    cal = summary.calibration([r], "C")
    assert cal["raw_zeros"] == 4
    assert cal["bins"][0]["observed"] == 1 and cal["bins"][9]["observed"] == 0
    label["feasible"][3] = 2
    with pytest.raises(ValueError, match="impossible"):
        seal.support(banks[0]["records"], label)


def test_uniform_and_no_target_identities():
    for arm, msg in (("U", "U varies"), ("C", "untargeted")):
        c, banks, label, facts = example()
        banks[-1]["records"][arm][0][0][3] = (0, 0.4, 0.6, 0)
        with pytest.raises(ValueError, match=msg):
            values.view(c, banks, label, facts)


def test_hand_weighting_margins_and_coverage(monkeypatch):
    monkeypatch.setattr(summary, "SAMPLES", 100)
    t = values.view(*example(target=True))
    n = values.view(*example())
    data = [t, dict(n, world=1), dict(n, cluster=4)]
    g = summary.summarize(data, values.OWNER)
    assert g["means"]["C"]["variance"] == pytest.approx(0.75 / 6)
    assert g["target_share"] == pytest.approx({"A": 0.25, "I": 0.25})
    d = g["effects"]["CA_variance"]
    assert d["mean"] == pytest.approx(-1 / 24)
    assert d["leave_one_out"] == pytest.approx([-1 / 12, 0])
    assert d["equal_position"] is None and d["signs"] == [1, 1, 0]
    assert summary.coverage(data)["redraws"] == [94, 1, 1]
    with pytest.raises(ValueError, match="Repeated redraw"):
        summary.group([n, t])
    draws = summary.bootstrap([0, 4, 1])
    assert (draws[:, :2].sum(axis=1) == 2).all() and (draws[:, 2] == 1).all()


def test_strict_bound_and_two_work_gates(monkeypatch):
    monkeypatch.setattr(summary, "SAMPLES", 10)
    r = values.view(*example(target=True))
    primary = dict(owner=summary.summarize([r], values.OWNER))
    work = dict(I=True, C=True)

    def passed():
        return summary.decision(primary, work)["passed"]

    assert passed()
    for arm in "IC":
        work[arm] = False
        assert not passed()
        work[arm] = True
    for arm in "AI":
        effect = primary["owner"]["effects"]["margin_" + arm]
        hi = effect["interval"][1]
        effect["interval"][1] = 0.0
        assert not passed()
        effect["interval"][1] = hi
        value = primary["owner"]["means"][arm]["variance"]
        primary["owner"]["means"][arm]["variance"] = 0
        assert not passed()
        primary["owner"]["means"][arm]["variance"] = value


def test_empty_owner_scope_still_scores_strength(monkeypatch):
    monkeypatch.setattr(summary, "SAMPLES", 10)
    row = values.view(*example(singleton=True))
    scopes = {(d["generator"], d["scope"]): d for d in summary.strata([row])}
    full = scopes["strong", "all"]
    assert full["skipped_owner_views"] == 1 and full["owner"] is None
    assert full["strength"]["means"]["A"]["T"] == 1
    assert not summary.decision(full, dict(I=True, C=True))["passed"]
    for key in (("strong", "common"), ("public", "exposed")):
        empty = scopes[key]
        assert empty["strength"] is empty["owner"] is None
        assert empty["calibration"]["A"]["denominator"] == 0


def replay():
    c = example()[0]
    c.update(played=0, observation="abc", groups=2, voids=[0] * 4)
    game = dict(dealer=2, turned=3, declaration="-", caller="-")
    rows = [
        "case 0 Auction abc",
        "public 0 2 3 - - - -",
        "voids 0 0 0 0",
        "legal 52 53",
        "bids 3:52",
        "known " + " ".join(f"{i}:0" for i in range(13)),
        "feasible " + " ".join(f"{i}:14" for i in range(13, 52)),
        "truth " + " ".join(f"{i}:{i // 13}" for i in range(13, 52)),
        "view 0 Auction Auction 0 2",
        *[f"facts {i} {3 + int(i == 3)} 10" for i in range(4)],
    ]
    return game, c, rows


def test_original_frame_and_observer_redraw_match():
    game, c, rows = replay()
    pair = [c, dict(c, generator="shallow", id="second")]
    other = ["case 1 Auction abc", *rows[1:]]
    assert len(seal.inspect([game] * 2, pair, rows + other)) == 2
    changed = [
        s.replace("13:1", "13:2").replace("26:2", "26:1")
        if s.startswith("truth")
        else s
        for s in other
    ]
    with pytest.raises(ValueError, match="frame"):
        seal.inspect([game] * 2, pair, rows + changed)
    pair[1].update(world=1, generator="strong")
    assert len(seal.inspect([game] * 4, pair, rows + changed)) == 2
    changed[-4] = "facts 0 4 10"
    changed[-1] = "facts 3 3 10"
    with pytest.raises(ValueError, match="frame"):
        seal.inspect([game] * 4, pair, rows + changed)


def test_both_approvals_and_clean_reader_before_output(tmp_path, monkeypatch):
    root = tmp_path / "study"
    root.mkdir()
    folder = tmp_path / "truth"
    out = tmp_path / "report"
    monkeypatch.setattr(seal.cost, "clean", lambda: "clean")
    put(root / "complete.json", {})
    with pytest.raises(ValueError, match="Unapproved completion"):
        seal.release(root, "wrong", folder)
    assert not folder.exists()
    folder.mkdir()
    put(
        folder / "seal.json",
        dict(source="clean", complete="done", freeze=seal.FREEZE, hashes={}),
    )
    pin = digest(folder / "seal.json")
    monkeypatch.setattr(report, "clean", lambda: "clean")
    with pytest.raises(ValueError, match="Unapproved labels"):
        report.report(root, "done", folder, "wrong", out)
    put(folder / "unexpected", {})
    with pytest.raises(ValueError, match="Changed label"):
        report.report(root, "done", folder, pin, out)
    monkeypatch.setattr(report, "clean", lambda: "dirty")
    with pytest.raises(ValueError, match="Changed label"):
        report.report(root, "done", folder, pin, out)
    assert not out.exists()


def test_synthetic_report_population_and_hashes(monkeypatch, tmp_path):
    root, folder, out = [tmp_path / name for name in ("study", "truth", "report")]
    root.mkdir()
    folder.mkdir()
    c, banks, label, facts = example(target=True)
    stats = dict(views_0=96, views_1=0, views_2=0, eligible_views=0, exposed_views=0)
    strong = dict(
        stats,
        views_0=95,
        views_1=1,
        eligible_views=1,
        exposed_views=1,
        ratios=dict(all=dict(I=1.0, C=1.0)),
    )
    put(
        root / "complete.json",
        dict(
            groups=dict(strong=strong, shallow=stats, public=stats),
            visits=100,
            gates={"I": True, "C": True},
            coverage={"later": 1},
            common_hands={"all": [96, 0, 0]},
        ),
    )
    put(folder / "seal.json", dict(hashes={}))
    monkeypatch.setattr(summary, "SAMPLES", 10)
    monkeypatch.setattr(report, "clean", lambda: "clean")
    monkeypatch.setattr(seal, "opened", lambda *args: ([c], {}))
    monkeypatch.setattr(seal, "paired", lambda *args: [(c, banks, label, facts)])
    monkeypatch.setattr(seal, "verified", lambda *args: None)
    pin = digest(folder / "seal.json")
    assert report.report(root, "done", folder, pin, out) == digest(out / "seal.json")
    assert seal.read(out / "seal.json")[0]["hashes"] == seal.hashes(out)
    assert seal.read(out / "summary.json")[0]["decision"]["passed"]
    assert len(seal.read(out / "groups.jsonl")) == len(summary.STRATA) * 3
    with pytest.raises(ValueError, match="fresh sibling"):
        report.report(root, "done", folder, pin, out)
