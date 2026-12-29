import json

import pytest

from experiments import reply_memory as memory
from experiments import reply_panel as panel
from rl.measurement import digest


def fixtures():
    return [
        dict(
            id=i,
            seed=1000 + i,
            phase="bid" if i < 40 else "alone",
            split="dev",
            prefix=[] if i == 0 else [53, 52],
            legal=[54, 52],
            actor=i % 4,
            observation=f"obs{i}",
        )
        for i in range(56)
    ]


def write_log(path, name, body=""):
    path.write_text(
        f"test table::private_heap::{name} ... ok\n{body}\ntest result: ok. 1 passed; 0 failed;\n"
    )


def fake_logs(path):
    (path / "heap-test").write_bytes(b"fixture")
    write_log(path / "known.log", "count_known_allocations")
    for arm in memory.ARMS:
        data = []
        for i in range(56):
            spare = 16 if i else 0
            bounded = arm == "bounded_replies"
            data.append(
                f"memory {i} {'bid' if i < 40 else 'alone'} {arm} obs{i} 52 0 0 48 48 192 0 {90 if bounded else 100} {spare} 32 {32 + spare} 70 3 1 {16 - spare} 16 0 {20 if bounded else 0} 0 0 0 0"
            )
        write_log(
            path / f"{arm}.log",
            "measure_private_heap",
            "\n".join([*data, "verified 56"]),
        )


def test_memory_panel_and_audit(tmp_path, monkeypatch):
    cases = fixtures()
    monkeypatch.setattr(panel, "panel", lambda _: range(56))
    monkeypatch.setattr(panel, "read", lambda _: cases)
    root = tmp_path / "panel"
    with pytest.raises(ValueError, match="Changed frozen"):
        panel.export(tmp_path, root)
    assert not root.exists()
    cases[0]["split"] = "holdout"
    with pytest.raises(ValueError, match="development panel"):
        panel.export(tmp_path, root)
    cases[0]["split"] = "dev"
    rows = [dict(c, stream=(50 << 56) + c["id"], fixed=96) for c in cases]
    for name, payload in (
        ("NATIVE", map(panel.native_line, rows)),
        ("CASES", map(json.dumps, rows)),
    ):
        sample = tmp_path / name
        sample.write_text("\n".join(payload) + "\n")
        for module in (panel, memory):
            monkeypatch.setattr(module, name, digest(sample))
    panel.export(tmp_path, root)
    assert (root / "cases").read_text().splitlines()[
        0
    ] == "0 bid 1000 - obs0 3602879701896396800 0 54,52"
    with pytest.raises(FileExistsError):
        panel.export(tmp_path, root)
    fake_logs(tmp_path)
    out = tmp_path / "checked"
    memory.audit(root, tmp_path, out)
    summary = json.loads((out / "summary.json").read_text())
    assert summary["cold"]["A"]["peak_with_spare"] == 32
    assert summary["groups"]["steady_bid"]["n"] == 39
    assert summary["groups"]["alone"]["metrics"]["visits"]["totals"] == [1600, 1440]
    assert summary["groups"]["all"]["metrics"]["paused"]["change"]["p95"] == 20
    (root / "cases").write_text("different")
    with pytest.raises(ValueError, match="Wrong reply panel"):
        memory.audit(root, tmp_path, tmp_path / "bad")


@pytest.mark.parametrize(
    "old,new",
    [
        ("verified 56", "verified 55"),
        ("1 passed;", "0 passed;"),
        (" 90 0 32 32", " 90 0 32 31"),
        (" 16 0 20", " 16 1 20"),
        (" 90 16 32", " 90 15 32"),
        (" 90 0 32", " 101 0 32"),
        ("obs0 52 0 0", "obs0 52 1 0"),
    ],
)
def test_rejects_bad_work_or_meter(tmp_path, old, new):
    fake_logs(tmp_path)
    path = tmp_path / "bounded_replies.log"
    raw = path.read_text()
    assert old in raw
    path.write_text(raw.replace(old, new, 1))
    with pytest.raises(ValueError):
        memory.pair(
            [dict(c, stream=0) for c in fixtures()],
            *(memory.parse(tmp_path / f"{a}.log", a) for a in memory.ARMS),
        )
