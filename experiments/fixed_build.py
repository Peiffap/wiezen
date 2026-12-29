"""Build two pinned, isolated extensions, serially, before cooling and timing."""

import argparse
import json
import os
import platform
import shutil
import subprocess
from pathlib import Path

from rl.measurement import digest

HARNESS_REV = "7e7ad87b4de5e241008e56f3f03ae645076021a2a9b37d515cd6a14c1dcf25e1"
AFTER_29 = "34cd65f92fefb3d9aed86c53782b6d504696c9c1c3ceada9a09600cd92599490"
AFTER_31 = "327d0e86c1eff548ada099b70042db0eb999f7342b1dd2472b3d77c7d6da6d4c"
STUDIES = {"27-29": (HARNESS_REV, AFTER_29), "31": (AFTER_29, AFTER_31)}


def capture(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def build(root, arm, rev):
    checkout = root / arm
    subprocess.run(["git", "worktree", "add", "--detach", checkout, rev], check=True)

    def git(*args):
        return capture("git", "-C", checkout, *args)

    if git("status", "--porcelain") or git("rev-parse", "HEAD") != rev:
        raise ValueError("Wrong or dirty checkout")
    env = {
        k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ
    }
    env.update(CARGO_BUILD_JOBS="1", RAYON_NUM_THREADS="1")
    cmd = ["uv", "sync", "--locked", "--reinstall-package", "wiezen-assistant"]
    with (root / f"{arm}.log").open("x") as log:
        subprocess.run(
            cmd, cwd=checkout, env=env, stdout=log, stderr=subprocess.STDOUT, check=True
        )
    if git("status", "--porcelain"):
        raise ValueError("Build changed source")
    (extension,) = (checkout / "wiezen_core").glob("_wiezen_core.*.so")
    dest = root / f"binary-{arm}"
    dest.mkdir()
    target = dest / extension.name
    shutil.copy2(extension, target)
    (fingerprint,) = (checkout / "rust/target/release/build/wiezen-core").glob(
        "*/fingerprint/lib-_wiezen_core.json"
    )
    rust = json.loads(fingerprint.read_text())
    if json.loads(rust["features"]) != ["rl"] or rust["rustflags"] != [
        "-C",
        "link-arg=-undefined",
        "-C",
        "link-arg=dynamic_lookup",
    ]:
        raise ValueError("Unexpected features or compiler flags")
    settings = dict(
        python=capture(checkout / ".venv/bin/python", "-V"),
        uv=capture("uv", "--version"),
        rustc=capture("rustc", "-Vv"),
        linker=capture("xcrun", "--find", "ld"),
        compiler=capture("clang", "--version"),
        sdk=capture("xcrun", "--show-sdk-version"),
        host=platform.platform(),
        cargo={
            k: rust[k] for k in ("rustc", "profile", "features", "target", "rustflags")
        },
        command=cmd,
        build_jobs=1,
        rayon=1,
        locks={
            str(f): digest(checkout / f)
            for f in (
                "uv.lock",
                "rust/Cargo.lock",
                "pyproject.toml",
                "rust/Cargo.toml",
                "rust-toolchain.toml",
            )
        },
    )
    if (
        settings["python"] != "Python 3.15.3"
        or not settings["uv"].startswith("uv 0.14.0 ")
        or not settings["rustc"].startswith("rustc 1.101.0 ")
    ):
        raise ValueError("Toolchain drift")
    result = dict(
        source=rev,
        tree=git("rev-parse", "HEAD^{tree}"),
        rust_tree=git("rev-parse", "HEAD:rust"),
        dirty=False,
        path=str(target.relative_to(root)),
        sha=digest(target),
        settings=settings,
    )
    (root / f"{arm}.json").write_text(json.dumps(result, indent=2))
    print(arm, rev, result["sha"], flush=True)
    return result


def pins(root, study="27-29"):
    a, b = [json.loads((root / f"{k}.json").read_text()) for k in "AB"]
    if (
        a["settings"] != b["settings"]
        or (a["source"], b["source"]) != STUDIES[study]
        or a["sha"] == b["sha"]
        or any(m["dirty"] for m in (a, b))
    ):
        raise ValueError("Unmatched build identities")
    return [(m["source"], root / m["path"], m["sha"]) for m in (a, b)]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--study", choices=STUDIES, default="27-29")
    args = p.parse_args()
    root = args.root.resolve()
    root.mkdir()
    for arm, revision in zip("AB", STUDIES[args.study], strict=True):
        build(root, arm, revision)
    pins(root, args.study)
