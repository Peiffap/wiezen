import subprocess
from pathlib import Path

import pytest

from experiments.mechanism import continuation as pilot
from experiments.ordered_study.files import lines, read


def test_frozen_keys_and_first_eight():
    rows = []
    for i, job in enumerate(pilot.PILOT.jobs):
        deal, stream, *args = map(int, job.split())
        assert (deal, stream, args) == (
            (0xDCC0 << 48) + i,
            (0xDCC1 << 48) + i * 256,
            [192, 0, 256],
        )
        rows.extend(
            [
                f"step {i} 0 Auction a 2 2 {stream} 53 5 192 0 Auction 52,53 2",
                f"step {i} 1 Auction b 3 2 {stream + 1} 52 6 192 0 Auction 52,54 2",
                f"end {i} Done",
            ]
        )
    games, offers = pilot.volunteer.panel(rows, pilot.PILOT.jobs, limit=8)
    assert len(games) == 16 and [c["cluster"] for c in offers] == list(range(8))
    commands = dict(pilot.requests(offers))
    assert len(commands) == 6
    for j, (stage, cmds) in enumerate(commands.items()):
        for i, cmd in enumerate(cmds):
            d, p, kind, n, s, k, *_ = cmd.split()
            assert int(d) == (0xDCC0 << 48) + i and p == "53"
            offset = [1, 2, 3, 4, 5, 11][j]
            assert int(s) == ((0xDCC0 + offset) << 48) + 256 * i + 1
            if stage == "proxy-0":
                assert int(k) == (0xDCC8 << 48) + 256 * i + 1
            else:
                assert int(k) == int(s) ^ pilot.XOR


@pytest.mark.parametrize("mask", [0, pilot.XOR])
def test_exclude_prior_and_companion_domains(tmp_path, mask, monkeypatch):
    library = tmp_path / "library"
    lines(library, [{"seed": i} for i in range(3048)])
    monkeypatch.setattr(pilot, "LIBRARY", pilot.digest(library))
    source = tmp_path / "prior"
    source.write_text(str(0xDCBF << 48))
    assert pilot.exclusions(library, [source])["distinct"] == 3049
    for domain in (0xDCC0, 0xDCDF):
        source.write_text(str((domain << 48) ^ mask))
        with pytest.raises(ValueError, match="collision"):
            pilot.exclusions(library, [source])


@pytest.mark.parametrize(
    "row",
    ["", "charged 7 3\ncharged 7 3", "charged 7 2", "charged 11 -1", "charged -1 11"],
)
def test_failed_accounting(row):
    with pytest.raises(ValueError):
        pilot.charge(row + "\n1 passed;", 10)


def test_pair_cost_counts_extra_once_and_preserves_no_change(tmp_path):
    c = dict(actor=0, legal=[52, 54], phase="bid", observation="abc")
    out = tmp_path / "out"
    data = [
        "case 0 Auction abc",
        "continuation 0 16 20 18 25 5 1 1 15 1",
        "join 0 1 0 0 0 -2 1 5",
        *[f"join {i} 1 1 1 1 2 2 0" for i in range(1, 16)],
        *[
            f"forecast {arm} {mode} 16 {action} 1 0.5"
            for arm in "AU"
            for mode in ("continue", "stand")
            for action in (52, 54)
        ],
    ]
    lines(out, data)
    costs, detail, _ = pilot.work("continuation-0", out, [c])
    assert costs == [63] and detail == dict(A=20, U=18, shadow=25, extra_in_shadow=5)
    for i, bad in [
        (1, data[1].replace("25", "30")),
        (2, data[2].replace("0 0 0", "0 0 1")),
        (3, data[3][:-1] + "1"),
        (-1, data[-2]),
    ]:
        changed = data.copy()
        changed[i] = bad
        out.write_text("\n".join(changed))
        with pytest.raises(ValueError):
            pilot.work("continuation-0", out, [c])


def fake_panel(tmp_path, monkeypatch):
    root = tmp_path / "panel"
    probe = tmp_path / "native"
    probe.write_text("test executable placeholder")
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda cmd, **kw: "a" * 64 if cmd[1] == "rev-parse" else "",
    )
    pin = pilot.freeze(root, probe, "b" * 64, pilot.digest(probe), {})
    return root, pin


def test_process_balance_replay_and_seal(monkeypatch, tmp_path):
    root, pin = fake_panel(tmp_path, monkeypatch)
    balances = []

    def invoke(cmd, env, stdout, **kwargs):
        available = int(env["WIEZEN_VISIT_CAP"])
        assert "--exact" in cmd and "--show-output" in cmd and "--test-threads=1" in cmd
        balances.append(available)
        teacher = "WIEZEN_TEACHER_OUTPUT" in env
        out = Path(env["WIEZEN_TEACHER_OUTPUT" if teacher else "WIEZEN_ORDERED_OUTPUT"])
        out.write_text("raw")
        if "WIEZEN_PRICES_OUTPUT" in env:
            Path(env["WIEZEN_PRICES_OUTPUT"]).touch()
        cost = 16 if teacher else 1
        print(f"charged {cost} {available - cost}\n1 passed;", file=stdout)

    monkeypatch.setattr(subprocess, "run", invoke)
    offer = dict(cluster=0, turn=1, prefix=[53], seed=0xDCC0 << 48)
    monkeypatch.setattr(
        pilot,
        "work",
        lambda stage, *_: ([1] * (16 if stage == "auctions" else 1), {}, [offer]),
    )
    summary = pilot.execute(root, pin)
    assert balances == [pilot.PILOT.cap - x for x in [0, 16, 17, 18, 19, 20, 21]]
    assert summary["visits"] == 22 and pilot.execute(root, pin, audit=True) == summary
    assert len(balances) == 7
    with pytest.raises(FileExistsError):
        pilot.execute(root, pin)
    (root / "label-1" / "bank.out").write_text("different")
    with pytest.raises(ValueError, match="Changed study stage"):
        pilot.execute(root, pin, audit=True)


def test_overrun_never_runs_next_stage(monkeypatch, tmp_path):
    root, pin = fake_panel(tmp_path, monkeypatch)

    def fail(cmd, stdout, **kwargs):
        print('Error: "visit cap exceeded by 71"', file=stdout)
        raise subprocess.CalledProcessError(101, cmd)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        pilot.execute(root, pin)
    assert read(root / "incomplete.json")[0]["overshoot"] == 71
    assert not (root / "complete.json").exists() and not (root / "parity").exists()


def test_assessment_disjoint_replicates_and_companions():
    plan = pilot.ASSESS
    assert (plan.deals, plan.limit, plan.repeats, plan.cap) == (
        144,
        64,
        3,
        36_000_000_000,
    )
    assert len(set(plan.jobs)) == 144 and set(plan.jobs).isdisjoint(pilot.PILOT.jobs)
    offers = []
    for i, job in enumerate(plan.jobs):
        d, s, *_ = map(int, job.split())
        assert d == (0xDCD0 << 48) + i and s == (0xDCD1 << 48) + i * 256
        offers.append(dict(seed=d, cluster=i, turn=3, prefix=[53, 52, 52]))
    stages = dict(pilot.requests(offers, plan))
    assert len(stages) == 10
    for i in range(len(offers)):
        keys = []
        for name, commands in stages.items():
            a, b = map(int, commands[i].split()[4:6])
            keys.append(a)
            if name.startswith("proxy-"):
                keys.append(b)
            else:
                assert a ^ pilot.XOR == b
        assert sorted(keys) == [
            (tag << 48) + i * 256 + 3 for tag in range(0xDCD1, 0xDCDE)
        ]


def test_new_exclusions_keep_pilot_inputs_but_reject_assessment_xor(
    tmp_path, monkeypatch
):
    library = tmp_path / "library"
    lines(library, [{"seed": i} for i in range(3048)])
    monkeypatch.setattr(pilot, "LIBRARY", pilot.digest(library))
    src = tmp_path / "pilot.in"
    lines(src, pilot.PILOT.jobs)
    assert pilot.exclusions(library, [src], pilot.ASSESS)["distinct"] == 3080
    src.write_text(str((0xDCD5 << 48) ^ pilot.XOR))
    with pytest.raises(ValueError, match="collision"):
        pilot.exclusions(library, [src], pilot.ASSESS)


def test_all_unchanged_preserves_entire_menu():
    c = dict(actor=0, legal=[52, 54], phase="bid", observation="abc")
    block = [
        r.split()
        for r in [
            "case 0 Auction abc",
            "continuation 0 16 20 18 20 0 0 0 16 0",
            *[f"join {i} 1 1 1 1 2 2 0" for i in range(16)],
            *[
                f"forecast {arm} {mode} 16 {action} 1 0.5"
                for arm in "AU"
                for mode in ("continue", "stand")
                for action in (52, 54)
            ],
        ]
    ]
    assert pilot.pair_cost(c, block)["extra_in_shadow"] == 0
    block[-1][-2] = "2"
    with pytest.raises(ValueError, match="Unchanged contract"):
        pilot.pair_cost(c, block)
    block[-2][-2] = "0"
    with pytest.raises(ValueError, match="Rival"):
        pilot.pair_cost(c, block)
