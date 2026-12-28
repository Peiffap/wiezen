"""Build a single Rust position test in a disposable, pinned source tree."""

import argparse
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from statistics import fmean

from rl.duel import interval
from rl.measurement import digest


def run(work, revision, name, test, instrument):
    archive = work / "source.tar"
    subprocess.run(
        ["git", "archive", revision, "rust", "rust-toolchain.toml", "-o", archive],
        check=True,
    )
    subprocess.run(["tar", "-xf", archive, "-C", work], check=True)
    src = work / "rust/src"
    folder = src / "table/positions"
    folder.mkdir()
    with folder.with_suffix(".rs").open("a") as out:
        out.write(f"\n#[cfg(test)]\npub(crate) mod {name};\n")
    with (src / "table/mod.rs").open("a") as out:
        out.write(f"\n#[cfg(test)]\npub(crate) use positions::{name};\n")
    source = folder / f"{name}.rs"
    source.write_bytes(Path(__file__).with_name(f"{name}_probe.rs").read_bytes())
    instrument(src)
    env = dict(
        os.environ, PYO3_PYTHON=sys.executable, CARGO_TARGET_DIR=str(work / "target")
    )
    if sys.platform == "linux":
        lib = sysconfig.get_config_var("LIBDIR")
        if lib:
            env["LD_LIBRARY_PATH"] = os.pathsep.join(
                filter(None, (lib, env.get("LD_LIBRARY_PATH")))
            )
    result = subprocess.run(
        [
            "cargo",
            "test",
            "--locked",
            "--lib",
            "--release",
            "--message-format=json-render-diagnostics",
            "--features",
            "rl",
            "-j1",
            f"table::positions::{name}::{test}",
            "--",
            "--exact",
            "--test-threads=1",
            "--nocapture",
        ],
        cwd=work / "rust",
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Rust probe failed\n{result.stdout[-800:]}")
    artifacts = (
        json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")
    )
    (binary,) = [r["executable"] for r in artifacts if r.get("executable")]
    print("Test executable", digest(binary))
    print(
        "Source",
        revision,
        "probe",
        digest(source),
        "search",
        digest(src / "search.rs"),
    )
    return result.stdout


def estimate(values):
    limits = interval(values, fmean)
    bounds = f"[{limits[0]:+.4f}, {limits[1]:+.4f}]" if limits else "unavailable"
    return f"{fmean(values):+.4f} {bounds}"


def collect(description, revision, name, test, instrument, parse, prefix):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--rows", type=Path, help="Write individual decisions to a new file"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        output = run(Path(tmp), revision, name, test, instrument)
    games = parse(output)
    if args.rows:
        with args.rows.open("x") as out:
            for line in output.splitlines():
                _, marker, row = line.rpartition(prefix + " ")
                if marker:
                    print(marker + row, file=out)
    return games
