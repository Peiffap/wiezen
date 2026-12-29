"""One reviewed duplicate pilot. Prepare, launch and offline verification are separate."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import struct
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

from experiments import duplicate_pilot as pilot
from experiments import duplicate_wire as wire
from experiments.duplicate_progress import Progress
from experiments.fixed_build import capture
from experiments.ordered_measure import check
from experiments.ordered_study.files import lines, put, read, revision
from experiments.quiet_pair import health, quiet
from experiments.visit_cap import Ledger, uint
from rl.measurement import digest

GAME = "ec673d5fec756538a6af4237d33560b833637cf930fe98710ce703bf1b613a8f"
EMITTER = "0a2ac602a0be311154c241ca25f5b13eae003aaa1cabf4680a33a5e51a985f45"
PACK = ("requests.in", "emitter", "game", "records", "log", "exit", "plan.json")
OUTPUT = ("requests.in", "records", "log", "exit")


def hashes(folder, names):
    return {name: digest(folder / name) for name in names}


def clean():
    check(not capture("git", "status", "--porcelain"), "Modified checkout")
    return revision()


def native(folder, binary, test, cap=None):
    """Use a fresh private session, one exact ignored test and no inherited overrides."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("WIEZEN_", "RUST_TEST_"))
    }
    env.update(
        WIEZEN_DATA_DIR=str(folder / "data"),
        WIEZEN_DUPLICATE_INPUT=str(folder / "requests.in"),
        WIEZEN_DUPLICATE_OUTPUT=str(folder / "records"),
        RAYON_NUM_THREADS="1",
        RUST_TEST_THREADS="1",
    )
    if cap is not None:
        env["WIEZEN_VISIT_CAP"] = str(cap)
    with (folder / "log").open("x") as log:
        return subprocess.Popen(
            [binary, "--exact", test, "--ignored", "--nocapture", "--test-threads=1"],
            cwd=folder,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def requests(path):
    with path.open() as f:
        rows = tuple(tuple(map(uint, row)) for row in wire.records(f))
    check(
        rows == pilot.schedule([r[:2] for r in rows[::2]]),
        "Not the approved paired schedule",
    )
    return rows


def registration(root, prior, expected):
    packed = prior.read_bytes()
    check(hashlib.sha256(packed).hexdigest() == expected, "Changed prior inventory")
    excluded = {n for (n,) in struct.iter_unpack(">Q", packed)}
    check(len(excluded) * 8 == len(packed), "Duplicate prior slots")
    req = requests(root / "requests.in")
    with (root / "records").open() as f:
        return pilot.register(
            [r[:2] for r in req[::2]],
            f,
            (root / "log").read_text(),
            returncode=int((root / "exit").read_text()),
            prior=excluded,
            inventory_sha256=expected,
        )


def prepare(root, game, emitter, source, prior, expected):
    """Input is an independently supplied schedule. Only the key exporter can run."""
    head = clean()
    check(
        digest(game) == GAME
        and digest(emitter) == EMITTER
        and digest(prior) == expected,
        "Unexpected binary or prior",
    )
    root.mkdir()
    for path, name in ((game, "game"), (emitter, "emitter"), (source, "requests.in")):
        shutil.copy2(path, root / name)
    requests(root / "requests.in")
    check(
        digest(root / "emitter") == EMITTER and digest(root / "game") == GAME,
        "Changed staged probe",
    )
    with native(root, root / "emitter", pilot.EXPORT) as proc:
        rc = proc.wait()
    put(root / "exit", rc)
    plan = registration(root, prior, expected)
    put(root / "plan.json", asdict(plan))
    check(clean() == head, "Changed reader")
    put(
        root / "registration.json",
        dict(source=head, plan=plan.pin(), files=hashes(root, PACK)),
    )
    return digest(root / "registration.json")


def approved_plan(root, approved):
    path = root / "registration.json"
    check(digest(path) == approved, "Unapproved registration")
    (seal,) = read(path)
    check(
        seal["source"] == clean()
        and seal["files"] == hashes(root, PACK)
        and seal["files"]["game"] == GAME
        and seal["files"]["emitter"] == EMITTER,
        "Changed registration",
    )
    (obj,) = read(root / "plan.json")
    for field in ("requests", "keys"):
        obj[field] = tuple(map(tuple, obj[field]))
    plan = pilot.Plan(**obj)
    check(
        plan.pin() == seal["plan"] and plan.requests == requests(root / "requests.in"),
        "Changed plan",
    )
    return plan


def host(group, remaining):
    def get(*args):
        return subprocess.check_output(
            args, timeout=min(0.6, remaining()), text=True
        ).strip()

    check(
        get("curl", "-fsS", "http://127.0.0.1:8504/_stcore/health") == "ok",
        "Unhealthy app",
    )
    return dict(
        healthy=True,
        **health(
            get("pmset", "-g", "therm"),
            get("ps", "-Aww", "-o", "pid=,pgid=,pcpu=,command="),
            group,
        ),
    )


class Guard:
    def __init__(self, path):
        self.start = time.monotonic_ns()
        self.path = path
        self.last = None
        self.samples = []

    def now(self):
        return time.monotonic_ns() - self.start

    def check_time(self):
        now = self.now()
        check(now < pilot.HOST, "Host ceiling reached")
        check(now - (self.last or 0) <= 3 * pilot.SECOND, "Missed health sample")
        return now

    def remaining(self):
        return (pilot.HOST - self.check_time()) / pilot.SECOND

    def sample(self, group=None):
        self.check_time()
        reading = host(group, self.remaining)
        now = self.check_time()
        self.last = 0 if self.last is None else now
        self.samples.append((self.last, reading))
        with self.path.open("a") as f:
            print(json.dumps(self.samples[-1]), file=f)
        check(
            quiet(reading) and reading["healthy"] is True, "Contested or unhealthy host"
        )

    def finish(self):
        self.sample()
        check(read(self.path) == [list(s) for s in self.samples], "Changed host log")
        return self.last

    def wait(self, proc, current, show):
        try:
            while proc.poll() is None:
                try:
                    proc.wait(timeout=min(1, self.remaining()))
                except subprocess.TimeoutExpired:
                    self.sample(proc.pid)
                    current.update()
                    show()
            return self.check_time()
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()


def saved(folder, count):
    for i in range(count):
        stage = folder / f"{i:02d}"
        (receipt,) = read(stage / "receipt.json")
        check(receipt.pop("files") == hashes(stage, OUTPUT), "Changed stage")
        if i == 0:
            check(receipt["prepare"] >= 15 * pilot.SECOND, "Missing cooldown")
        with (stage / "requests.in").open() as f:
            (row,) = wire.records(f)
        with (stage / "records").open() as stream:
            yield pilot.Receipt(
                tuple(map(uint, row)),
                stream=stream,
                log=(stage / "log").read_text(),
                returncode=int((stage / "exit").read_text()),
                **receipt,
            )


def ledger(folder, count):
    files = ["load.jsonl", "summary.json"] + [
        f"{i:02d}/receipt.json" for i in range(count)
    ]
    return hashes(folder, files)


def verify(root, approved, completion):
    """Offline audit of the frozen files without executing the probes."""
    plan = approved_plan(root, approved)
    folder = root / "pilot"
    path = folder / "complete.json"
    check(digest(path) == completion, "Unapproved completion")
    (done,) = read(path)
    count = len(plan.requests)
    check(
        done["registration"] == approved and done["files"] == ledger(folder, count),
        "Changed completion",
    )
    report = pilot.audit(
        plan,
        saved(folder, count),
        approved=plan.pin(),
        end=done["end"],
        readings=read(folder / "load.jsonl"),
    )
    check(
        read(folder / "summary.json") == [report] and digest(path) == completion,
        "Blinded summary changed",
    )
    return report


def interrupted(current):
    """Report only complete records. A terminated worker can leave a torn line."""
    if current is None:
        return None
    folder = current.path.parent
    files = hashes(folder, [name for name in OUTPUT if (folder / name).is_file()])
    rc = read(folder / "exit")[0] if "exit" in files else None
    try:
        current.update()
    except (ValueError, IndexError):
        # The incremental reader retains the intact prefix. Never let a
        # malformed tail overwrite the original reason for stopping.
        pass
    return dict(
        files=files,
        returncode=rc,
        recorded_visits=current.used,
        final_debit="unknown" if not current.stopped else "stopped",
    )


def run(root, approved):
    """Stop the entire campaign at the first discrepancy. No resume path."""
    check(digest(root / "registration.json") == approved, "Unapproved registration")
    folder = root / "pilot"
    folder.mkdir()
    guard = Guard(folder / "load.jsonl")
    used = complete = 0
    current = plan = None

    def show(stop=None):
        pilot.progress(
            folder,
            plan,
            complete=complete,
            used=used,
            elapsed_ns=guard.now(),
            current=current,
            stop=stop,
        )

    try:
        guard.sample()
        plan = approved_plan(root, approved)
        show()
        print(folder / "index.html", flush=True)
        cooldown = guard.now() + 15 * pilot.SECOND
        while guard.now() < cooldown:
            time.sleep(1)
            guard.sample()
        for i, request in enumerate(plan.requests):
            guard.sample()
            start = guard.now()
            cap = Ledger(pilot.VISITS - used).cap
            stage = folder / f"{i:02d}"
            stage.mkdir()
            lines(stage / "requests.in", [" ".join(map(str, request))])
            current = Progress(stage / "records", [request], cap)
            check(digest(root / "game") == GAME, "Changed game executable")
            launch = guard.check_time()
            with native(stage, root / "game", wire.TEST, cap) as proc:
                try:
                    exit_ns = guard.wait(proc, current, show)
                finally:
                    rc = proc.returncode
                    put(stage / "exit", rc)
            if rc:
                if not current.path.exists():
                    raise ValueError(
                        f"No native records after {used} visits, final debit unknown"
                    )
                with current.path.open() as stream:
                    pilot.failed(wire.records(stream), used, cap)
            guard.sample()
            if i % 2 == 0:
                keys = dict(enumerate(plan.keys[i // 2]))
                path = {}
            check(
                (stage / "requests.in").read_text()
                == " ".join(map(str, request)) + "\n",
                "Changed staged input",
            )
            with current.path.open() as stream:
                charge = pilot.accept(
                    stream, keys, path, request, cap, (stage / "log").read_text(), rc
                )["visits"]
            files = hashes(stage, OUTPUT)
            put(
                stage / "receipt.json",
                dict(
                    files=files,
                    cap=cap,
                    prepare=start,
                    launch=launch,
                    exit=exit_ns,
                    verified=guard.check_time(),
                ),
            )
            used += charge
            complete += 1
            current = None
            show()

        guard.sample()
        check(approved_plan(root, approved) == plan, "Changed registration during run")
        guard.sample()
        report = pilot.audit(
            plan,
            saved(folder, complete),
            approved=plan.pin(),
            end=guard.finish,
            readings=guard.samples,
        )
        put(folder / "summary.json", report)
        files = ledger(folder, complete)
        guard.check_time()
        page = Progress(folder / "pilot", plan.requests, pilot.VISITS)
        page.used = used
        page.games = 4 * complete
        page.done = page.targets.copy()
        page.publish("Complete · independent review pending")
        guard.check_time()
        put(
            folder / "complete.json",
            dict(registration=approved, end=guard.last, files=files),
        )
        return digest(folder / "complete.json")
    except BaseException as exc:
        reason = f"{type(exc).__name__} {exc}"
        put(
            folder / "failed.json",
            dict(
                complete=complete,
                verified_visits=used,
                elapsed_ns=guard.now(),
                reason=reason,
                partial=interrupted(current),
            ),
        )
        if plan is not None:
            show(reason)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "review", "run", "audit"):
        cmd = sub.add_parser(name)
        cmd.add_argument("root", type=Path)
        if name == "prepare":
            for key in ("game", "emitter", "source"):
                cmd.add_argument(key, type=Path)
        else:
            cmd.add_argument("approved")
        if name in ("prepare", "review"):
            cmd.add_argument("prior", type=Path)
            cmd.add_argument("expected")
        if name == "audit":
            cmd.add_argument("completion")
    args = parser.parse_args()
    root = args.root.resolve()
    check(Path.cwd() not in (root, *root.parents), "Use a fresh external directory")
    if args.action in ("prepare", "run"):
        check(
            os.getpriority(os.PRIO_PROCESS, 0) >= 15,
            "Expected low-priority serial worker",
        )
    if args.action == "prepare":
        print(
            prepare(
                root, args.game, args.emitter, args.source, args.prior, args.expected
            )
        )
    elif args.action == "review":
        plan = approved_plan(root, args.approved)
        check(
            registration(root, args.prior, args.expected) == plan, "Changed reservation"
        )
        print(plan.pin())
    elif args.action == "run":
        print(run(root, args.approved))
    else:
        print(json.dumps(verify(root, args.approved, args.completion), allow_nan=False))


if __name__ == "__main__":
    main()
