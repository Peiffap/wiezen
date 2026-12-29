"""Stage the same test driver on a pair of disposable historical Rust archives."""

import argparse
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from experiments.fixed_build import capture
from rl.measurement import digest

HERE = Path(__file__).resolve().parent
PINS = {
    "outer": (
        "73afc0435379dc543d2225ee67cc0339a3d9d724bfdf8ffce91b6cda917fd5ab",
        "d1ddc8629d32a5e4525f2cb49d683b01147af9c2bd07413337baae2de58986b7",
    ),
    "private": (
        "c279af17df5b176dc5fc116325d135d6566e5e291ab045261e8a8bbeb61ba4f6",
        "01119aa056559d6340fffa2556a35a096363f3113a2bd6325550b5e6fe1cefdc",
    ),
    "buffer": (
        "dec28cdf7830dda61171783ec059dbd0277937214de0c0541d9bcf5ada37cce1",
        "336764d1f54b3936b7dab89765bd74bfa33cf242ca41ea0b03ce83a20dafa0f2",
    ),
    "picker": (
        "2b6cd0ae5558aef1384b45eb5591b6072c6e19afca13ec344cb70bd0bb77759a",
        "8cb2302036e3685323ef28b4b93d127d96bc75c61cbcb8e779f876dffb30e14c",
    ),
}
SIDES = ("before", "after")
KINDS = ("counted", "heap", "plain")
TEST = "table::sampler_bench::panel"


def harness():
    if capture("git", "status", "--porcelain"):
        raise ValueError("Dirty harness")
    return capture("git", "rev-parse", "HEAD")


def flags(side, kind, pair):
    result = [
        "--check-cfg=cfg(sampler_counted,sampler_heap,sampler_candidate,sampler_picker)"
    ]
    if pair == "picker":
        result.extend(("--cfg", "sampler_picker"))
    if kind != "plain":
        result.extend(("--cfg", "sampler_" + kind))
    if side == "after" or pair == "buffer":
        result.extend(("--cfg", "sampler_candidate"))
    return result


def files(pair, side, kind):
    # Sweep::run checks every auction and play sample in the dc30 controls.
    trace = pair == "buffer" and kind == "counted"
    if pair == "buffer":
        if kind == "plain":
            raise ValueError("Buffer comparison is counted and heap only")
        # Both endpoints already have PrivateDraws. Use identical adapters.
        pair, side = "private", "after"
    modules = {
        "sampler_adapter.rs": HERE / f"{pair}.rs",
        "sampler_bench.rs": HERE / "driver.rs",
        "sampler_fixtures.rs": HERE / "fixtures.rs",
        "sampler_groups.txt": HERE / "groups.txt",
    }
    if kind == "heap":
        modules["heap_meter.rs"] = HERE.parent / "heap_meter.rs"
    if kind == "counted" and pair != "private":
        modules["counted.rs"] = HERE / "counted.rs"
    patches = [] if pair == "picker" or trace else [HERE / "search.patch"]
    names = [pair, f"{pair}-{side}"]
    if kind == "counted":
        names += [n + "-counted" for n in names]
    for name in names:
        patch = HERE / f"{name}.patch"
        if patch.exists():
            patches.append(patch)
    return modules, patches


def fingerprint(files):
    return {f.name: digest(f) for f in files}


def check_profile_trace(src):
    for path in ("auction.rs", "decision.rs"):
        if "t.samples.push(ordered::Sample" not in (src / path).read_text():
            raise ValueError(f"Missing native profile trace in {path}")
    if (
        "full as usize != trace.samples.len()"
        not in (src / "table/ordered_probe.rs").read_text()
    ):
        raise ValueError("Missing complete sweep assertion")


def stage(destination, pair, side, kind):
    source = PINS[pair][SIDES.index(side)]
    modules, patches = files(pair, side, kind)
    inputs = fingerprint([*modules.values(), *patches])
    data = subprocess.check_output(
        ["git", "archive", source, "rust", "rust-toolchain.toml"]
    )
    destination.mkdir()
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(destination, filter="data")
    for patch in patches:
        subprocess.run(
            ["git", "apply", "--whitespace=error", patch], cwd=destination, check=True
        )
    table = destination / "rust/src/table"
    if pair == "buffer" and kind == "counted":
        check_profile_trace(table.parent)
    for target, path in modules.items():
        shutil.copyfile(path, table / target)
    with (table / "mod.rs").open("a") as out:
        for name in ("sampler_adapter", "sampler_fixtures", "sampler_bench"):
            print(f"\n#[cfg(test)]\npub(crate) mod {name};", file=out)
    return dict(
        source=source,
        tree=capture("git", "rev-parse", source + ":rust"),
        inputs=inputs,
        staged={
            str(p.relative_to(destination)): digest(p)
            for p in sorted(destination.rglob("*"))
            if p.is_file()
        },
    )


def build(out, pair, side, kind):
    pin = harness()
    if out.is_relative_to(Path(capture("git", "rev-parse", "--show-toplevel"))):
        raise ValueError("Use a fresh directory outside Git")
    out.mkdir()
    dest = out / "source"
    meta = stage(dest, pair, side, kind)
    env = {
        k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ
    }
    env.update(
        PYO3_PYTHON=sys.executable,
        CARGO_BUILD_JOBS="1",
        RAYON_NUM_THREADS="1",
        CARGO_TARGET_DIR=str(out / "target"),
        RUSTFLAGS=" ".join(flags(side, kind, pair)),
    )
    command = [
        "nice",
        "-n",
        "15",
        "cargo",
        "test",
        "--locked",
        "--release",
        "--manifest-path",
        "rust/Cargo.toml",
        "--lib",
        "--features",
        "rl",
        "--no-run",
        "--message-format=json-render-diagnostics",
    ]
    info = dict(
        python=platform.python_version(),
        host=platform.platform(),
        rustc=capture("rustc", "-Vv"),
        cargo=capture("cargo", "-V"),
        locks=fingerprint(
            [
                dest / "rust/Cargo.lock",
                dest / "rust/Cargo.toml",
                dest / "rust-toolchain.toml",
            ]
        ),
        command=command,
    )
    if not info["rustc"].startswith("rustc 1.101.0 ") or info["python"] != "3.15.3":
        raise ValueError("Unexpected toolchain")
    with (
        (out / "build.jsonl").open("x") as log,
        (out / "compiler.log").open("x") as err,
    ):
        subprocess.run(command, cwd=dest, env=env, stdout=log, stderr=err, check=True)
    events = [
        json.loads(line) for line in (out / "build.jsonl").read_text().splitlines()
    ]
    (artifact,) = [row for row in events if row.get("executable")]
    if (
        artifact["features"] != ["rl"]
        or not artifact["profile"]["test"]
        or artifact["profile"]["opt_level"] != "3"
    ):
        raise ValueError("Expected release library test with rl")
    binary = out / "probe"
    shutil.copy2(artifact["executable"], binary)
    if harness() != pin or any(
        digest(dest / k) != v for k, v in meta["staged"].items()
    ):
        raise ValueError("Source changed during build")
    result = dict(
        **meta,
        harness=pin,
        side=side,
        pair=pair,
        kind=kind,
        settings=info,
        flags=flags(side, kind, pair),
        sha=digest(binary),
    )
    manifest = out / "manifest.json"
    manifest.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(manifest, digest(manifest))


def verify(root, pair, kind, pins, revision):
    builds = []
    for side, source, pin in zip(SIDES, PINS[pair], pins, strict=True):
        folder = root / kind / side
        manifest = folder / "manifest.json"
        if digest(manifest) != pin:
            raise ValueError("Unpinned manifest")
        row = json.loads(manifest.read_text())
        if (
            (row["source"], row["harness"], row["side"], row["kind"], row["pair"])
            != (source, revision, side, kind, pair)
            or row["flags"] != flags(side, kind, pair)
            or digest(folder / "probe") != row["sha"]
            or (builds and builds[0]["settings"] != row["settings"])
        ):
            raise ValueError("Mismatched build or settings")
        if (
            pair == "buffer"
            and builds
            and any(row[k] != builds[0][k] for k in ("inputs", "flags"))
        ):
            raise ValueError("Mismatched buffer overlay")
        builds.append(row)
    return builds


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("pair", choices=PINS)
    p.add_argument("kind", choices=KINDS)
    p.add_argument("side", choices=SIDES)
    a = p.parse_args()
    base = a.root.resolve() / a.kind
    base.mkdir(parents=True, exist_ok=True)
    build(base / a.side, a.pair, a.side, a.kind)
