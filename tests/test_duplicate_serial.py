"""Simulated records, host and clock only. The native driver never executes."""

import struct
import subprocess
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_duplicate_pilot import DEALS, SUCCESS, export, receipts

from experiments import duplicate_pilot as p
from experiments import duplicate_serial as s
from experiments.ordered_study.files import lines
from rl.measurement import digest


@pytest.fixture
def bench(tmp_path, monkeypatch):
    state = SimpleNamespace(
        now=0, busy=False, hang=False, stop=False, calls=[], killed=[]
    )

    def now():
        state.now += 1000
        return state.now

    def advance(seconds):
        state.now += int(seconds * p.SECOND)

    def host(group, remaining):
        return dict(max_cpu=1, sum_cpu=60 if state.busy and group else 1, healthy=True)

    class Process:
        pid = 123
        returncode = None

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def poll(self):
            return self.returncode

        def wait(self, timeout=None):
            if timeout is not None and (state.busy or state.hang):
                advance(2500 if state.hang else 1)
                raise subprocess.TimeoutExpired("synthetic", timeout)
            self.returncode = -9 if state.killed else (101 if state.stop else 0)
            return self.returncode

    def fake(folder, binary, test, cap=None):
        state.calls.append((test, cap))
        if test == p.EXPORT:
            assert cap is None and binary.name == "emitter"
            lines(folder / "records", (line.rstrip() for line in export()))
            (folder / "log").write_text(SUCCESS)
        else:
            assert test == p.wire.TEST and binary.name == "game"
            item = next(state.items)
            assert cap == item.cap
            if state.busy:
                item = replace(item, log="")
                (folder / "records").write_bytes(
                    b"step 0 0 0 auction 0 2 53 5 0.1 0.5\nstep 0 0 1 play 1"
                )
            elif state.stop:
                item = replace(item, log="")
                (folder / "records").write_text("stopped 0 0 0 0 1000 2 2 0 failed\n")
            else:
                (folder / "records").write_text(item.stream.read())
            (folder / "log").write_text(item.log)
        return Process()

    monkeypatch.setattr(s, "native", fake)
    monkeypatch.setattr(s, "time", SimpleNamespace(monotonic_ns=now, sleep=advance))
    monkeypatch.setattr(s, "host", host)
    monkeypatch.setattr(s, "clean", lambda: "abc")
    monkeypatch.setattr(
        s, "os", SimpleNamespace(killpg=lambda pid, sig: state.killed.append(pid))
    )
    base = tmp_path / "registration"
    req = tmp_path / "requests"
    lines(req, (" ".join(map(str, row)) for row in p.schedule(DEALS)))
    prior = tmp_path / "prior.bin"
    prior.write_bytes(struct.pack(">Q", 999))
    game, emitter = tmp_path / "probe", tmp_path / "export"
    for path, attribute in ((game, "GAME"), (emitter, "EMITTER")):
        path.write_text(attribute)
        monkeypatch.setattr(s, attribute, digest(path))
    pin = s.prepare(base, game, emitter, req, prior, digest(prior))
    plan = s.approved_plan(base, pin)
    state.items = receipts(plan)
    return state, base, pin


def test_separate_approval_and_blind_full_audit(bench):
    state, base, pin = bench
    assert state.calls == [(p.EXPORT, None)]
    with pytest.raises(ValueError, match="Unapproved"):
        s.run(base, "wrong")
    assert not (base / "pilot").exists()
    seal = s.run(base, pin)
    assert state.calls[1:] == [(p.wire.TEST, p.VISITS - 40 * i) for i in range(48)]
    report = s.verify(base, pin, seal)
    assert report["visits"] == 1920 and not report["precision"]["paired_passes"]
    assert "independent review pending" in (base / "pilot/index.html").read_text()
    assert "gap" not in str(report)
    with pytest.raises(FileExistsError):
        s.run(base, pin)
    (base / "pilot/11/log").write_text("damaged")
    with pytest.raises(ValueError, match="Changed stage"):
        s.verify(base, pin, seal)


@pytest.mark.parametrize("reason", ["busy", "hang", "stop"])
def test_stop_first_fault_and_no_retry(bench, reason):
    state, base, pin = bench
    setattr(state, reason, True)
    with pytest.raises(
        ValueError,
        match={"busy": "Contested", "hang": "ceiling", "stop": "including 2"}[reason],
    ):
        s.run(base, pin)
    assert len(state.calls) == 2
    assert state.killed == ([] if state.stop else [123])
    assert (base / "pilot/failed.json").exists()
    assert not (base / "pilot/complete.json").exists()
    assert "Stopped" in (base / "pilot/index.html").read_text()


def test_app_veto_before_any_game(bench, monkeypatch):
    state, base, pin = bench
    monkeypatch.setattr(s, "host", lambda *_: dict(healthy=False, max_cpu=1, sum_cpu=1))
    with pytest.raises(ValueError, match="unhealthy"):
        s.run(base, pin)
    assert state.calls == [(p.EXPORT, None)]
    assert (base / "pilot/failed.json").exists()


def test_changed_plan_rejected_before_launch(bench):
    state, base, pin = bench
    (base / "game").write_text("replacement")
    with pytest.raises(ValueError, match="Changed registration"):
        s.run(base, pin)
    assert state.calls == [(p.EXPORT, None)]


def test_interrupted_stage_preserves_partial_cost_and_veto(bench):
    state, base, pin = bench
    state.busy = True
    with pytest.raises(ValueError, match="Contested"):
        s.run(base, pin)
    folder = base / "pilot"
    (failed,) = s.read(folder / "failed.json")
    assert "Contested" in failed["reason"]
    assert failed["verified_visits"] == 0 and failed["complete"] == 0
    assert failed["partial"] == dict(
        files=s.hashes(folder / "00", s.OUTPUT),
        returncode=-9,
        recorded_visits=5,
        final_debit="unknown",
    )


@pytest.mark.parametrize("busy", [True, False])
def test_last_receipt_included_in_guard(bench, monkeypatch, busy):
    state, base, pin = bench
    original = s.saved

    def saved(folder, count):
        yield from original(folder, count)
        state.now += 2 * p.SECOND
        state.finished = state.now

    monkeypatch.setattr(s, "saved", saved)
    monkeypatch.setattr(
        s,
        "host",
        lambda *_: dict(
            healthy=True,
            max_cpu=1,
            sum_cpu=60 if busy and hasattr(state, "finished") else 1,
        ),
    )
    folder = base / "pilot"
    if busy:
        with pytest.raises(ValueError, match="Contested"):
            s.run(base, pin)
        assert not (folder / "complete.json").exists()
        assert not (folder / "summary.json").exists()
    else:
        s.run(base, pin)
        (done,) = s.read(folder / "complete.json")
        (summary,) = s.read(folder / "summary.json")
        assert (
            done["end"]
            == s.read(folder / "load.jsonl")[-1][0]
            == sum(summary["host_ns"].values())
        )
        assert summary["host_ns"]["idle"] >= 17 * p.SECOND
