"""One serial, independently pinned sampler stage. Use fresh output paths."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from experiments.quiet_pair import guarded
from experiments.sampling import audit, build
from experiments.sampling.audit import require
from rl.measurement import digest

BLOCKS = 8


def native(
    root, kind, side, folder, label, test, *, suite=None, views=None, expected=1
):
    cmd = ["nice", "-n", "15", root / kind / side / "probe", test, "--test-threads=1"]
    env = {
        k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ
    }
    env.update(RAYON_NUM_THREADS="1", RUST_TEST_THREADS="1", OMP_NUM_THREADS="1")
    if test.startswith("sampling::tests::"):
        cmd += ["--exact", "--show-output"]
    if suite or test.endswith("count_known_allocations"):
        cmd += ["--exact", "--ignored"]
    if suite:
        env.update(SAMPLER_OUTPUT=str(folder / label), SAMPLER_SUITE=suite)
    if views:
        env["SAMPLER_INPUT"] = str(views)
    log = folder / (label + ".log")
    with log.open("x") as stream:
        subprocess.run(
            cmd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True
        )
    text = log.read_text()
    require(
        f"test {test}" in text
        and " ... ok" in text
        and f"test result: ok. {expected} passed; 0 failed; 0 ignored;" in text,
        "Missing native check",
    )

    if test.endswith("constrained_sampling_streams") and side == "before":
        check = build.capture(
            "git", "show", build.PINS["outer"][1] + ":rust/src/sampling.rs"
        )
        golden = re.findall(
            "0x[0-9a-f]{24,32}", check.split("// Frozen on 73afc04")[1].split("];")[0]
        )[:12]
        require(
            len(golden) == 12 and re.findall("0x[0-9a-f]{24,32}", text) == golden,
            "Outer stream reference mismatch",
        )


def checks(root, kind, side, out, pair):
    tests = []
    if kind == "heap":
        tests = ["table::sampler_bench::heap::count_known_allocations"]
    if kind == "counted":
        tests = ["table::sampler_adapter::fixtures"]
        if pair == "outer":
            tests.extend(
                "sampling::tests::" + name
                for name in (
                    "constrained_sampling_streams",
                    "indexed_sampling_covers_each_exact_deal_once",
                    "stratification_keeps_rare_deals_at_their_exact_mass",
                )
            )
    for i, test in enumerate(tests):
        native(
            root,
            kind,
            side,
            out,
            f"{side}-check-{i}",
            test,
            expected=2 if pair != "private" and test.endswith("::fixtures") else 1,
        )


def output_hashes(folder):
    return {
        p.name: digest(p)
        for p in sorted(folder.iterdir())
        if p.is_file() and p.name not in ("seal.json", "index.html")
    }


def sealed(folder, pin):
    path = folder / "seal.json"
    require(digest(path) == pin, "Invalid stage pin")
    meta = json.loads(path.read_text())
    require(meta["hashes"] == output_hashes(folder), "Changed evidence")
    return meta


def reference(folder, pin, pair, suite, revision):
    meta = sealed(folder, pin)
    require(
        (meta["pair"], meta["stage"], meta["harness"]) == (pair, "counted", revision),
        "Expected counted run",
    )
    views, support = audit.panel(folder / "before.views", pair)
    require(meta["support"] == support, "Changed support")
    return views, audit.read(
        folder / ("before." + suite), views, pair, "counted", suite
    )


def trial(root, out, side, label, suite, views):
    native(
        root,
        "plain",
        side,
        out,
        label + "." + side,
        build.TEST,
        suite=suite,
        views=views,
    )


def collect_clock(out):
    job = json.loads((out / "job.json").read_text())
    root = Path(job["builds"])
    for label, order in orders(job["block"]):
        for side in order:
            trial(
                root,
                out,
                side,
                label,
                job["suite"],
                Path(job["counted"]) / "before.views",
            )


def orders(block):
    sides = build.SIDES if block % 2 == 0 else build.SIDES[::-1]
    return (("warmup", sides), ("first", sides), ("reverse", sides[::-1]))


def health():
    with urlopen("http://127.0.0.1:8504/_stcore/health", timeout=2) as response:
        require(response.read().strip() == b"ok", "Table unavailable")


def display(out, start, state):
    if state == "Running":
        health()
    completed = sum(
        1
        for p in out.glob("*.*")
        if p.suffix in (".before", ".after") and b"\nverified " in p.read_bytes()
    )
    tmp = out / "index.tmp"
    tmp.write_text(f"""<!doctype html><meta charset="utf-8"><title>Sampler comparison</title>
<meta http-equiv="refresh" content="5"><h1>{state}</h1>
<progress max="6" value="{completed}"></progress>
{completed} / 6 serial batches including warmups · {time.monotonic() - start:.0f} seconds
<p>Waiting for eight complete, guarded blocks and parity checks before reporting speed.</p>""")
    tmp.replace(out / "index.html")


def stage(a):
    out = a.out.resolve()
    root = a.root.resolve()
    revision = build.harness()
    kind = "counted" if a.stage in ("smoke", "controls") else a.stage
    require(not out.is_relative_to(Path.cwd()), "Save evidence outside Git")
    builds = build.verify(root, a.pair, kind, a.pins, revision)
    suites = ["micro"] if a.pair == "picker" else ["micro", "search"]
    meta = dict(
        harness=revision, pair=a.pair, stage=a.stage, pins=a.pins, builds=str(root)
    )
    if kind in ("heap", "plain"):
        require(a.counted is not None and a.seal, "Supply counted evidence")
        folder = a.counted.resolve()
        refs = {s: reference(folder, a.seal, a.pair, s, revision) for s in suites}
        meta.update(counted=str(folder), reference=a.seal)
    out.mkdir()
    if a.stage == "controls":
        for side in build.SIDES:
            checks(root, kind, side, out, a.pair)
    elif kind == "plain":
        require(
            a.suite in suites and a.block in range(BLOCKS),
            "Specify supported suite and block 0..7",
        )
        meta.update(suite=a.suite, block=a.block)
        (out / "job.json").write_text(json.dumps(meta))
        health()
        start = guarded(
            Path.cwd(),
            [
                sys.executable,
                "-B",
                "-m",
                "experiments.sampling.run",
                "_clock",
                str(out),
            ],
            out,
            lambda t, state: display(out, t, state),
        )
        views, ref = refs[a.suite]
        for label, _ in orders(a.block):
            rows = [
                audit.read(out / (label + "." + side), views, a.pair, kind, a.suite)
                for side in build.SIDES
            ]
            audit.compare(*rows, ref)
        display(out, start, "Block complete")
    else:
        for side in build.SIDES:
            checks(root, kind, side, out, a.pair)
            if kind == "counted":
                native(
                    root,
                    kind,
                    side,
                    out,
                    side + ".views",
                    build.TEST,
                    suite="smoke" if a.stage == "smoke" else "discover",
                )
        if kind == "counted":
            path = out / "before.views"
            require(
                path.read_bytes() == (out / "after.views").read_bytes(),
                "Discovery mismatch",
            )
            views, support = audit.panel(path, a.pair, a.stage == "smoke")
            meta["support"] = support
        else:
            path = folder / "before.views"
            views = refs["micro"][0]
        counters = {}
        for suite in suites:
            rows = []
            for side in build.SIDES:
                label = side + "." + suite
                native(
                    root, kind, side, out, label, build.TEST, suite=suite, views=path
                )
                rows.append(audit.read(out / label, views, a.pair, kind, suite))
                counters[side] = sorted(rows[-1][0]["data"])
            audit.compare(*rows, refs[suite][1] if kind == "heap" else None)
        meta["metrics"] = counters
    if kind in ("heap", "plain"):
        sealed(folder, a.seal)
    require(
        builds == build.verify(root, a.pair, kind, a.pins, build.harness()),
        "Changed executable",
    )
    seal = out / "seal.json"
    seal.write_text(
        json.dumps(dict(**meta, hashes=output_hashes(out)), indent=2, sort_keys=True)
        + "\n"
    )
    print(seal, digest(seal))


if __name__ == "__main__":
    if sys.argv[1:2] == ["_clock"]:
        collect_clock(Path(sys.argv[2]))
    else:
        p = argparse.ArgumentParser(description=__doc__)
        p.add_argument("root", type=Path)
        p.add_argument("pair", choices=build.PINS)
        p.add_argument("stage", choices=(*build.KINDS, "smoke", "controls"))
        p.add_argument("pins", nargs=2)
        p.add_argument("out", type=Path)
        p.add_argument("--counted", type=Path)
        p.add_argument("--seal")
        p.add_argument("--suite", choices=["micro", "search"])
        p.add_argument("--block", type=int)
        stage(p.parse_args())
