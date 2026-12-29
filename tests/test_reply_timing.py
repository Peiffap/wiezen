"""Synthetic clocks and channels only. These tests never start a search."""

import copy
import json
from types import SimpleNamespace

import pytest

from experiments import fixed_pair
from experiments import reply_audit as audit
from experiments import reply_timing as timing


def fixture(monkeypatch):
    cases = [
        dict(
            id=i,
            phase=p,
            source=s,
            observation=str(i),
            stream=(50 << 56) + i,
            legal=legal,
        )
        for i, (p, legal, s) in enumerate(
            [
                ("bid", [53, 52], "ordinary"),
                ("bid", [54, 52], "constructed"),
                ("alone", [80, 81], "ordinary"),
                ("alone", [80, 81], "constructed"),
            ]
        )
    ]

    def channel(name):
        def send(req):
            c, n, stream, trace = req
            assert stream == c["stream"] and n == 96
            k = 0 if c["phase"] == "alone" else 48
            result = dict(
                choice=c["legal"][0],
                draws=n,
                full=n,
                confirmations=k,
                visits=200 if name == "A" else 140,
                grouped=0,
                eliminated=0,
                value=0.0,
                positive=0.25,
                elapsed_ms=10.0 if name == "A" else 8.0,
                wall_ms=11.0,
                actions=[],
            )
            if trace:
                result.update(
                    allocation="paired",
                    actions=[[a, 0.0, n] for a in c["legal"]],
                    positive_actions=[0.25, 0.25],
                    gap_se=[None, None],
                    comparisons=[{}, {}],
                    effective=96,
                    bid_trace=[
                        dict(action=a, screen_n=48 if k else n, confirm_n=0)
                        for a in (c["legal"] if k else c["legal"][:1])
                    ],
                )
            state.result = result

        state = SimpleNamespace(send=send, recv=lambda: state.result)
        return state

    rows = list(
        fixed_pair.compare(
            {k: channel(k) for k in "AB"}, cases, 96, 12, trace_first=True
        )
    )
    monkeypatch.setattr(
        audit,
        "REFERENCE",
        audit.signature(
            [
                {arm: audit.check_result(c, r[arm], True) for arm in "AB"}
                for c, r in zip(cases, rows)
            ]
        ),
    )
    return rows, cases


def test_timing_two_denominators(monkeypatch):
    rows, cases = fixture(monkeypatch)
    for r in rows[:12]:
        r["B"]["elapsed_ms"] = 10000
    result = audit.analyze(rows, cases)
    assert result["verified_pairs"] == 52
    overall = result["phases"]["all"]
    assert overall["pairs"] == 40
    assert overall["work"]["visits"] == [8000, 5600]
    assert overall["visits_s"] == pytest.approx([20000, 17500])
    assert overall["elapsed_reduction_pct"] == pytest.approx(20)
    assert overall["timing"] == overall["case_mix"] == [25, 25]
    assert overall["order"] == {"AB": 25, "BA": 25}
    assert overall["wall"] == 0


@pytest.mark.parametrize(
    "damage",
    [
        lambda r: r.pop(),
        lambda r: r[0].update(order="AB"),
        lambda r: r[4].update(stream=1),
        lambda r: r[1]["B"]["comparisons"][0].update(paired_gap=1),
        lambda r: r[0]["A"]["actions"].reverse(),
        lambda r: [r[2][a]["bid_trace"].clear() for a in "AB"],
        lambda r: [r[5][a].update(bid_trace=[]) for a in "AB"],
        lambda r: r[-1]["B"].update(visits=201),
        lambda r: r[19]["B"].update(visits=139),
        lambda r: r[16]["A"].update(elapsed_ms=float("nan")),
        lambda r: [r[8][a].update(value=-0.0) for a in "AB"],
        lambda r: [r[9][a].update(full=95) for a in "AB"],
    ],
)
def test_forbid_drift_in_trace_warmup_and_timing(monkeypatch, damage):
    rows, cases = fixture(monkeypatch)
    damage(rows)
    with pytest.raises(ValueError):
        audit.analyze(rows, cases)


def test_same_binary_and_harness_required(tmp_path):
    plan = dict(harness="driver", build=dict(sha="binary"))
    meta = dict(
        native="binary",
        api=14,
        python="3.15.3",
        rayon="1",
        auction="clockwise_reopen_v1",
        rust_a_auction="paired_screen_v2",
        rank_grouping="completed_tricks_v1",
        paired_review=1,
        dirty=False,
        checkout="driver",
    )
    workers = dict(A=meta, B=copy.copy(meta))
    timing.identity(workers, plan)
    for field in ("native", "api", "checkout", "rust_a_auction", "dirty", "rayon"):
        bad = copy.deepcopy(workers)
        for arm in "AB":
            bad[arm][field] = "changed"
        with pytest.raises(ValueError):
            timing.identity(bad, plan)
    (tmp_path / "pair").mkdir()
    (tmp_path / "pair/settings.json").write_text(
        json.dumps(dict(plan, workers=workers))
    )
    path = tmp_path / "load.jsonl"
    path.write_text('{"max_cpu":5,"sum_cpu":21}\n' * 5)
    timing.check_saved(tmp_path, plan)
    path.write_text(path.read_text() + '{"max_cpu":25,"sum_cpu":30}\n')
    with pytest.raises(ValueError):
        timing.check_saved(tmp_path, plan)


def test_saved_audit_checks_log_identity_and_complete_panel(tmp_path, monkeypatch):
    rows, cases = fixture(monkeypatch)
    plan = dict(harness="driver", build=dict(sha="binary"))
    meta = dict(
        native="binary",
        api=14,
        python="3.15.3",
        rayon="1",
        auction="clockwise_reopen_v1",
        rust_a_auction="paired_screen_v2",
        rank_grouping="completed_tricks_v1",
        paired_review=1,
        dirty=False,
        checkout="driver",
    )
    monkeypatch.setattr(timing, "inputs", lambda *_: (None, cases, plan))
    pair = tmp_path / "pair"
    pair.mkdir()
    with pytest.raises(FileNotFoundError):
        timing.audit(None, None, tmp_path)
    (pair / "settings.json").write_text(
        json.dumps(dict(plan, workers=dict(A=meta, B=meta)))
    )
    (pair / "pairs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (tmp_path / "load.jsonl").write_text('{"max_cpu":5,"sum_cpu":21}\n' * 5)
    (tmp_path / "verified.json").write_text(json.dumps(timing.hashes(tmp_path)))
    report = timing.audit(None, None, tmp_path)
    assert report["verified_pairs"] == 52
    (pair / "pairs.jsonl").write_text("")
    with pytest.raises(ValueError, match="Changed outputs"):
        timing.audit(None, None, tmp_path)


def test_wrong_binary_or_checkout_fails_before_launch(tmp_path, monkeypatch):
    from rl.measurement import digest

    root = tmp_path.resolve()
    cases = root / "panel/cases.jsonl"
    cases.parent.mkdir()
    cases.write_text("{}\n")
    monkeypatch.setattr(timing.reply_panel, "CASES", digest(cases))
    path = root / "binary-native/example.so"
    installed = root / "native/wiezen_core/example.so"
    for p in (path, installed):
        p.parent.mkdir(parents=True)
        p.write_bytes(b"fixture")
    meta = dict(
        source=timing.reply_panel.SOURCE,
        tree=timing.TREE,
        rust_tree=timing.RUST,
        dirty=False,
        path="binary-native/example.so",
        sha=digest(path),
    )
    monkeypatch.setattr(
        timing, "capture", lambda *args: meta["source"] if args[-1] == "HEAD" else ""
    )
    m = root / "native.json"
    m.write_text(json.dumps(meta))
    pin = digest(m)
    assert timing.inputs(root, pin)[0] == path
    with pytest.raises(ValueError):
        timing.inputs(root, "wrong")
    m.write_text(json.dumps(dict(meta, source="other")))
    with pytest.raises(ValueError):
        timing.inputs(root, digest(m))
    m.write_text(json.dumps(meta))
    path.write_bytes(b"stale")
    with pytest.raises(ValueError):
        timing.inputs(root, pin)


def test_worker_guard_veto_keeps_no_seal(monkeypatch, tmp_path):
    out = tmp_path / "blocked"
    monkeypatch.setattr(timing, "inputs", lambda *_: (None, [], {}))

    def veto(*_):
        raise ValueError("contested")

    monkeypatch.setattr(timing.quiet_pair, "sample", veto)
    with pytest.raises(ValueError, match="contested"):
        timing.launch(tmp_path, "pin", out)
    assert not (out / "verified.json").exists()
    assert not (out / "pair").exists()
