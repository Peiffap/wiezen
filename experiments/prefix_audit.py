"""Fixed-work comparison of observed and simulated follow evidence."""

import argparse
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from typing import NamedTuple

from rl.duel import interval
from rl.measurement import digest

REVISION = "0386e020ed18570c68c5d528d22e8b8a2fee0ce372944a8415540654956d4197"


def instrument(src):
    """Only alter the disposable copy. The prefix control shifts the masks
    for later cards but records no new follow observations.
    """
    folder = src / "table/positions"
    folder.mkdir()
    with folder.with_suffix(".rs").open("a") as out:
        out.write("\n#[cfg(test)]\npub(crate) mod prefix;\n")
    with (src / "table/mod.rs").open("a") as out:
        out.write("\n#[cfg(test)]\npub(crate) use positions::prefix;\n")
    probe = folder / "prefix.rs"
    probe.write_bytes(Path(__file__).with_name("prefix_probe.rs").read_bytes())
    search = src / "search.rs"
    code = search.read_text()
    for before, after in [
        (
            "counts.record(pos.next, pos.lead, card);",
            """let lead = if crate::table::prefix::PREFIX.get() { None } else { pos.lead };
                counts.record(pos.next, lead, card);""",
        ),
        ("tree.reset();", "tree.reset();\n        let (mut sum,mut squares)=(0.,0.);"),
        (
            "for (i, candidate) in legal.cards().enumerate() {",
            """sum += weight;
            squares += weight * weight;
            for (i, candidate) in legal.cards().enumerate() {""",
        ),
        (
            "        Ok(legal\n",
            "        crate::table::prefix::record(sum,squares);\n        Ok(legal\n",
        ),
    ]:
        if code.count(before) != 1:
            raise ValueError(f"Unexpected private card kernel at {before}")
        code = code.replace(before, after)
    search.write_text(code)
    return probe


def probe(work):
    archive = work / "source.tar"
    subprocess.run(
        ["git", "archive", REVISION, "rust", "rust-toolchain.toml", "-o", archive],
        check=True,
    )
    subprocess.run(["tar", "-xf", archive, "-C", work], check=True)
    source = instrument(work / "rust/src")
    env = dict(
        os.environ, PYO3_PYTHON=sys.executable, CARGO_TARGET_DIR=str(work / "target")
    )
    if sys.platform == "linux":
        lib = sysconfig.get_config_var("LIBDIR")
        if lib:
            env["LD_LIBRARY_PATH"] = os.pathsep.join(
                filter(None, (lib, env.get("LD_LIBRARY_PATH")))
            )
    run = subprocess.run(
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
            "table::positions::prefix::observed_follows",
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
    if run.returncode:
        raise RuntimeError(f"Rust probe failed\n{run.stdout[-800:]}")
    artifacts = (
        json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")
    )
    (binary,) = [r["executable"] for r in artifacts if r.get("executable")]
    print("Test executable", digest(binary))
    print(
        "Source",
        REVISION,
        "probe",
        digest(source),
        "search",
        digest(work / "rust/src/search.rs"),
    )
    return run.stdout


MODES = ("inference", "prefix", "online")


class Position(NamedTuple):
    block: int
    index: int
    seed: int
    played: int
    contract: str
    width: int
    log_gain: float


class Decision(NamedTuple):
    action: int
    review: float
    hindsight: float
    outer: float
    calls: int
    ess_sum: float
    low: int
    visits: int


def parse(output, size=64):
    """One position per deal. Refuse missing, duplicated or unpaired trials."""
    games = defaultdict(dict)
    seeds = set()
    for line in output.splitlines():
        if "audit " not in line:
            continue
        fields = line.split("audit ")[1].split()
        tag, index, seed, stage, label, width, log_gain = fields[:7]
        stream, mode, action, value, actual, root, calls, ess, low, visits = fields[7:]
        key = Position(
            int(tag),
            int(index),
            int(seed),
            int(stage),
            label,
            int(width),
            float(log_gain),
        )
        trial = (mode, int(stream))
        if trial in games[key]:
            raise ValueError("Repeated trial")
        games[key][trial] = Decision(
            int(action),
            float(value),
            float(actual),
            float(root),
            int(calls),
            float(ess),
            int(low),
            int(visits),
        )
    expected = {(tag, n) for tag in [131, 137] for n in range(size)}
    if {(p.block, p.index) for p in games} != expected or len(games) != len(expected):
        raise ValueError("Incomplete block or mismatched observations")
    for key, game in games.items():
        if key.seed in seeds or set(game) != {(m, i) for m in MODES for i in range(2)}:
            raise ValueError("Duplicate deal or incomplete comparison")
        seeds.add(key.seed)
        for i in range(2):
            if game["prefix", i].outer != game["online", i].outer:
                raise ValueError("Different root weights for identical prefixes")
        by_action = {}
        for d in game.values():
            pair = (d.review, d.hindsight)
            if by_action.setdefault(d.action, pair) != pair:
                raise ValueError("Unpaired action values")
    return games


def paired(games, left, right, field):
    return [
        fmean(
            getattr(g[left, i], field) - getattr(g[right, i], field) for i in range(2)
        )
        for g in games.values()
    ]


def estimate(values):
    limits = interval(values, fmean)
    bounds = f"[{limits[0]:+.4f}, {limits[1]:+.4f}]" if limits else "unavailable"
    return f"{fmean(values):+.4f} {bounds}"


def report(games):
    print(
        "Positions",
        len(games),
        "reconstruction gain",
        estimate([p.log_gain for p in games]),
    )
    print("Action evaluations per policy", sum(p.width * 32 for p in games))
    for mode in MODES:
        trials = [(g[mode, 0], g[mode, 1]) for g in games.values()]
        rows = [d for pair in trials for d in pair]
        calls = sum(d.calls for d in rows)
        per_game = [
            sum(d.ess_sum for d in pair) / sum(d.calls for d in pair)
            for pair in trials
            if any(d.calls for d in pair)
        ]
        repeat = sum(a.action != b.action for a, b in trials)
        print(
            f"{mode} changed {repeat}/{len(trials)} on repeat, "
            f"outer ESS {fmean(d.outer for d in rows):.3f} (min {min(d.outer for d in rows):.3f}), "
            f"inner ESS {fmean(per_game):.3f} on {len(per_game)} deals, "
            f"{sum(d.low for d in rows) / calls:.3%} below two, "
            f"{calls:,} private choices, {sum(d.visits for d in rows):,} visits"
        )
    for a, b in [
        ("prefix", "inference"),
        ("online", "inference"),
        ("online", "prefix"),
    ]:
        changes = [
            sum(g[a, i].action != g[b, i].action for i in range(2))
            for g in games.values()
        ]
        instability = [
            int(g[a, 0].action != g[a, 1].action)
            - int(g[b, 0].action != g[b, 1].action)
            for g in games.values()
        ]
        print(
            f"{a} minus {b}, {sum(changes)} differences, {changes.count(2)} on both streams, "
            f"repeat change rate difference {estimate(instability)}"
        )
        for field in ("review", "hindsight"):
            values = paired(games, a, b, field)
            largest = max(range(len(values)), key=lambda i: abs(values[i]))
            later = [v for k, v in zip(games, values) if k.played]
            print(
                field,
                estimate(values),
                "after opening lead",
                estimate(later),
                "without largest absolute contribution",
                fmean(values[:largest] + values[largest + 1 :]),
                "streams",
                *(
                    fmean(
                        getattr(g[a, i], field) - getattr(g[b, i], field)
                        for g in games.values()
                    )
                    for i in range(2)
                ),
                "blocks",
                *(
                    fmean(v for k, v in zip(games, values) if k.block == t)
                    for t in (131, 137)
                ),
            )
            for k, v in sorted(zip(games, values), key=lambda p: -abs(p[1]))[:3]:
                g = games[k]
                print(
                    k,
                    field,
                    v,
                    [(g[a, i].action, g[b, i].action) for i in range(2)],
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows", type=Path, help="Write individual decisions to a new file"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        output = probe(Path(tmp))
    games = parse(output)
    if args.rows:
        with args.rows.open("x") as out:
            for line in output.splitlines():
                if "audit " in line:
                    print("audit", line.split("audit ")[1], file=out)
    report(games)


if __name__ == "__main__":
    main()
