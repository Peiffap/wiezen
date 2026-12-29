"""Small emitted-row fixtures. Never replay a hidden hand in Python."""

import copy
import json
import math

import numpy as np
import pytest
from test_auction_length import fixture, rows

from experiments.mechanism import length_report as report
from experiments.mechanism import length_seal as seal
from experiments.mechanism import length_summary as summary
from experiments.mechanism import length_values as values
from experiments.ordered_study.files import put
from rl.measurement import digest


def replay():
    case = dict(
        fixture(),
        id="0-0-strong-3",
        legal=[52, 53],
        played=0,
        turn=3,
        contract="Auction",
        groups=2,
        voids=[0] * 4,
    )
    game = dict(
        cluster=0,
        world=0,
        generator="strong",
        dealer=3,
        turned=15,
        declaration="-",
        caller="-",
    )
    known = " ".join(f"{i}:{i % 4}" for i in range(1, 52))
    wire = f"""case 0 Auction a
public 0 3 15 - - - -
voids 0 0 0 0
legal 52 53
bids 0:52 1:52 2:52
known {known}
feasible 0:6
truth 0:1
view 0 Auction Auction 0 2
facts 0 3 10
facts 1 4 11
facts 2 3 10
facts 3 3 9"""
    return case, game, wire


@pytest.mark.parametrize(
    "old,new",
    [
        ("truth 0:1", "truth 0:0"),
        ("legal 52 53", "legal 53 52"),
        ("public 0 3", "public 0 2"),
        ("2:52", "1:52"),
        ("facts 2 3", "facts 2 4"),
        ("view 0 Auction Auction 0 2", "view 0 Auction Auction 0 1"),
    ],
)
def test_bad_replay_stops_before_scoring(old, new):
    c, g, wire = replay()
    with pytest.raises(ValueError):
        seal.inspect([g], [c], wire.replace(old, new).splitlines())


def test_consistency_inside_frame_and_observer_across_redraws():
    c, g, w = replay()

    def twice(variant, record):
        return seal.inspect(
            [g, dict(g, **variant)],
            [c, dict(c, id="second", **variant)],
            (w + "\n" + record.replace("case 0", "case 1")).splitlines(),
        )

    other = w.replace("facts 1 4 11", "facts 1 4 10").replace(
        "facts 3 3 9", "facts 3 3 10"
    )
    assert len(twice({"world": 1}, other)) == 2
    with pytest.raises(ValueError, match="original"):
        twice({"generator": "public"}, other)
    with pytest.raises(ValueError, match="original"):
        twice(
            {"world": 1},
            other.replace("facts 0 3 10", "facts 0 4 10").replace(
                "facts 1 4 10", "facts 1 3 10"
            ),
        )


def bank_record(monkeypatch):
    monkeypatch.setattr(values.panel, "N", 2)
    c, g, wire = replay()
    labels = seal.inspect([g], [c], wire.splitlines())
    a, b = ([r.split() for r in rows(2, power)] for power in (0.5, 1))
    return values.estimate(c, a, b, 0, labels[c["id"]])


def test_sign_uniform_mixture_and_original_strength(monkeypatch):
    r = bank_record(monkeypatch)
    assert r["m"] == 2 and r["cards"] == 1
    assert r["values"]["U"]["loss"] == pytest.approx(math.log(2))
    assert r["values"]["one"]["loss"] == pytest.approx(
        -math.log(0.999 * 2 / 3 + 0.001 / 2)
    )
    assert summary.paired(r) > 0
    assert r["values"]["one"]["T"] == pytest.approx(10 / 3)
    assert r["values"]["one"]["roles"][0]["H"] == -11
    assert r["values"]["U"]["tv_A"] == 0
    assert r["values"]["one"]["tv_U"] == pytest.approx(1 / 6)
    assert r["values"]["one"]["visits"] == 28
    assert r["values"]["one"]["per_effective"] > 0


def effects():
    records = []
    for i, w, x in ((0, 0, 0.2), (0, 1, 0.4), (1, 0, -0.1), (5, 0, 0.1)):
        for rep in (0, 1):
            records.append(
                dict(
                    cluster=i,
                    world=w,
                    id=f"{i}-{w}",
                    repeat=rep,
                    values={a: {"loss": x if a == "one" else 0} for a in summary.ARMS},
                )
            )
    return records


def test_stratified_cluster_estimate_emphasizes_each_hand_once():
    group = effects()
    result = summary.estimates(group, ["loss"])["changes"]["one-v2"]["loss"]
    assert result["delta"] == pytest.approx(0.1)
    assert result["positions"][:2] == pytest.approx([0.3, 0])
    assert result["even"] is None
    assert result["loo"] == pytest.approx([0, 0.2])
    assert result["interval"] == pytest.approx([0.1 / 3, 0.5 / 3])
    assert summary.counts(group) == dict(
        hands=3, positions=[1, 2, 0, 0], views=4, single=2, both=1
    )
    weights = summary.bootstrap([0, 1, 5])
    assert np.all(weights[:, 0] == 1) and np.all(weights[:, 1:].sum(1) == 2)
    with pytest.raises(ValueError, match="Missing regular"):
        summary.estimates(group[:-1], ["loss"])


def test_empty_rows_and_primary_report(monkeypatch):
    row = bank_record(monkeypatch)
    pair = [dict(row, repeat=i, stages=["first"]) for i in range(5)]
    extra = [copy.deepcopy(r) for r in pair]
    extra[-1]["values"]["one"]["loss"] += 100
    outputs = []
    for batch in (pair, extra):
        data = summary.study([r for r in batch if r["repeat"] < 2])
        diagnostics = summary.noise(batch)
        text = "\n".join(
            report.markdown(
                data,
                report.adverse(batch),
                report.noise_table(diagnostics),
                dict(visits=1, pairs=5),
            )
        )
        assert "Retain Rust A" in text
        assert len(data) == 168
        assert "empty" in text
        assert json.dumps(data, allow_nan=False)
        outputs.append((data, diagnostics))
    assert outputs[0][0] == outputs[1][0]
    assert outputs[0][1] != outputs[1][1]
    no_cards = summary.subset([dict(r, cards=0) for r in pair[:2]])
    assert no_cards["owner"] is None and no_cards["empty_views"] == 1
    assert no_cards["strength"]


def test_label_digest_checked_before_opening_files(tmp_path):
    folder = tmp_path / "facts"
    folder.mkdir()
    put(
        folder / "seal.json",
        dict(source="abc", complete="done", freeze=seal.FREEZE, hashes={}),
    )
    with pytest.raises(ValueError, match="Unapproved"):
        seal.opened(tmp_path, "done", folder, "wrong", "abc")
    (folder / "labels.out").write_text("extra")
    with pytest.raises(ValueError, match="Changed label"):
        seal.opened(tmp_path, "done", folder, digest(folder / "seal.json"), "abc")


def test_forecast_approval_before_export(tmp_path, monkeypatch):
    monkeypatch.setattr(seal.cost, "clean", lambda: "abc")
    root = tmp_path / "frozen"
    root.mkdir()
    put(root / "complete.json", {})
    out = tmp_path / "release"
    with pytest.raises(ValueError, match="Unapproved"):
        seal.release(root, "wrong", out)
    (root / "incomplete.json").touch()
    with pytest.raises(ValueError, match="Unapproved"):
        seal.release(root, digest(root / "complete.json"), out)
    assert not out.exists()


def test_dirty_checkout_creates_no_outputs(tmp_path, monkeypatch):
    def dirty():
        raise ValueError("Dirty harness")

    monkeypatch.setattr(seal.cost, "clean", dirty)
    out = tmp_path / "release"
    with pytest.raises(ValueError, match="Dirty"):
        seal.release(tmp_path, "wrong", out)
    with pytest.raises(ValueError, match="Dirty"):
        report.report(tmp_path, "wrong", tmp_path, "no", out)
    assert not out.exists()


def test_signed_role_error_averages_seats_then_banks_then_redraws_then_hands():
    records = []
    for i, w, n, error in [(0, 0, 2, 1), (0, 1, 1, -1), (1, 0, 0, 0), (1, 1, 1, 4)]:
        for repeat in (0, 1):
            delta = repeat * 2 - 1
            seats = [
                dict(
                    offset=p + 1,
                    role="other" if p < n else "partner",
                    T=error + delta,
                    H=-2 * error + delta,
                )
                for p in range(3)
            ]
            records.append(
                dict(
                    cluster=i,
                    id=f"{i}-{w}",
                    world=w,
                    repeat=repeat,
                    values={"one": dict(ess=1, peak=0.1, roles=seats)},
                )
            )

    def other(items):
        return summary.detail(items, "one")["role_errors"]["other"]

    assert other(records[:4]) == dict(T=0, H=0, hands=1, views=2)
    assert other(records[4:]) == dict(T=4, H=-8, hands=1, views=1)
    assert other(records) == dict(T=2, H=-4, hands=2, views=3)
