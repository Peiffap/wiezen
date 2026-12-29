"""Synthetic owner distributions only, independent of archived study files."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from experiments import bid_price_noise as noise


def fixture():
    c = dict(
        id="view",
        observation="abc",
        cluster=0,
        world=0,
        generator="strong",
        actor=3,
        prefix=[52],
        events=[(0, 52)],
    )
    # Card 9 is public to the extent that only seat 2 can hold it.
    label = dict(feasible={8: 3, 9: 4}, truth={8: 0, 9: 2}, primary="1", partner="-")
    streams = {}
    for i, r in enumerate(noise.REPS):
        masses = {"A": int(i < 2), "B": 1, "U": 0.5}
        vectors = {a: {8: [p, 1 - p, 0, 0], 9: [0, 0, 1, 0]} for a, p in masses.items()}
        saved = {
            "A": {"brier": float(2 * (i >= 2))},
            "v2": {"brier": 0.0},
            "U": {"brier": 0.5},
        }
        streams[r] = (400 + r, vectors, saved)
    return c, label, streams


def test_six_dependent_pairs_and_offsets():
    row = noise.view_values(*fixture())
    assert row["card_ids"] == [8]
    assert row["full"] == pytest.approx(
        [0.5, 0.5, 2 / 3, -1 / 6, -0.5, 0, -0.5, 1, 2 / 3, 1 / 3]
    )
    assert row["offsets"]["3"] == [0] * 10
    assert row["roles"] == {"primary": dict(n=1, values=row["offsets"]["2"])}
    assert row["prices"] == [400, 402, 403, 404]
    assert [p["repeats"] for p in row["pairs"]] == [
        [0, 2],
        [0, 3],
        [0, 4],
        [2, 3],
        [2, 4],
        [3, 4],
    ]
    assert [p["V"][0][0] for p in row["pairs"]] == [0, 1, 1, 1, 1, 0]
    assert np.mean([p["cross"][0][0] for p in row["pairs"]]) == pytest.approx(-1 / 6)


@pytest.mark.parametrize(
    "bad", ["missing", "swapped", "duplicate", "scalar", "unit", "nan", "neutral"]
)
def test_corruptions(bad):
    c, label, x = fixture()
    if bad == "missing":
        del x[2]
    elif bad == "swapped":
        x[1] = x.pop(2)
    elif bad == "duplicate":
        x[2] = x[0]
    elif bad == "scalar":
        x[3][2]["v2"]["brier"] += 1e-5
    elif bad == "unit":
        x[4][1]["U"][8] = [1, 0, 0, 0]
        x[4][2]["U"]["brier"] = 0.0
    elif bad == "nan":
        x[4][1]["A"][8][0] = np.nan
    else:
        c["events"] = []
    with pytest.raises(ValueError):
        noise.view_values(c, label, x)


def test_empty_and_neutral():
    c, label, x = fixture()
    c["events"] = []
    for _, vectors, saved in x.values():
        vectors["A"] = vectors["B"] = vectors["U"]
        saved["A"] = saved["v2"] = saved["U"]
    assert noise.view_values(c, label, x)["full"] == [0.5] + [0] * 9
    label["feasible"] = {9: 4}
    empty = noise.view_values(c, label, x)
    assert empty["cards"] == 0 and "full" not in empty


def test_redraw_weights_common_coverage_and_empty_cells():
    a = noise.view_values(*fixture())
    c, label, x = fixture()
    for _, vectors, saved in x.values():
        vectors["A"] = vectors["B"]
        saved["A"] = saved["v2"]
    b = noise.view_values(c, label, x)
    rows = [a, dict(a, world=1), dict(b, cluster=16), dict(b, cluster=2, cards=0)]
    rows.extend(dict(a, generator=g, prefix=[53]) for g in ("public", "shallow"))

    def balanced(ids):
        return np.ones((5, len(ids)))

    data = list(noise.groups(rows, ("strong", "shallow", "public"), balanced))
    cells = {(g["generator"], g["scope"], g["position"]): g for g in data}
    assert len(cells) == 75
    s = cells["strong", "all", None]
    assert s["eligible"] == [21, 2, 1] and s["scored"] == [22, 1, 1]
    assert s["full"]["hands"] == 2 and s["full"]["views"] == 3
    assert s["full"]["mean"][1] == 0 and s["full"]["even"] is None
    assert [v[1] for v in s["full"]["loo"]] == [-0.5, 0.5]
    assert s["full"]["negative"][1] == s["full"]["positive"][1] == 1
    assert s["partner"] is None and s["role_seats"]["primary"] == 3
    assert cells["strong", "common", 1]["full"]["views"] == 1
    assert cells["strong", "1", 3]["empty"] == 1
    assert cells["strong", "0", None]["full"] is None
    assert cells["public", "2+", 4]["eligible"] == [6, 0, 0]
    assert "strong | 2 | 3" in "\n".join(noise.markdown(data, rows))
    json.dumps(data, allow_nan=False)
    with pytest.raises(ValueError, match="Duplicate"):
        list(noise.groups(rows + [a], ("strong", "shallow", "public"), balanced))


def test_archive_import_requires_explicit_pin(tmp_path):
    out = tmp_path / "report"
    run = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "experiments.bid_price_noise",
            ".",
            str(tmp_path / "absent"),
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert run.returncode and not out.exists()
    assert (
        "Expected isolated archived reader" in run.stderr
        or "Expected a clean checkout" in run.stderr
    )


def archived_wire(archive, tmp):
    """Run only in an isolated child. Reuse the two-world synthetic #199 wire."""
    import runpy
    from types import SimpleNamespace

    sys.path.insert(0, str(archive))
    fixture = runpy.run_path(str(archive / "tests/test_auction_length.py"))
    from experiments import ordered_measure
    from experiments.mechanism import length_checks, length_panel, length_summary

    c = dict(fixture["fixture"](1), id="view", turn=2, contract="-")
    truth = {
        "view": (
            dict(
                feasible={0: 6},
                truth={0: 1},
                events=c["events"],
                primary="-",
                partner="-",
            ),
            {},
        )
    }
    source = length_panel.seeds(0, 0)[1]
    reference = dict(
        c,
        position=1,
        fingerprint="a",
        m=1,
        cards=1,
        values={"A": {"brier": 0.5}, "v2": {"brier": 2 / 9}, "U": {"brier": 0.5}},
    )
    saved = {}
    for rep in noise.REPS:
        folder = tmp / f"banks-{rep}"
        folder.mkdir()
        target = length_panel.seeds(0, rep)[1]
        rows = [
            r.replace(
                str(length_panel.event_key(source, 1)),
                str(length_panel.event_key(target, 1)),
            )
            for power in (0.5, 1)
            for r in fixture["rows"](1, power)
        ]
        (folder / "bank.out").write_text("\n".join(rows) + "\n")
        saved["view", rep] = reference
    panel = SimpleNamespace(
        N=2,
        slot=length_panel.slot,
        seeds=length_panel.seeds,
        repetitions=length_panel.repetitions,
    )

    def read():
        return list(
            noise.selected(
                tmp, [c], truth, saved, length_checks, panel, ordered_measure
            )
        )

    result = read()
    assert result[0]["full"][4:7] == pytest.approx([-5 / 18, 0, -5 / 18])
    groups = noise.groups(result, length_summary.GENERATORS, length_summary.bootstrap)
    assert len(list(groups)) == 75
    p = tmp / "banks-4/bank.out"
    text = p.read_text()
    with pytest.raises(ValueError, match="paired controls"):
        p.write_text(text.replace("owner A 0 0", "owner A 0 1", 1))
        read()
    with pytest.raises(ValueError, match="first-bank"):
        p.write_text(
            text.replace("world 0 0000000000000000", "world 0 000000000000000a")
        )
        read()
    with pytest.raises(ValueError, match="Changed event view"):
        p.write_text(
            text.replace("include 0000000000000001", "include 0000000000000002")
        )
        read()
    with pytest.raises(ValueError, match="Missing sibling"):
        p.write_text(text.split("case 1")[0])
        read()


@pytest.mark.skipif(
    "WIEZEN_NOISE_ARCHIVE" not in os.environ,
    reason="Optional pinned synthetic archive bridge",
)
def test_archive_bridge(tmp_path):
    archive = Path(os.environ["WIEZEN_NOISE_ARCHIVE"]).resolve()
    assert noise.clean(archive) == noise.READER
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import runpy,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
            "t=runpy.run_path(sys.argv[2]); del sys.modules['experiments']; "
            "t['archived_wire'](Path(sys.argv[3]),Path(sys.argv[4]))",
            str(Path.cwd()),
            __file__,
            str(archive),
            str(tmp_path),
        ],
        check=True,
    )
