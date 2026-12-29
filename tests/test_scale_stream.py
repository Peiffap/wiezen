"""One parse of each price file, with the original standalone checks intact."""

from collections import Counter

import pytest

from experiments.mechanism import scale_audit, scale_report, volunteer, volunteer_checks
from experiments.ordered_study.costs import FIELDS
from experiments.ordered_study.files import lines, put, read
from rl.measurement import digest


def fixture(root, n, monkeypatch):
    (root / "probe").write_bytes(b"fixture")
    monkeypatch.setattr(volunteer_checks, "SHA", digest(root / "probe"))
    info = dict(sha=volunteer_checks.SHA, harness="fake", revision=volunteer.SOURCE)
    put(root / "probe.json", info)
    start = volunteer.STUDIES["scale"][0]
    requests = volunteer.teachers(start)
    teacher = []
    for i, job in enumerate(requests):
        seed = int(job.split()[1])
        teacher.append(
            f"step {i} 0 Auction a 3 2 {seed} {53 if i < n else 52} 100 192 0 Auction 52,53 2"
        )
        if i < n:
            teacher.append(
                f"step {i} 1 Auction b 0 2 {seed + 1} {54 if i % 2 else 52} 123 192 0 Auction 52,54 2"
            )
        teacher.append(f"end {i} Play")
    lines(root / "teacher.out", teacher)
    games, offers = volunteer.panel(teacher, requests)
    lines(root / "games.jsonl", games)
    lines(root / "offers.jsonl", offers)
    put(
        root / "sealed.json",
        {f: digest(root / f) for f in ("games.jsonl", "offers.jsonl")},
    )
    if not offers:
        return
    for repeat in range(3):
        for scale in (2, 1):
            folder = root / f"prices-{scale}-{repeat}"
            folder.mkdir()
            src, out, meter = (folder / f for f in ("bank.in", "bank.out", "prices"))
            lines(src, [volunteer.proxy(c, repeat, 4, scale, start) for c in offers])
            blocks = []
            rows = [" ".join(FIELDS)]
            for i, c in enumerate(offers):
                blocks.append(f"case {i} Auction b")
                for action, ev, p in (
                    (52, 0, 0.4 if scale == 2 else 0.3),
                    (54, 1, 0.6 if scale == 2 else 0.7),
                ):
                    blocks.append(f"price 0 {action} {ev} {p}")
                    rows.append(
                        f"{i} 0 0 1 0 - {action} actor 4 100 8 4 0 1 4 30 4 0 0 0 0 0 {ev} {p} 0123456789abcdef"
                    )
            lines(out, blocks)
            lines(meter, rows)
            put(
                folder / "bank.manifest",
                dict(
                    binary=info,
                    revision="fake",
                    meter=0,
                    source=digest(src),
                    cmd=[
                        "probe",
                        "ordered_bank",
                        "--ignored",
                        "--nocapture",
                        "--test-threads=1",
                    ],
                ),
            )
            put(folder / "bank.done", dict(output=digest(out), prices=digest(meter)))

    # Replay is independent of the two price streams. No native decisions here.
    monkeypatch.setattr(
        volunteer_checks,
        "validate",
        lambda cs, *args: [dict(choice=c["choice"], visits=123) for c in cs],
    )


def archive(root, n, monkeypatch):
    fixture(root, n, monkeypatch)
    original = volunteer_checks.stage

    def stage(root, info, name, *args, **kwargs):
        if name == "auctions":
            return root / "teacher.out"
        if name == "parity" or name.startswith("repeat-"):
            return root / "offers.jsonl"
        return original(root, info, name, *args, **kwargs)

    monkeypatch.setattr(volunteer_checks, "stage", stage)


@pytest.mark.parametrize("n", [0, 2])
def test_one_pass_report_matches_fixture(tmp_path, monkeypatch, n):
    archive(tmp_path, n, monkeypatch)
    games, offers = (read(tmp_path / name) for name in ("games.jsonl", "offers.jsonl"))
    for c in offers:
        c["actor_repeats"] = [dict(choice=c["choice"], visits=123) for _ in range(3)]
        for arm, p, q in (("two", 0.6, 0.4), ("one", 0.7, 0.3)):
            c[arm] = [
                dict(p=p, visits=200, menu={52: (0.0, q), 54: (1.0, p)})
                for _ in range(3)
            ]
    checks = scale_audit.audit(tmp_path)
    assert checks == dict(
        offers=n,
        menus=3 * n,
        actions=6 * n,
        changed_probabilities=6 * n,
        visits_per_scale=600 * n,
    )
    expected = tmp_path / "expected"
    expected.mkdir()
    stats = scale_report.summarize(games, offers)
    lines(expected / "offers.jsonl", offers)
    put(
        expected / "summary.json",
        dict(
            stats,
            checks=checks if n else None,
            probe=read(tmp_path / "probe.json")[0],
            reader="fixed",
        ),
    )
    lines(expected / "report.md", scale_report.table(stats))
    counts = Counter()

    def track(name, reader):
        def measured(*args):
            for row in reader(*args):
                counts[name] += 1
                yield row

        return measured

    for module in (scale_audit, volunteer_checks):
        for name in ("prices", "blocks"):
            monkeypatch.setattr(module, name, track(name, getattr(module, name)))
    monkeypatch.setattr(scale_report, "revision", lambda: "fixed")
    dest = tmp_path / "report"
    scale_report.report(tmp_path, dest)
    assert counts == Counter(prices=12 * n, blocks=6 * n)
    for p in expected.iterdir():
        assert (dest / p.name).read_bytes() == p.read_bytes()


def test_last_offer_ticket_corruption_prevents_report(tmp_path, monkeypatch):
    archive(tmp_path, 2, monkeypatch)
    folder = tmp_path / "prices-1-2"
    meter = folder / "prices"
    text = meter.read_text()
    meter.write_text(text[:-2] + "e\n")
    done = folder / "bank.done"
    metadata = read(done)[0]
    done.unlink()
    put(done, dict(metadata, prices=digest(meter)))
    dest = tmp_path / "report"
    for call in (
        lambda: scale_report.report(tmp_path, dest),
        lambda: scale_audit.audit(tmp_path),
    ):
        with pytest.raises(ValueError, match="Work or ticket"):
            call()
        assert not dest.exists()
