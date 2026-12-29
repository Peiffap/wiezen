"""Synthetic wire checks only. Native fixture tests use their historical archives."""

import copy
import json
from types import SimpleNamespace

import pytest

from experiments.sampling import audit, build, run
from rl.measurement import digest


def fixtures(tmp_path, pair):
    text = []
    fp = "0123456789abcdef"
    for i, group in enumerate(audit.GROUPS):
        skip = (
            group == "exchange"
            if pair != "picker"
            else group in ("opening", "alone", "ordinary_bid")
            or group.endswith(("_holder", "_other"))
        )
        # One explicit zero-support group after full discovery.
        missing = group == "open"
        if not (skip or missing):
            for part in range(
                2 if group in ("new_void", "troel_lead", "troela_lead") else 1
            ):
                prefix = "52" if part else "-"
                seed = 0xDC40800000000000 + (i << 16)
                text.append(
                    f"view {32 * i + part} {group} {seed} {prefix} 1 Play {fp} 0 2 3,7 0,0,0,0 0,1,0,0 - 4 4 Auction 0 0 {fp}"
                )
        text.append(
            f"support {group} " + ("0 0" if skip else "0 16384" if missing else "1 1")
        )
    p = tmp_path / "views"
    p.write_text("\n".join([*text, "verified discovery", ""]))
    return p


@pytest.mark.parametrize("pair", build.PINS)
def test_support(tmp_path, pair):
    p = fixtures(tmp_path, pair)
    views, support = audit.panel(p, pair, True)
    assert support["open"] == {"deals": 0, "tried": 16384}
    assert [v["part"] for v in views if v["group"] == "new_void"] == [0, 1]
    with pytest.raises(ValueError):
        audit.panel(p, pair)
    p.write_text(p.read_text().replace("support open 0 16384", "support open 0 1"))
    with pytest.raises(ValueError):
        audit.panel(p, pair, True)


def sample(tmp_path, pair, kind, suite):
    v = audit.panel(fixtures(tmp_path, pair), pair, True)[0][:1]
    path = tmp_path / "out"
    keys = ["plans", "splits", "capacity"] if pair == "picker" else audit.COUNT
    text = ["counters " + ",".join(keys)] if kind == "counted" else []
    for i, (view, mode, draws, n, seed) in enumerate(
        audit.requests(v, pair, kind, suite), 1
    ):
        m = {
            "counted": f"count 1 {draws * n} 0 1 0 0 {draws * n} 0 0 0 0",
            "heap": "heap 12 0 12 1 0 4 1",
            "plain": "clock 42",
        }[kind]
        if mode == "search":
            body = "3 0 0 48 48 192 0 0 42"
            if kind == "counted":
                body += " 4607182418800017408 3:0:96:0:None:None:96:play:true 7:0:96:0:None:None:96:play:true"
        else:
            body = f"{n if pair == 'picker' else n * draws} 12 9 0 " + (
                "1,2,0,0" if pair == "picker" else "-"
            )
        text.append(f"row {view['id']} {mode} {draws} {n} {seed} {m} {body}")
    path.write_text("\n".join([*text, f"verified {i}", ""]))
    return audit.read(path, v, pair, kind, suite)


@pytest.mark.parametrize(
    "pair,suite",
    [
        ("outer", "micro"),
        ("private", "micro"),
        ("picker", "micro"),
        ("private", "search"),
        ("outer", "search"),
    ],
)
def test_three_kinds(tmp_path, pair, suite):
    before = sample(tmp_path, pair, "counted", suite)
    after = copy.deepcopy(before)
    after[0]["data"]["plans"] += 2
    audit.compare(before, after)
    for kind in ("heap", "plain"):
        rows = sample(tmp_path, pair, kind, suite)
        audit.compare(rows, rows, before)
    after[0]["result"][-1] = "1,3,0,0" if pair == "picker" else "changed"
    with pytest.raises(ValueError):
        audit.compare(before, after)


@pytest.mark.parametrize(
    "field", ["draws", "ticket_hash", "attempts", "path_hash", "deal_hash"]
)
def test_stream_rejection(tmp_path, field):
    before = sample(tmp_path, "private", "counted", "micro")
    after = copy.deepcopy(before)
    after[0]["data"][field] += 1
    with pytest.raises(ValueError):
        audit.compare(before, after)


def test_seal_rejects_modified_file(tmp_path):
    p = fixtures(tmp_path, "outer")
    seal = tmp_path / "seal.json"
    seal.write_text(json.dumps({"hashes": run.output_hashes(tmp_path)}))
    pin = digest(seal)
    run.sealed(tmp_path, pin)
    p.write_text("changed")
    with pytest.raises(ValueError):
        run.sealed(tmp_path, pin)


def test_verify_rejects_swap(tmp_path):
    pins = []
    for side, source in zip(build.SIDES, build.PINS["outer"], strict=True):
        folder = tmp_path / "counted" / side
        folder.mkdir(parents=True)
        probe = folder / "probe"
        probe.write_text(side)
        m = folder / "manifest.json"
        m.write_text(
            json.dumps(
                dict(
                    source=source,
                    harness="rev",
                    pair="outer",
                    kind="counted",
                    side=side,
                    settings={},
                    sha=digest(probe),
                    flags=build.flags(side, "counted", "outer"),
                )
            )
        )
        pins.append(digest(m))
    build.verify(tmp_path, "outer", "counted", pins, "rev")
    with pytest.raises(ValueError):
        build.verify(tmp_path, "outer", "counted", pins[::-1], "rev")
    probe.write_text("changed")
    with pytest.raises(ValueError):
        build.verify(tmp_path, "outer", "counted", pins, "rev")


@pytest.mark.parametrize("pair,expected", [("outer", 4), ("private", 1), ("picker", 1)])
def test_controls_only(tmp_path, pair, expected, monkeypatch):
    calls = []
    monkeypatch.setattr(run, "native", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(build, "verify", lambda *a: [])
    monkeypatch.setattr(build, "harness", lambda: "abc")
    run.stage(
        SimpleNamespace(
            root=tmp_path,
            out=tmp_path / "out",
            stage="controls",
            pair=pair,
            pins=["a", "b"],
        )
    )
    assert len(calls) == 2 * expected
    assert all(a[-1] != build.TEST for a, _ in calls)
    assert all(
        kw["expected"] == (2 if pair != "private" else 1)
        for a, kw in calls
        if a[-1].endswith("fixtures")
    )
    assert [run.orders(i)[1][1] for i in range(2)] == [build.SIDES, build.SIDES[::-1]]


def test_timing_intervals_use_pairs_and_both_orders():
    import numpy as np

    from experiments.sampling.report import summary

    ns = np.ones((8, 2, 2, 4)) * 100
    ns[:, :, 0, :] = 200
    s = summary(ns, [1, 1, 2, 2])
    assert s["deals"] == 2
    assert s["throughput_pct"] == 100
    assert s["block_ci_pct"] == s["deal_ci_pct"] == [100, 100]
    assert not s["unresolved"]
    ns[:, 1, 0, :] = 50
    mixed = summary(ns, [1, 1, 2, 2])
    assert mixed["order_ab_ba_pct"] == [100, -50] and mixed["unresolved"]
    with pytest.raises(ValueError):
        summary(ns[:-1], [1, 1, 2, 2])
    assert summary(ns, [1] * 4)["deal_ci_pct"] is None


def test_private_hash_and_plan_count_are_independent(tmp_path):
    from experiments.sampling.report import parity

    a = sample(tmp_path, "private", "counted", "micro")
    b = copy.deepcopy(a)
    for left, right in zip(a, b, strict=True):
        left["data"].pop("capacity")
        left["data"]["plans"] = left["n"] * left["draws"]
        right["data"]["plans"] = right["n"]
    parity("private", "counted", a, b)
    a[1]["result"][3] = "123"
    with pytest.raises(ValueError, match="emitted"):
        parity("private", "counted", a, b)
    a[1]["result"][3] = "0"
    b[1]["data"]["plans"] = a[1]["data"]["plans"]
    with pytest.raises(ValueError, match="plan counts"):
        parity("private", "counted", a, b)


def test_heap_marks_only_on_reusable_private_plan(tmp_path):
    from experiments.sampling.report import parity

    a = sample(tmp_path, "private", "heap", "micro")
    b = copy.deepcopy(a)
    for row in a:
        row["data"]["marks"] = 0
    parity("private", "heap", a, b)
    b[0]["data"]["marks"] = 0
    with pytest.raises(ValueError):
        parity("private", "heap", a, b)


def test_buffer_uses_same_adapter_on_both_sources():
    for kind in ("counted", "heap"):
        assert build.files("buffer", "before", kind) == build.files(
            "buffer", "after", kind
        )
        _, patches = build.files("buffer", "before", kind)
        assert ("search.patch" in [p.name for p in patches]) == (kind == "heap")
        assert build.flags("before", kind, "buffer") == build.flags(
            "after", kind, "buffer"
        )
        assert "sampler_candidate" in build.flags("before", kind, "buffer")
    with pytest.raises(ValueError, match="only"):
        build.files("buffer", "before", "plain")


def test_buffer_rejects_work_changes_but_allows_reused_space(tmp_path):
    a = sample(tmp_path, "buffer", "counted", "search")
    b = copy.deepcopy(a)
    b[0]["data"]["capacity"] += 64
    audit.buffer_parity("counted", a, b)
    for k in set(audit.COUNT) - {"capacity"}:
        bad = copy.deepcopy(b)
        bad[0]["data"][k] += 1
        with pytest.raises(ValueError, match="buffer work"):
            audit.buffer_parity("counted", a, bad)
    del b[0]["data"]["capacity"]
    with pytest.raises(ValueError, match="Missing storage"):
        audit.buffer_parity("counted", a, b)


def test_buffer_heap_changes_and_residuals(tmp_path):
    from experiments.sampling.report import allocation_effects

    a = sample(tmp_path, "buffer", "heap", "search")
    b = copy.deepcopy(a)
    x = sample(tmp_path, "buffer", "counted", "search")
    y = copy.deepcopy(x)
    for row in (a, b, x, y):
        row[0]["view"].update(id=128, phase="Play")
    for row in (a, b):
        row[0]["data"].update(held=0, marks=0)
    a[0]["data"].update(requested=800, allocations=12)
    b[0]["data"].update(requested=700, allocations=9, peak=32)
    y[0]["data"]["capacity"] = 1600
    audit.buffer_parity("heap", a, b)
    effects = allocation_effects([x, y], [a, b])
    assert effects["per_view"][0]["id"] == 128
    assert effects["per_view"][0]["capacity"] == [0, 1600]
    assert effects["phases"]["Play"]["peak"]["higher"] == 1
    assert effects["overall"]["requested"]["total"] == [800, 700]
    b[0]["data"]["net"] = 1
    with pytest.raises(ValueError, match="Residual"):
        audit.buffer_parity("heap", a, b)


def test_buffer_fixture_seals(tmp_path, monkeypatch):
    x = fixtures(tmp_path, "buffer")
    for side in build.SIDES:
        (tmp_path / (side + ".views")).write_bytes(x.read_bytes())
    monkeypatch.setitem(run.REPLAY_VIEWS, "smoke", digest(x))
    run.check_views(tmp_path, "smoke")
    (tmp_path / "after.views").write_bytes(b"")
    with pytest.raises(ValueError, match="Changed replay fixtures"):
        run.check_views(tmp_path, "smoke")


def test_private_profile_checks_each_stream():
    rows = []
    for s in (
        "opening",
        "declaration",
        "troel",
        "troela",
        "alone",
        "swapped",
        "refused",
        "open",
        "void",
        "ordinary_play",
    ):
        for arm in "AB":
            tag = f"{s}_{arm}"
            rows.append(f"case {tag} 1 [] abc")
            rows.append(f"capacity {tag} 0 0 0 0")
            rows += [
                f"digest {tag} {k} 5 0000000000000001"
                for k in ("tickets", "deals", "path")
            ]
            rows.extend(
                [
                    f"decision {arm}",
                    "work 1",
                    "paired 52 screen 4 0 0 1",
                    "action 52 52 0 4 4 4 4 4 4 2 0 2 0 4",
                ]
            )
    log = "\n".join(rows)
    assert audit.profile(log) == audit.profile(log.replace("0 0 0 0", "0 1 4 4"))
    assert audit.profile(log) != audit.profile(
        log.replace("0000000000000001", "0000000000000002", 1)
    )
    assert audit.profile(log) != audit.profile(
        log.replace("4 4 4 2 0 2", "4 4 4 2 0 3", 1)
    )
    with pytest.raises(ValueError, match="actions"):
        audit.profile(log.replace("action 52", "lost 52", 1))
    with pytest.raises(ValueError, match="digests"):
        audit.profile(log.replace("digest opening_A path", "digest opening_A tickets"))


def test_buffer_isolated_heap_rejects_growth(tmp_path):
    a = sample(tmp_path, "buffer", "heap", "micro")
    b = copy.deepcopy(a)
    audit.buffer_parity("heap", a, b)
    b[0]["data"]["requested"] += 1
    with pytest.raises(ValueError, match="standalone heap"):
        audit.buffer_parity("heap", a, b)


def test_buffer_first_tree_spare_only(tmp_path):
    a = sample(tmp_path, "buffer", "heap", "search")
    a[0]["data"].update(held=0, marks=0, net=19456, peak=19456, requested=20000)
    audit.buffer_parity("heap", a, a)
    a[0]["view"]["id"] = 2
    with pytest.raises(ValueError, match="Residual"):
        audit.buffer_parity("heap", a, a)


@pytest.mark.parametrize(
    "file", ["auction.rs", "decision.rs", "table/ordered_probe.rs"]
)
def test_buffer_staged_trace_guard(tmp_path, file):
    (tmp_path / "table").mkdir()
    for path in ("auction.rs", "decision.rs", "table/ordered_probe.rs"):
        (tmp_path / path).write_bytes(
            (build.HERE.parents[1] / "rust/src" / path).read_bytes()
        )
    build.check_profile_trace(tmp_path)
    (tmp_path / file).write_text("")
    with pytest.raises(ValueError, match="Missing"):
        build.check_profile_trace(tmp_path)


def test_sampler_progress_needs_a_complete_final_marker(tmp_path):
    path = tmp_path / "warmup.before"
    for tail, expected in [
        (b"", False),
        (b"verified ", False),
        (b"verified 7", False),
        (b"verified 42\n", True),
        (b"verified 18446744073709551615\n", True),
        (b"verified 1\nextra\n", False),
        (b"not verified 1\n", False),
    ]:
        path.write_bytes(b"row " + b"x" * 10000 + b"\n" + tail)
        assert run.verified_tail(path) is expected


def test_compact_isolated_overlays():
    for kind in ("counted", "heap"):
        args = [build.files("compact", side, kind) for side in build.SIDES]
        assert args[0] == args[1]
        modules, patches = args[0]
        assert modules["sampler_adapter.rs"].name == "outer.rs"
        assert ("counted.rs" in modules) == (kind == "counted")
        assert [p.name for p in patches] == [
            "search.patch",
            *(
                ["compact-counted.patch"]
                if kind == "counted"
                else ["private.patch", "private-after.patch"]
            ),
        ]
        assert build.flags("before", kind, "compact") == build.flags(
            "after", kind, "compact"
        )
    with pytest.raises(ValueError, match="heap only"):
        build.files("compact", "before", "plain")


def compact_sample(tmp_path, suite):
    rows = sample(tmp_path, "compact", "counted", suite)
    for row in rows:
        n = row["n"]
        data = row["data"]
        data.update(plans=n, splits=7 * n)
        if suite == "search":
            data.update(plans=3, draws=98, deals=98, splits=18)
        data["capacity"] = 32 * data["splits"]
    after = copy.deepcopy(rows)
    for row in after:
        row["data"]["capacity"] = 24 * row["data"]["splits"]
    audit.compare(rows, after)
    audit.compact_parity("counted", rows, after)
    return rows, after


def test_compact_plan_decomposition(tmp_path):
    micro, _ = compact_sample(tmp_path, "micro")
    search, _ = compact_sample(tmp_path, "search")
    roots = audit.root_splits(micro)
    assert roots == {0: 7}
    assert audit.split_work(roots, search) == [
        dict(
            id=0,
            root_splits=7,
            fallback_plans=2,
            fallback_splits=11,
            root_bytes=[224, 168],
            fallback_bytes=[352, 264],
        )
    ]
    micro[-1]["data"]["splits"] += micro[-1]["n"]
    with pytest.raises(ValueError, match="per-plan"):
        audit.root_splits(micro)
    with pytest.raises(ValueError, match="Unexplained"):
        audit.split_work({0: 19}, search)
    search[0]["data"]["plans"] = 1
    with pytest.raises(ValueError, match="Unexplained"):
        audit.split_work(roots, search)


@pytest.mark.parametrize("key", audit.COUNT)
def test_compact_rejects_counter_drift(tmp_path, key):
    a, b = compact_sample(tmp_path, "search")
    b[0]["data"][key] += 1
    with pytest.raises(ValueError):
        audit.compact_parity("counted", a, b)


def test_compact_rejects_shared_errors(tmp_path):
    a, b = compact_sample(tmp_path, "search")
    for rows in (a, b):
        rows[0]["data"].update(draws=97, deals=97)
    with pytest.raises(ValueError, match="fallback"):
        audit.compact_parity("counted", a, b)
    a, b = compact_sample(tmp_path, "micro")
    for rows in (a, b):
        rows[0]["data"]["plans"] -= 1
    with pytest.raises(ValueError, match="component"):
        audit.compact_parity("counted", a, b)


def test_compact_measured_rows_and_residuals(tmp_path):
    from experiments.sampling.report import allocation_effects

    counts = compact_sample(tmp_path, "micro")
    a = sample(tmp_path, "compact", "heap", "micro")
    b = copy.deepcopy(a)
    b[0]["data"].update(peak=9, requested=10)
    audit.compact_parity("heap", a, b)
    effects = allocation_effects(counts, [a, b], compact=True)
    assert effects["overall"]["peak"]["lower"] == 1
    assert {(r["mode"], r["draws"]) for r in effects["per_view"]} == {
        (mode, n) for mode in ("regular", "stratified") for n in (0, 1, 32)
    }
    b[0]["data"]["marks"] = 0
    with pytest.raises(ValueError, match="marks"):
        audit.compact_parity("heap", a, b)
    a[0]["data"]["net"] = 1
    with pytest.raises(ValueError, match="Residual"):
        audit.compact_parity("heap", a, a)


def test_compact_staged_hooks(tmp_path):
    (tmp_path / "table").mkdir()
    driver = tmp_path / "table/sampler_bench.rs"
    driver.write_text(
        "assert_eq!(c.plans, 1 + c.fallbacks);\nassert_eq!(c.draws, 96 + c.fallbacks);"
    )
    (tmp_path / "sampling.rs").write_text("sampler.record_plan(true);")
    build.check_compact(tmp_path, "counted")
    driver.write_text("")
    with pytest.raises(ValueError, match="instrumentation"):
        build.check_compact(tmp_path, "counted")
    hook = (
        '#[cfg(all(test, feature = "rl", sampler_counted))]\nprivate_audit::note();\n'
    )
    for file, n in (("seeded.rs", 1), ("tree.rs", 1), ("sampling.rs", 6)):
        (tmp_path / file).write_text(hook * n)
    build.check_compact(tmp_path, "heap")
    (tmp_path / "seeded.rs").write_text(hook.replace(", sampler_counted", ""))
    with pytest.raises(ValueError, match="seeded.rs"):
        build.check_compact(tmp_path, "heap")


def test_compact_controls(monkeypatch, tmp_path):
    checks = []

    def record(*args, expected, source):
        assert source == build.PINS["compact"][build.SIDES.index(args[2])]
        checks.append((args[-1], expected))

    monkeypatch.setattr(run, "native", record)
    run.checks(None, "counted", "before", tmp_path, "compact")
    before = checks.copy()
    checks.clear()
    run.checks(None, "counted", "after", tmp_path, "compact")
    assert checks[: len(before)] == before
    assert sum(n for _, n in before) == 5
    assert sum(n for _, n in checks) == 7
    assert [name for name, _ in checks[-2:]] == [
        "sampling::tests::suit_split_preserves_endpoints_and_all_suit_counts",
        "sampling::tests::private_ace_fallback_keeps_the_exact_deal_and_rng_position",
    ]


def test_only_historical_control_prints_fingerprints(tmp_path, monkeypatch):
    fingerprints = [f"0x{i:032x}" for i in range(12)]
    monkeypatch.setattr(
        build, "capture", lambda *_: "// Frozen on 73afc04\n" + ", ".join(fingerprints)
    )
    output = "declaration=None rows=220 splits=1143 split_bytes=36576 draws=32"

    def success(cmd, *, stdout, **kwargs):
        n = 2 if cmd[4].endswith("::fixtures") else 1
        print(f"test {cmd[4]} ... ok", file=stdout)
        if cmd[4].endswith("constrained_sampling_streams"):
            assert "--exact" in cmd and "--show-output" in cmd
            print(output, file=stdout)
        print(f"test result: ok. {n} passed; 0 failed; 0 ignored;", file=stdout)

    monkeypatch.setattr(run.subprocess, "run", success)

    def check(pair, side, label):
        out = tmp_path / label
        out.mkdir()
        run.checks(tmp_path, "counted", side, out, pair)

    check("compact", "before", "left")
    check("compact", "after", "right")
    check("outer", "after", "modern")
    with pytest.raises(ValueError, match="reference mismatch"):
        check("outer", "before", "missing")
    output = ", ".join(fingerprints[:-1])
    with pytest.raises(ValueError, match="reference mismatch"):
        check("outer", "before", "short")
    output = ", ".join(fingerprints)
    check("outer", "before", "complete")
