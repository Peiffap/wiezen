"""Run an unmodified historical fixed_pair harness on a quiet macOS host."""

import argparse
import json
import os
import re
import signal
import subprocess
import time
from math import isfinite
from pathlib import Path

from experiments.fixed_build import HARNESS_REV, STUDIES, capture, pins
from rl.measurement import digest

PANEL = Path(__file__).resolve().parents[1] / "docs/fixed_development.txt"
PANEL_SHA = "a8463019b7ccc2e70e2bb72e1a8e9bfca5acd449fe32277ca6ce8602f4a14bf1"
LIBRARY = "bec929d7473b0f5410e3932dd557fa8fdcc203fd11fbe17fe57482d602f5ac59"
HARNESS = "6dbe82c5dd8ffeabdee66060ba889486672f14b85b6c21b59e98dae772763d9f"


def panel(library):
    if digest(PANEL) != PANEL_SHA or digest(library / "cases.jsonl") != LIBRARY:
        raise ValueError("Unexpected panel or library")
    return list(map(int, PANEL.read_text().split()))


def health(thermal, processes, group):
    """Retain aggregate loads only. Exclude our own isolated process group."""
    if not all(s in thermal for s in ("No thermal warning", "No performance warning")):
        raise ValueError("Thermal or performance warning")
    for field in ("CPU_Speed_Limit", "CPU_Scheduler_Limit"):
        if not re.search(rf"\b{field}\s*=\s*100\b", thermal):
            raise ValueError("Power limit below 100 or unavailable")
    loads = []
    for line in processes.splitlines():
        pid, gid, cpu, cmd = line.split(None, 3)
        if int(gid) == group or int(pid) == os.getpid():
            continue
        # macOS ps prints interpreter paths with spaces without quoting them.
        # Look for the executable basename and then match only its arguments.
        interpreter = re.search(r"(?:^|/)python(?:[0-9.]+t?)?(?=\s|$)", cmd, re.I)
        if re.search(r"(?:^|/)(?:cargo|rustc|maturin|probe|clang|ld)(?:\s|$)", cmd) or (
            interpreter
            and re.search(
                r"(?:\s-m\s+(?:practice_review|pytest)(?=\s|$)|\s-m\s+(?:experiments|rl)\.|(?:\s|/)practice_review\.py(?=\s|$))",
                cmd[interpreter.end() :],
            )
        ):
            raise ValueError("Competing job")
        value = float(cpu)
        if not isfinite(value) or value < 0:
            raise ValueError("Invalid process CPU")
        loads.append(value)
    if not loads:
        raise ValueError("Missing process list")
    return dict(max_cpu=max(loads), sum_cpu=round(sum(loads), 2))


def quiet(reading):
    """Apply the same strict limits to live and recorded aggregate loads."""
    if not isinstance(reading, dict):
        return False
    peak, total = reading.get("max_cpu"), reading.get("sum_cpu")
    return (
        type(peak) in (int, float)
        and type(total) in (int, float)
        and 0 <= peak < 25
        and peak <= total < 60
    )


def check_load(folder):
    # Three cooldown samples, one just before launch and one at exit.
    count = 0
    with (folder / "load.jsonl").open() as log:
        for count, line in enumerate(log, 1):
            if not quiet(json.loads(line)):
                raise ValueError("Invalid or contested load sample")
    if count < 5:
        raise ValueError("Incomplete load log")


def sample(group, log):
    reading = health(
        capture("pmset", "-g", "therm"),
        capture("ps", "-Aww", "-o", "pid=,pgid=,pcpu=,command="),
        group,
    )
    print(json.dumps(dict(time=time.time(), **reading)), file=log, flush=True)
    if not quiet(reading):
        raise ValueError("Material background load")


def verify(harness, builds):
    if (
        capture("git", "-C", harness, "rev-parse", "HEAD") != HARNESS_REV
        or capture("git", "-C", harness, "status", "--porcelain")
        or digest(harness / "experiments/fixed_pair.py") != HARNESS
    ):
        raise ValueError("Wrong harness checkout")
    for rev, binary, sha in builds:
        if digest(binary) != sha:
            raise ValueError("Changed extension " + rev)


class PairCount:
    """Count complete lines in one append-only log. The audit reads every record."""

    def __init__(self, path):
        self.path = path
        self.reset()

    def reset(self):
        self.identity = None
        self.offset = self.count = 0

    def update(self):
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            self.reset()
            return 0
        with stream:
            stat = os.fstat(stream.fileno())
            identity = (stat.st_dev, stat.st_ino)
            if identity != self.identity or stat.st_size < self.offset:
                self.reset()
                self.identity = identity
            stream.seek(self.offset)
            while chunk := stream.read(65536):
                self.count += chunk.count(b"\n")
            self.offset = stream.tell()
        return self.count


def progress(output, start, state, title, size, rounds, draws, warmup, count):
    total = size * rounds
    elapsed = time.monotonic() - start
    eta = (
        f" · about {elapsed * (total - count) / count / 60:.1f} minutes remaining"
        if count and state == "Running"
        else ""
    )
    target = output / "index.html"
    draft = target.with_suffix(".tmp")
    draft.write_text(f"""<!doctype html><meta charset="utf-8"><title>Fixed-work comparison</title>
<style>body{{margin:10% auto;max-width:48rem;padding:1rem;font:18px system-ui;color:#122844}}
progress{{width:100%;height:2rem;accent-color:#147565}}</style>
<h1>{title}</h1>
<p id="state">{state} · {count:,} / {total:,} pairs{eta}</p>
<progress max="{total}" value="{count}"></progress>
<p>{size} development decisions per round · {count // size} / {rounds} rounds finished · {draws} draws per search</p>
<p>{warmup}
Timing needs uninterrupted quiet and exact parity across every repeat.</p>
<small>Updated {time.strftime("%H:%M:%S UTC", time.gmtime())} · {elapsed:.0f} seconds elapsed</small>
<script>if ("{state}"==="Running") {{
if (Date.now() - {time.time() * 1000} > 30000) document.getElementById("state").innerText="Update overdue. Check the guard.";
setTimeout(()=>location.reload(),5000);
}}</script>""")
    draft.replace(target)


def launch(harness, library, builds, output):
    cases = panel(library)
    verify(harness, builds)
    output.mkdir()
    cmd = [
        harness / ".venv/bin/python",
        "-m",
        "experiments.fixed_pair",
        "--library",
        library,
        "--baseline",
        *builds[0][:2],
        "--candidate",
        *builds[1][:2],
        "--cases",
        *map(str, cases),
        "--draws",
        "32",
        "--repeats",
        "22",
        "--output",
        output / "pair",
    ]

    pairs = PairCount(output / "pair/pairs.jsonl")

    def display(start, state):
        baseline, candidate = [revision[:7] for revision, _, _ in builds]
        progress(
            output,
            start,
            state,
            f"Rust A · {baseline} versus {candidate}",
            128,
            22,
            32,
            "The first two rounds check repeatability and warm up both processes.",
            pairs.update(),
        )

    start = guarded(harness, cmd, output, display)
    verify(harness, builds)
    (output / "verified.json").write_text(
        json.dumps(
            dict(
                builds={rev: sha for rev, _, sha in builds},
                pairs=digest(output / "pair/pairs.jsonl"),
                settings=digest(output / "pair/settings.json"),
                load=digest(output / "load.jsonl"),
            )
        )
    )

    display(start, "Finished · audit required")


def guarded(harness, cmd, output, display):
    """Run one private process group with the same power and load checks for each study."""
    with (
        (output / "load.jsonl").open("x") as log,
        (output / "runner.log").open("x") as out,
    ):
        for _ in range(3):
            sample(None, log)
            time.sleep(5)
        sample(None, log)
        print("Guard passed. Starting one serial comparison.", flush=True)
        start = time.monotonic()
        display(start, "Running")
        with subprocess.Popen(
            cmd,
            cwd=harness,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=dict(
                os.environ,
                RAYON_NUM_THREADS="1",
                OMP_NUM_THREADS="1",
                OPENBLAS_NUM_THREADS="1",
            ),
        ) as child:
            try:
                while child.poll() is None:
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        sample(child.pid, log)
                        display(start, "Running")
                if child.returncode:
                    raise ValueError("Runner failed")
                sample(child.pid, log)
            except BaseException:
                display(start, "Invalidated")
                raise
            finally:
                # The child has a dedicated session. Never signal unrelated workers.
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGTERM)
    return start


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)

    for name in ("builds", "library", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--study", choices=STUDIES, default="27-29")
    p.add_argument(
        "--harness", type=Path, help="Clean 7e7ad87 checkout with its own .venv"
    )
    a = p.parse_args()
    if a.study == "31" and not a.harness:
        p.error("Study 31 requires a separate --harness at 7e7ad87")
    root = a.builds.resolve()
    launch(
        (a.harness or root / "A").resolve(),
        a.library.resolve(),
        pins(root, a.study),
        a.output.resolve(),
    )
