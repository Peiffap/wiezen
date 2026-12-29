"""One fixed native identity per directory, new files for every stage."""

import hashlib
import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone

from experiments.ordered_measure import check
from rl.measurement import digest


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def lines(path, values):
    with path.open("x") as f:
        for value in values:
            print(
                value if isinstance(value, str) else json.dumps(value, allow_nan=False),
                file=f,
            )


def put(path, data):
    lines(path, [data])


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def revision():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def init(root, probe, source, native):
    root.mkdir()
    target = root / "probe"
    shutil.copy2(probe, target)
    put(
        root / "probe.json",
        dict(
            sha=digest(target),
            revision=source,
            bridge=digest(native.__file__),
            harness=revision(),
        ),
    )


CAPPED_DRIVERS = {
    "teacher": "table::ordered_fixtures::ordered_teacher",
    "lead_pair": "table::opening_lead::lead_pair",
    "lead_bank": "table::opening_lead::lead_bank",
    "lead_truth": "table::opening_lead::lead_truth",
}


def run(root, folder, kind, inputs, *, meter=None, cap=None):
    """Run one ignored test on a fresh output. A failed stage cannot be appended."""
    check(not (root / "pause").exists(), "Study paused")
    target = root / "probe"
    info = json.loads((root / "probe.json").read_text())
    check(digest(target) == info["sha"], "Binary mismatch")
    check(
        not kind.startswith("lead_") or cap is not None,
        "Lead probes require a remaining budget",
    )
    key = {
        "teacher": "TEACHER",
        "labels": "LABEL",
        "bank": "ORDERED",
        "lead_pair": "LEAD",
        "lead_bank": "LEAD",
        "lead_truth": "LEAD",
        "mechanism": "MECHANISM",
        "joined_settlement": "SETTLED",
    }[kind]
    src = folder / (kind + ".in")
    out = folder / (kind + ".out")
    check(not out.exists(), "Existing native output")
    lines(src, inputs)
    env = {k: v for k, v in os.environ.items() if not k.startswith("WIEZEN_")}
    env.update(RAYON_NUM_THREADS="1", RUST_TEST_THREADS="1", OMP_NUM_THREADS="1")
    env[f"WIEZEN_{key}_INPUT"] = str(src)
    env[f"WIEZEN_{key}_OUTPUT"] = str(out)
    if meter is not None:
        check(kind == "bank" and meter in range(4), "Unknown historical pricing mode")
        env.update(
            WIEZEN_PRICE_CUT=str(meter), WIEZEN_PRICES_OUTPUT=str(folder / "prices")
        )
    cmd = [
        str(target),
        {
            "mechanism": "mechanism_teacher",
            "joined_settlement": "joined_settlement",
        }.get(kind, f"ordered_{kind}"),
        "--ignored",
        "--nocapture",
        "--test-threads=1",
    ]
    if cap is not None:
        check(cap > 0, "Visit cap exhausted")
        env["WIEZEN_VISIT_CAP"] = str(cap)
        cmd = [
            str(target),
            "--exact",
            CAPPED_DRIVERS[kind],
            "--ignored",
            "--test-threads=1",
            "--show-output",
        ]
    put(
        folder / (kind + ".manifest"),
        dict(
            binary=info,
            source=digest(src),
            revision=revision(),
            start=stamp(),
            cmd=cmd,
            meter=meter,
            **({"cap": cap} if cap is not None else {}),
        ),
    )
    log = folder / (kind + ".log")
    with log.open("x") as f:
        start = time.monotonic()
        subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT, check=True)
    check("1 passed;" in log.read_text(), "Missing test execution")
    put(
        folder / (kind + ".done"),
        dict(
            end=stamp(),
            seconds=time.monotonic() - start,
            output=digest(out),
            prices=digest(folder / "prices") if meter is not None else None,
        ),
    )
    return out


def position(case):
    return str(case["seed"]) + " " + (",".join(map(str, case["prefix"])) or "-")


def stream(case, domain, repeat):
    tag = f"{case['id']}|{repeat}".encode()
    return (domain << 48) + int(hashlib.sha256(tag).hexdigest()[:12], 16)
