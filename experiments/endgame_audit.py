"""Measure private replies on trick twelve against exhaustive payout bounds."""

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from rl.duel import interval
from rl.measurement import digest

REVISION = "785ea8c417474ee11b76a71e8b713f26d9ef042356f82de0efc360fc59972d7b"
BOARDS = 1024


def probe(work):
    """Compile a test in a disposable copy. The installed wheel is never loaded."""
    archive = work / "source.tar"
    subprocess.run(["git", "archive", REVISION, "rust", "-o", archive], check=True)
    subprocess.run(["tar", "-xf", archive, "-C", work], check=True)
    folder = work / "rust/src/table/positions"
    folder.mkdir()
    with folder.with_suffix(".rs").open("a") as out:
        out.write("\n#[cfg(test)]\nmod suffix;\n")
    source = Path(__file__).with_name("endgame_probe.rs")
    (folder / "suffix.rs").write_bytes(source.read_bytes())
    cargo = [
        "cargo",
        "test",
        "--locked",
        "--release",
        "--lib",
        "--features",
        "rl",
        "-j1",
    ]
    env = dict(
        os.environ, PYO3_PYTHON=sys.executable, CARGO_TARGET_DIR=str(work / "target")
    )

    def run(*args):
        return subprocess.check_output(
            [*cargo, *args], cwd=work / "rust", env=env, text=True
        )

    build = run("--no-run", "--message-format=json-render-diagnostics")
    (binary,) = [
        row["executable"]
        for row in map(json.loads, build.splitlines())
        if row.get("executable")
    ]
    print(
        "Source",
        REVISION,
        "probe",
        digest(source),
        "test executable",
        digest(binary),
        flush=True,
    )
    return run(
        "table::positions::suffix::suffix_screen",
        "--",
        "--exact",
        "--nocapture",
        "--test-threads=1",
    )


@dataclass(frozen=True)
class Reply:
    board: int
    spot: int
    deals: int
    guarantee: int
    dominance: int
    uniform: float | None
    actual: float
    second: tuple[int, ...]

    def fits(self, draws):
        # Per root card. Each draw prices both cards, so the factor of two
        # cancels. Later players have at most two moves before the forced trick.
        return self.deals * (1 << (3 - self.spot)) <= draws


def parse(output):
    blocks = {119: {}, 123: {}}
    for line in output.splitlines():
        if "probe " not in line:
            continue
        tag, board, spot, count, guarantee, dominance, ev, actual, *picks = line.split(
            "probe "
        )[1].split()
        row = Reply(
            int(board),
            int(spot),
            int(count),
            int(guarantee),
            int(dominance),
            None if ev == "unknown" else float(ev),
            float(actual),
            tuple(map(int, picks)),
        )
        block = blocks[int(tag)]
        key = (row.board, row.spot)
        if key in block or not (0 <= row.board < BOARDS and 0 <= row.spot < 4):
            raise ValueError("Invalid or repeated position")
        if len(picks) != 4 or not all(0 <= v <= 8 for v in row.second):
            raise ValueError("Invalid trial counts")
        block[key] = row
    for block in blocks.values():
        if any((n, 0) not in block for n in range(BOARDS)):
            raise ValueError("Missing leads")
    return blocks


def compare(rows, j, method):
    """Count changes and average the eight trials before summing within game."""
    changes = 0
    expected = 0.0
    hindsight = [0.0] * BOARDS
    for row in rows:
        if method == "uniform":
            if not row.uniform:
                continue  # no proof or exact tie, keep the sampled action
            prefer_second = row.uniform > 0
        else:
            sign = row.guarantee if method == "guarantee" else row.dominance
            if not sign or (method == "bounded" and not row.fits(4 << j)):
                continue
            prefer_second = sign > 0
        delta = 8 * int(prefer_second) - row.second[j]
        changes += abs(delta)
        hindsight[row.board] += delta * row.actual / 8
        if method == "uniform":
            expected += delta * row.uniform / 8
    return changes, expected / BOARDS if method == "uniform" else None, hindsight


def report(rows):
    fourth = [r for r in rows if r.spot == 3]
    print(
        "Positions",
        len(rows),
        "unique guarantee",
        sum(bool(r.guarantee) for r in rows),
        "dominance",
        sum(bool(r.dominance) for r in rows),
        "exact uniform",
        sum(r.uniform is not None for r in rows),
        "strict uniform",
        sum(bool(r.uniform) for r in rows),
    )
    print(
        "Fourth hand",
        len(fourth),
        "deals",
        sum(r.deals for r in fourth),
        "fit four",
        sum(r.fits(4) for r in fourth),
    )
    for j in range(4):
        print("Draws", 4 << j, "bounded positions", sum(r.fits(4 << j) for r in rows))
        for method in ("guarantee", "dominance", "bounded", "uniform"):
            changes, expected, actual = compare(rows, j, method)
            print(
                method,
                "switches",
                changes,
                "uniform gain",
                expected,
                "hindsight gain",
                fmean(actual),
                "95% interval",
                interval(actual, fmean),
                "largest board",
                max(enumerate(actual), key=lambda p: abs(p[1])),
            )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        blocks = parse(probe(Path(tmp)))
    for tag, block in blocks.items():
        print("Deal tag", tag)
        report(block.values())


if __name__ == "__main__":
    main()
