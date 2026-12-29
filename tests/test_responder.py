import subprocess
from pathlib import Path

import pytest

from experiments.mechanism import responder as pilot
from experiments.ordered_study.files import lines, read


def test_frozen_keys_and_first_eight():
    rows = []
    for i, job in enumerate(pilot.PILOT.jobs):
        deal, stream, *args = map(int, job.split())
        assert (deal, stream, args) == (
            (0xDCE0 << 48) + i,
            (0xDCE1 << 48) + i * 256,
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
    assert list(commands) == ["parity", "label-0", "label-1", "label-2", "replies"]
    for j, (stage, cmds) in enumerate(commands.items(), 1):
        for i, cmd in enumerate(cmds):
            d, p, *values = cmd.split()
            assert int(d) == (0xDCE0 << 48) + i and p == "53"
            if stage == "replies":
                assert list(map(int, values)) == [
                    ((0xDCE0 + x) << 48) + 256 * i + 1 for x in (5, 8, 11)
                ]
            else:
                assert int(values[2]) == ((0xDCE0 + j) << 48) + 256 * i + 1
                assert int(values[3]) == int(values[2]) ^ pilot.XOR
    assert list(pilot.requests([])) == []


@pytest.mark.parametrize("mask", [0, pilot.XOR])
def test_exclude_prior_and_companion_domains(tmp_path, mask, monkeypatch):
    library = tmp_path / "library"
    lines(library, [{"seed": i} for i in range(3048)])
    monkeypatch.setattr(pilot, "LIBRARY", pilot.digest(library))
    source = tmp_path / "prior"
    source.write_text(str(0xDCDF << 48))
    assert pilot.exclusions(library, [source])["distinct"] == 3049
    for domain in (0xDCE0, 0xDCFF):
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


def fake_panel(tmp_path, monkeypatch, design=pilot.PILOT):
    root = tmp_path / "panel"
    probe = tmp_path / "native"
    probe.write_text("test executable placeholder")
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda cmd, **kw: "a" * 64 if cmd[1] == "rev-parse" else "",
    )
    pin = pilot.freeze(
        root,
        probe,
        "b" * 64,
        pilot.digest(probe),
        dict(pilot=pilot.PILOT_FREEZE, pilot_ledger=pilot.PILOT_LEDGER),
        design,
    )
    return root, pin


@pytest.mark.parametrize("plan,stages", [(pilot.PILOT, 6), (pilot.ASSESS, 8)])
def test_process_balance_replay_and_seal(monkeypatch, tmp_path, plan, stages):
    root, pin = fake_panel(tmp_path, monkeypatch, plan)
    balances = []

    def invoke(cmd, env, stdout, **kwargs):
        available = int(env["WIEZEN_VISIT_CAP"])
        assert "--exact" in cmd and "--show-output" in cmd and "--test-threads=1" in cmd
        balances.append(available)
        teacher = "WIEZEN_TEACHER_OUTPUT" in env
        out = Path(env["WIEZEN_TEACHER_OUTPUT" if teacher else "WIEZEN_ORDERED_OUTPUT"])
        out.write_text("raw")
        assert "WIEZEN_PRICES_OUTPUT" not in env
        assert (
            cmd[2]
            == pilot.CAPPED_DRIVERS[
                "teacher" if teacher else "replies" if len(balances) >= 6 else "bank"
            ]
        )
        cost = plan.deals if teacher else 1
        print(f"charged {cost} {available - cost}\n1 passed;", file=stdout)

    monkeypatch.setattr(subprocess, "run", invoke)
    offer = dict(cluster=0, turn=1, prefix=[53], seed=plan.base << 48)
    monkeypatch.setattr(
        pilot,
        "work",
        lambda stage, *_: (
            [1] * (plan.deals if stage == "auctions" else 1),
            {},
            [offer],
        ),
    )
    summary = pilot.execute(root, pin)
    assert balances == [
        plan.cap,
        *[plan.cap - plan.deals - i for i in range(stages - 1)],
    ]
    assert (
        summary["visits"] == plan.deals + stages - 1
        and pilot.execute(root, pin, audit=True) == summary
    )
    assert len(balances) == stages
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


def fake_rows():
    rows = ["case 0 abc 1 0 710 720 730", "legal 52 54"]
    for n in (4, 8):
        for arm in ("base", "unit", "conditioned", "independent"):
            active = arm in ("conditioned", "independent")
            independent = arm == "independent"
            rows.extend(
                [
                    f"reply {n} {arm} 52 0 {n} {10 + active} {int(active)} {n * active} {n * active} {4 * n * active} {n * (1 + independent)} 0",
                    "weights" + " 1" * n,
                    "prices 52:0 54:0",
                    "stream "
                    + " ".join(
                        f"{h:016x}"
                        for h in (
                            1,
                            n // 4,
                            3 * independent,
                            (2 + n // 4) * independent,
                            0,
                            0,
                            0,
                            8,
                            int(active),
                        )
                    ),
                ]
            )
            for seat in (0, 2, 3):
                for name, width in (("T", 14), ("H", 38)):
                    rows.append(
                        f"forecast {arm} {seat} {name} "
                        + " ".join(f"{i}:{int(i == 0)}" for i in range(width))
                    )
    return (
        [dict(observation="abc", actor=1, asker=0, legal=[52, 54])],
        rows + ["verified 1"],
        ["0 53 710 720 730"],
    )


def test_only_inclusive_visits_and_costs():
    totals, costs = pilot.costs_by_arm(*fake_rows())
    assert totals == [84] and len(costs) == 8
    assert sum(c["score_visits"] for c in costs.values()) == 4
    assert costs["8-independent"]["bank_worlds"] == 16
    assert costs["4-unit"]["calls"] == 0


@pytest.mark.parametrize(
    "index,old,new",
    [
        (0, "710", "712"),
        (0, "abc", "def"),
        (1, "52 54", "54 52"),
        (2, "base", "unit"),
        (3, "1", "2"),
        (4, "52:0", "52:nan"),
        (5, "0001", "0002"),
        (6, "0:1", "0:0"),
        (12, "52", "54"),
        (14, "54:0", "54:1"),
        (25, "0008", "0009"),
        (35, "0001", "000b"),
        (75, "0003", "0004"),
        (-1, "1", "2"),
    ],
)
def test_bad_stream_or_control(index, old, new):
    offers, rows, commands = fake_rows()
    assert old in rows[index]
    rows[index] = rows[index].replace(old, new, 1)
    with pytest.raises(ValueError):
        pilot.costs_by_arm(offers, rows, commands)


def test_prior_evidence_and_sampler_coverage(tmp_path, monkeypatch):
    prior = tmp_path / "historical"
    prior.write_text(str(0xDCD0 << 48))
    earlier = tmp_path / "earlier"
    earlier.write_text(str(0xDCC0 << 48))
    library = tmp_path / "library"
    lines(library, [{"seed": i} for i in range(3048)])
    (tmp_path / "auctions").mkdir()
    inp = tmp_path / "auctions" / "teacher.in"
    inp.write_text(str(0xDCD1 << 48))
    old = tmp_path / "freeze.json"
    lines(old, [{"excluded": {"files": [pilot.digest(prior), pilot.digest(earlier)]}}])
    stages = tmp_path / "ledger.jsonl"
    lines(stages, [{"name": "auctions", "hashes": {"teacher.in": pilot.digest(inp)}}])
    for key, path in (("PREVIOUS", old), ("LEDGER", stages), ("LIBRARY", library)):
        monkeypatch.setattr(pilot, key, pilot.digest(path))
    seals = []
    for stage in ("smoke", "counts"):
        folder = tmp_path / stage
        folder.mkdir()
        (folder / "before.micro").write_text(f"row 0 0 0 0 {0xDC41 << 48}")
        (folder / "before.views").write_text(f"view 0 group {0xDC40 << 48}")
        seal = folder / "seal.json"
        lines(seal, [{"hashes": {f.name: pilot.digest(f) for f in folder.iterdir()}}])
        seals.append(pilot.digest(seal))
    monkeypatch.setattr(pilot, "SAMPLERS", {"picker": seals})

    def scan(files):
        return pilot.inventory(tmp_path, [tmp_path], library, files)

    assert scan([prior, earlier])["sampler_streams"] == 2
    with pytest.raises(ValueError, match="Missing prior"):
        scan([earlier])
    (folder / "before.views").write_text("changed")
    with pytest.raises(ValueError, match="Changed sampler"):
        scan([prior, earlier])
    inp.write_text("changed")
    with pytest.raises(ValueError, match="Changed prior"):
        scan([prior, earlier])


def test_rejected_unbudgeted_replies(tmp_path):
    from experiments.ordered_study.files import run

    (tmp_path / "probe").write_text("no native jobs")
    lines(tmp_path / "probe.json", [{"sha": pilot.digest(tmp_path / "probe")}])
    with pytest.raises(ValueError, match="remaining budget"):
        run(tmp_path, tmp_path, "replies", ["0 53 710 720 730"])


def test_no_opener_preserves_exits_and_skips_all_followups(tmp_path):
    data = tmp_path / "auctions"
    rows = []
    for i, job in enumerate(pilot.PILOT.jobs):
        stream = job.split()[1]
        rows.extend(
            [
                f"step {i} 0 Auction a 2 2 {stream} 52 5 192 0 Auction 52,53 2",
                f"end {i} Done",
            ]
        )
    lines(data, rows)
    costs, support, offers = pilot.work("auctions", data, [])
    assert costs == [5] * 16
    assert support["openers"] == support["offers"] == 0 and support["exits"] == {
        "Done": 16
    }
    assert not list(pilot.requests(offers))


@pytest.mark.parametrize(
    "events,worlds,scorer",
    [(0, 0, 0), (0, 16, 1), (3, 16, 1), (4, 15, 1), (5, 16, 1), (4, 16, 0)],
)
def test_joint_scorer_corruption(events, worlds, scorer):
    offers, rows, commands = fake_rows()
    for i in (22, 32):
        fields = rows[i].split()
        assert fields[8] == "4"
        fields[9:11] = [str(events), str(worlds)]
        rows[i] = " ".join(fields)
        rows[i + 3] = rows[i + 3].rsplit(" ", 1)[0] + f" {scorer:016x}"
    with pytest.raises(ValueError, match="Invalid arm charges|Invalid bank or scorer"):
        pilot.costs_by_arm(offers, rows, commands)


def test_scored_worlds_need_no_tree_visits():
    offers, rows, commands = fake_rows()
    for i in range(2, 82, 10):
        fields = rows[i].split()
        fields[6:8] = ["0", "0"]
        rows[i] = " ".join(fields)
    totals, detail = pilot.costs_by_arm(offers, rows, commands)
    assert totals == [0]
    assert detail["4-conditioned"]["score_worlds"] == 16
    assert detail["8-independent"]["events"] == 8


def test_assessment_disjoint_repeats_and_companions():
    plan = pilot.ASSESS
    assert (plan.deals, plan.limit, plan.cap) == (144, 64, 36_000_000_000)
    assert len(set(plan.jobs)) == 144 and set(plan.jobs).isdisjoint(pilot.PILOT.jobs)
    offers = []
    for i, job in enumerate(plan.jobs):
        d, s, *args = map(int, job.split())
        assert d == (0xDCF0 << 48) + i and s == (0xDCF1 << 48) + i * 256
        assert args == [192, 0, 256]
        offers.append(dict(seed=d, cluster=i, turn=3, prefix=[53, 52, 52]))
    stages = dict(pilot.requests(offers, plan))
    assert list(stages) == [
        "parity",
        "label-0",
        "label-1",
        "label-2",
        "replies-0",
        "replies-1",
        "replies-2",
    ]
    for i in range(len(offers)):
        keys = []
        for j, (name, commands) in enumerate(stages.items()):
            fields = commands[i].split()
            assert fields[:2] == [str(offers[i]["seed"]), "53,52,52"]
            if name.startswith("replies"):
                triple = list(map(int, fields[2:]))
                assert triple == [
                    ((0xDCF1 + j + d) << 48) + 256 * i + 3 for d in (0, 3, 6)
                ]
                keys += triple
            else:
                a, b = map(int, fields[4:6])
                assert a ^ pilot.XOR == b
                keys.append(a)
        assert sorted(keys) == [
            (tag << 48) + i * 256 + 3 for tag in range(0xDCF1, 0xDCFE)
        ]


def test_pilot_input_identity_and_no_predictions(tmp_path, monkeypatch):
    prior = tmp_path / "freeze.json"
    lines(prior, [{"excluded": {}}])
    ledger = tmp_path / "ledger.jsonl"
    entries = []
    for i in range(6):
        path = tmp_path / str(i)
        path.mkdir()
        data = path / "a.in"
        data.write_text(str(i))
        entries.append(
            dict(name=str(i), hashes={"a.in": pilot.digest(data), "a.out": "no access"})
        )
    lines(ledger, entries)
    monkeypatch.setattr(pilot, "PILOT_FREEZE", pilot.digest(prior))
    monkeypatch.setattr(pilot, "PILOT_LEDGER", pilot.digest(ledger))
    assert len(pilot.pilot_inputs(tmp_path)[1]) == 6
    data.write_text("changed")
    with pytest.raises(ValueError, match="Changed pilot"):
        pilot.pilot_inputs(tmp_path)


@pytest.mark.parametrize("mask", [0, pilot.XOR])
def test_assessment_excludes_all_pilot_and_prior_inputs(tmp_path, monkeypatch, mask):
    library = tmp_path / "library"
    lines(library, [{"seed": i} for i in range(3048)])
    monkeypatch.setattr(pilot, "LIBRARY", pilot.digest(library))
    source = tmp_path / "pilot.in"
    lines(source, pilot.PILOT.jobs)
    assert pilot.exclusions(library, [source], pilot.ASSESS)["distinct"] == 3080
    source.write_text(str((0xDCF0 << 48) ^ mask))
    with pytest.raises(ValueError, match="collision"):
        pilot.exclusions(library, [source], pilot.ASSESS)
