"""Small synthetic records. Never invoke a native driver or use study holdings."""

from copy import deepcopy
from math import log

import pytest

from experiments.mechanism import lead_cost, lead_report
from experiments.mechanism import lead_metrics as metrics
from experiments.mechanism import lead_seal as seal
from experiments.ordered_study.files import lines, put
from rl.measurement import digest


def test_reject_dirty_or_unsealed_before_export_or_report(tmp_path, monkeypatch):
    def dirty():
        raise ValueError("Dirty reader")

    out = tmp_path / "fresh"
    with monkeypatch.context() as m:
        m.setattr(lead_cost, "clean", dirty)
        m.setattr(lead_report, "clean", dirty)
        with pytest.raises(ValueError, match="Dirty"):
            seal.release(tmp_path, "unknown", out)
        with pytest.raises(ValueError, match="Dirty"):
            lead_report.report(tmp_path, "unknown", tmp_path, "unknown", out)
    monkeypatch.setattr(lead_cost, "clean", lambda: "clean")
    monkeypatch.setattr(seal, "run", lambda *_: pytest.fail("launched"))
    put(tmp_path / "complete.json", {})
    with pytest.raises(ValueError, match="Unverified"):
        seal.release(tmp_path, "unknown", out)
    put(tmp_path / "seal.json", {})
    with pytest.raises(ValueError, match="Unverified"):
        seal.load(tmp_path, "unknown", tmp_path, "unknown")
    assert not out.exists()


def example(card, i):
    view = dict(
        contract="Test",
        phase="play",
        prefix=[79, card],
        actor=1,
        leader=0,
        legal=13,
        observation="a" * 16,
        teacher=(1, "a" * 16),
        uniform=(2, "b" * 16),
    )
    cards = list(range(13)) + list(range(26, 52))
    cards.remove(card)
    block = [
        ["case", str(i), "Play", view["observation"]],
        ["public", "1", "2", "32", "-", "-", "0", "-"],
        ["voids", "0", "0", "0", "0"],
        ["legal", "13", "18"],
        ["bids", "0:79"],
        ["known", *[f"{c}:1" for c in range(13, 26)]],
        ["feasible", *[f"{c}:13" for c in cards]],
        ["truth", *[f"{c}:{c // 13}" for c in cards]],
        ["actual", "0", "12", "1"],
        *[["facts", str(i), str(3 + int(i == 3)), "10"] for i in range(4)],
    ]
    return view, block


def test_label_replay_validates_groups_and_both_physical_hands(tmp_path):
    a, x = example(1, 0)
    b, y = example(2, 1)

    def inspect():
        (tmp_path / "lead_truth.out").write_text(
            "".join(" ".join(row) + "\n" for row in x + y)
        )
        return seal.inspect(tmp_path, [a, b])

    one, two = inspect()
    assert one["menu"] == two["menu"] == [13, 18]
    assert len(metrics.uncertain(one["label"]) & metrics.uncertain(two["label"])) == 37
    y[8][-1] = "3"
    with pytest.raises(ValueError, match="actual group"):
        inspect()
    y[8][-1] = "1"
    y[7][1], y[7][-1] = "0:3", "51:0"
    with pytest.raises(ValueError, match="Different pre-lead"):
        inspect()


def sample():
    case = dict(prefix=[79, 1], contract="Test")
    label = dict(
        truth={3: 0, 4: 2, 5: 3}, feasible={3: 5, 4: 5, 5: 8}, events=[(0, 79)]
    )
    base = {3: [0.5, 0, 0.5, 0], 4: [0.5, 0, 0.5, 0], 5: [0, 0, 0, 1]}
    smooth = {3: [1, 0, 0, 0], 4: [1, 0, 0, 0], 5: [0, 0, 0, 1]}
    bank = dict(
        events=label["events"],
        keys=["a", "b"],
        work=[0] * 4,
        owners=dict(B=base, S=smooth, R=base),
        mass={a: [0, 2, 2, 0.5, 2] for a in metrics.ARMS},
    )
    return case, bank, label


def test_score_sign_floors_zeros_feasible_and_empty_sets():
    case, bank, label = sample()
    full = metrics.losses(case, bank, label)
    assert full["B"]["log"] == pytest.approx(log(2))
    assert full["S"]["zeros"] == 1
    assert full["R-B"]["log"] == 0
    assert full["S-B"]["fine"] > full["S-B"]["log"] > full["S-B"]["coarse"] > 0
    assert metrics.losses(case, bank, label, {3})["S-B"]["log"] == pytest.approx(
        -log(0.9995) - log(2)
    )
    assert metrics.losses(case, bank, label, {5}) is None
    bank["owners"]["S"][5] = [0, 0, 0.5, 0.5]
    with pytest.raises(ValueError, match="impossible"):
        metrics.losses(case, bank, label)


def test_paired_contrast_resamples_whole_deals_with_zeroes():
    result = metrics.contrast([(3, -1), (7, 0), (9, 4)])
    assert result["mean"] == 1
    assert (result["better"], result["same"], result["worse"]) == (1, 1, 1)
    assert result["worst"] == [dict(deal=9, loss=4)]
    assert result["leave_one_out"] == [-0.5, 2]
    assert result == metrics.contrast([(3, -1), (7, 0), (9, 4)])
    assert metrics.contrast([]) is None
    assert metrics.contrast([(1, 2)])["low"] is None
    with pytest.raises(ValueError, match="Duplicate"):
        metrics.contrast([(3, -1), (3, 2)])


def test_supported_only_keeps_one_vote_per_deal():
    def bank(value, fallback):
        return dict(full={"R-B": dict(log=value)}, cost=dict(fallback=fallback))

    rows = [
        dict(deal=3, banks=[bank(10, False), bank(0, True)]),
        dict(deal=4, banks=[bank(2, False), bank(4, False)]),
        dict(deal=5, banks=[bank(0, True), bank(0, True)]),
    ]
    assert metrics.differences(rows, arm="R") == [(3, 5), (4, 3), (5, 0)]
    assert metrics.differences(rows, arm="R", supported=True) == [(3, 10), (4, 3)]


def test_read_only_seal_rejects_nonzero_charge_and_changed_prefix(tmp_path):
    root, folder = tmp_path / "study", tmp_path / "truth"
    root.mkdir()
    folder.mkdir()
    v, block = example(1, 0)
    v["seed"] = 15
    put(root / "probe.json", {})
    path = folder / "lead_truth.in"
    lines(path, ["15 79,1"])
    result = folder / "lead_truth.out"
    lines(result, [" ".join(r) for r in block])
    log = folder / "lead_truth.log"
    log.write_text("1 passed;\ncharged 0 42\n")
    put(
        folder / "lead_truth.manifest",
        dict(
            binary={},
            revision="source",
            meter=None,
            cap=42,
            cmd=[
                str(root / "probe"),
                "--exact",
                "table::opening_lead::lead_truth",
                "--ignored",
                "--test-threads=1",
                "--show-output",
            ],
            source=digest(path),
        ),
    )
    put(folder / "lead_truth.done", dict(output=digest(result), prices=None))

    def validate():
        return seal.validate(root, dict(remaining=42), folder, [v], "source")

    assert len(validate()) == 1
    log.write_text("1 passed;\ncharged 1 41\n")
    with pytest.raises(ValueError, match="charge"):
        validate()
    log.write_text("1 passed;\ncharged 0 42\n")
    v["prefix"][-1] = 2
    with pytest.raises(ValueError, match="Changed"):
        validate()


def test_repeat_losses_are_averaged_after_scoring():
    case, bank, label = sample()
    other = deepcopy(bank)
    other["owners"]["S"] = bank["owners"]["B"]
    draws = [
        dict(full=metrics.losses(case, arm, label), cost=dict(fallback=False))
        for arm in (bank, other)
    ]
    group = metrics.population([dict(deal=0, banks=draws)], "full")
    assert group["smooth_minus_bids"]["log"]["mean"] == pytest.approx(
        draws[0]["full"]["S-B"]["log"] / 2
    )
    assert group["arms"]["S"]["true_owner_zeros"] == 1


def test_changed_reader_does_not_create_report(tmp_path, monkeypatch):
    folder = tmp_path / "report"
    values = iter(["old", "new"])
    monkeypatch.setattr(lead_report, "clean", lambda: next(values))
    monkeypatch.setattr(seal, "load", lambda *_: (dict(visits=1), [], []))
    monkeypatch.setattr(lead_report, "read", lambda *_: [dict(spent=1)])
    monkeypatch.setattr(lead_report, "narrative", lambda *_: ["test"])
    monkeypatch.setattr(metrics, "summarize", lambda *_: {})
    with pytest.raises(ValueError, match="Changed reader"):
        lead_report.report(
            tmp_path / "study", "pin", tmp_path / "truth", "seal", folder
        )
    assert not folder.exists()


def test_both_branches_and_fallback_in_unconditional_contrast():
    case, bank, label = sample()
    full = metrics.losses(case, bank, label)
    fallback = metrics.losses(
        case, dict(bank, owners={a: bank["owners"]["B"] for a in metrics.ARMS}), label
    )

    def row(branch, loss):
        return dict(
            branch=branch,
            deal=1,
            coincident=False,
            forced=False,
            groups=3,
            size=1,
            banks=[
                dict(
                    full=loss,
                    common=loss,
                    cost=dict(fallback=loss == fallback, visits=1),
                    hits=0,
                    singletons=0,
                    sizes={"1": 64},
                    misses_mass=1,
                    effort={
                        a: dict(ess=1, peak=1, visits=1, per_effective=1)
                        for a in metrics.ARMS
                    },
                )
                for _ in range(2)
            ],
        )

    data = metrics.summarize(
        [row("teacher", full), row("uniform", fallback)],
        dict(pairs=2, visits=4, complete_deals=1, coverage=dict(voluntary=1, forced=0)),
    )
    assert data["teacher_minus_uniform_common"]["mean"] == full["S-B"]["log"]
    assert data["uniform"]["support"]["all_zero"] == 2
    assert data["uniform"]["full"]["raw_minus_bids"]["same"] == 1
    assert data["uniform"]["full"]["raw_supported_only"] is None
    assert "Paired control" in "\n".join(lead_report.narrative(data))
