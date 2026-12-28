"""Reproduce the 31040000 inference audit. Never start a timed match."""

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from statistics import fmean

import numpy as np

from experiments.duel_report import trace_rows
from rl.duel import completed, elo_delta, estimate, net
from rl.measurement import digest

REVISION = "13684a89139016478b651ffbb6b37451269f149157ec423520f963c80740d8e6"
BINARY = "75873d2f3d9d488334a1bcdae15c704048b5e79d665590f4d0e07d64e1b127d8"
LOG = "8827e9a5bd3a99a3f4c247255c00e546bde9347c9e45edd62a1d6dcdd12766e4"


def load(directory):
    build = json.loads((directory / "build.json").read_text())
    path = directory / "games.jsonl"
    if (build["revision"], build["sha256"], digest(path)) != (REVISION, BINARY, LOG):
        raise ValueError(
            "This audit only accepts the preserved inference vs uniform run"
        )
    boards = completed(
        [json.loads(line) for line in path.read_text().splitlines()], 102
    )
    if len(boards) != 102:
        raise ValueError("Incomplete run")
    return boards


def compare_pair(left, right):
    """Complementary masks cancel the seat baseline even on different contracts."""
    if left["mask"] ^ right["mask"] != 15 or left["seed"] != right["seed"]:
        raise ValueError("Need opposite masks on one deal")
    a, b = list(trace_rows(left)), list(trace_rows(right))
    for i, (x, y) in enumerate(zip(a, b)):
        if x[1] != y[1]:
            return x[-2], i, net(left) + net(right)
    if len(a) != len(b) or left["scores"] != right["scores"]:
        raise ValueError("Inconsistent terminal history")
    return "identical", len(a), 0


def card_stage(game, index):
    earlier = list(trace_rows(game))[:index]
    plays = [r for r in earlier if r[-2] == "play"]
    if not plays:
        return "lead"
    if game["contract"] in ("Troel", "Troela") and len(plays) == 1 and plays[0][2] == 1:
        return "after mandatory lead"
    return "later play"


def summaries(boards):
    gaps = []
    totals = Counter()
    masks = Counter()
    counts = Counter()
    relative = Counter()
    work = defaultdict(Counter)
    paired = defaultdict(lambda: [0.0] * len(boards))
    seats = Counter()
    groups = defaultdict(list)
    splits = defaultdict(list)
    matches = defaultdict(lambda: ([], []))
    for idx, board in enumerate(boards):
        score = sum(map(net, board))
        gaps.append(score / 4)
        auctions = set()
        for g in board:
            totals[g["contract"]] += net(g)
            masks[g["mask"]] += net(g)
            counts[g["mask"]] += 1
            dealer = (g["trace"][0][0] - 1) % 4
            for p, points in enumerate(g["scores"]):
                sign = 1 if g["mask"] >> p & 1 else -1
                seats[p] += sign * points
                relative[(p - dealer) % 4] += sign * points
                work[sign].update(g["screen"][p])
            prefix = []
            setup = []
            for seat, a, legal, us, v, ev, _, phase, _ in trace_rows(g):
                if legal > 1 and phase != "exchange":
                    key = (phase, g["seed"], seat, tuple(prefix))
                    side = int(not g["mask"] >> seat & 1)
                    matches[key][side].append((a, v / us, ev, g["scores"][seat]))
                if phase != "play":
                    setup.append((seat, a))
                prefix.append(a)
            auctions.add(tuple(setup))
        groups["same setup" if len(auctions) == 1 else "different setup"].append(score)
        for i in [0, 1]:
            phase, step, gap = compare_pair(board[i], board[i + 2])
            if phase == "play":
                splits[card_stage(board[i], step)].append(gap)
            splits[phase].append(gap)
            paired[phase][idx] += gap / 4
    print("Mask counts", counts, "Dealer relative", relative)
    for sign, stats in work.items():
        print(
            sign,
            {
                k: stats[k]
                for k in [
                    "bid_draws",
                    "bid_confirmations",
                    "bid_visits",
                    "bid_us",
                    "draws",
                    "play_visits",
                    "play_us",
                ]
            },
        )
    for phase, g in paired.items():
        print("contribution", phase, estimate(g, fmean))
    print("Gap", estimate(gaps, fmean), "Elo", estimate(gaps, elo_delta))
    print("Contract and mask net", totals, masks, "seat differences", seats)
    print(
        "Boards",
        sum(x > 0 for x in gaps),
        gaps.count(0),
        sum(x < 0 for x in gaps),
        "positive and negative totals",
        sum(4 * x for x in gaps if x > 0),
        sum(4 * x for x in gaps if x < 0),
    )
    for k, v in (*groups.items(), *splits.items()):
        print(
            k, len(v), sum(x > 0 for x in v), v.count(0), sum(x < 0 for x in v), sum(v)
        )
    for phase in ("auction", "alone", "play"):
        shared = [
            (s, x, y)
            for (ph, s, _, _), (x, y) in matches.items()
            if ph == phase and x and y
        ]
        repeated = [(x, y) for _, x, y in shared if len(x) == len(y) == 2]

        def changed(x, y):
            return {a[0] for a in x}.isdisjoint(b[0] for b in y)

        print(
            phase,
            len(shared),
            "disjoint",
            sum(changed(x, y) for _, x, y in shared),
            "four copies",
            len(repeated),
            "cross pairs differing",
            sum(a[0] != b[0] for x, y in repeated for a, b in product(x, y)),
            "within",
            *[sum(pair[j][0][0] != pair[j][1][0] for pair in repeated) for j in [0, 1]],
        )
        rates = defaultdict(list)
        errors = defaultdict(list)
        for s, x, y in shared:
            rates[s].append(fmean(t[1] for t in x) - fmean(t[1] for t in y))
            for move in {a[0] for a in x} & {b[0] for b in y}:
                outcome = fmean(t[3] for t in x + y if t[0] == move)
                left, right = [
                    abs(fmean(t[2] for t in side if t[0] == move) - outcome)
                    for side in [x, y]
                ]
                errors[s].append(left - right)
        for label, data in [("visits/us", rates), ("matched absolute error", errors)]:
            if data:
                print(
                    label, len(data), estimate([fmean(v) for v in data.values()], fmean)
                )


def run_probe(boards, work):
    """Add a test, ablation switches and logging to a disposable historical tree."""
    archive = work / "source.tar"
    subprocess.run(["git", "archive", REVISION, "rust", "-o", str(archive)], check=True)
    subprocess.run(["tar", "-xf", str(archive), "-C", str(work)], check=True)
    src = work / "rust/src"
    with (src / "rl/positions.rs").open("a") as out:
        out.write("\n#[cfg(test)]\nmod probe;\n")
    folder = src / "rl/positions"
    folder.mkdir()
    (folder / "probe.rs").write_bytes(
        Path(__file__).with_name("inference_probe.rs").read_bytes()
    )
    auction = src / "auction.rs"
    code = auction.read_text()
    # These are independent switches. Continue recording the simulated auction
    # even with uniform bidders so the play-only probe sees the complete history.
    play = "replies.as_ref().and_then(|r| r.belief.as_ref()).or(belief)"
    hook = "for (i, value, stands, weight) in result {"
    for old, new in [
        (
            "if let Some(belief) = &self.belief {",
            'if let Some(belief) = self.belief.as_ref().filter(|_| PROBE_MODE.with(|v| v.get() != "play")) {',
        ),
        (play, play + '.filter(|_| PROBE_MODE.with(|v| v.get() != "replies"))'),
        (hook, hook + '\n                println!("row {i} {value} {weight}");'),
    ]:
        if code.count(old) != 1:
            raise ValueError(f"Unknown frozen auction kernel at {old}")
        code = code.replace(old, new)
    auction.write_text(
        code
        + """
thread_local! {
    pub(crate) static PROBE_MODE: std::cell::Cell<&'static str> = const {std::cell::Cell::new("both")};
}
"""
    )
    # Record the exact integer sums alongside the frozen weighted sums.
    # This never substitutes a choice or consumes a random number.
    search = src / "search.rs"
    code = search.read_text()
    for old, new in [
        (
            "let limit = effort();",
            """let limit = effort();
        let shadow = crate::auction::PROBE_MODE.with(|v| v.get()=="neutral");
        let mut unit = [CardEstimate::default(); 13];
        let mut first_weight = None;""",
        ),
        (
            "let score = totals[i].record(pos, won, weight)?;",
            """let score = totals[i].record(pos, won, weight)?;
                if shadow {
                    assert_eq!(*first_weight.get_or_insert(weight), weight);
                    unit[i].record(pos, won, 1.)?;
                }""",
        ),
        (
            "        Ok(legal\n",
            """        if shadow {
            let best = |x: &[CardEstimate]| (0..legal.len() as usize)
                .min_by(|&a,&b| x[a].order(x[b])).unwrap();
            let a=best(&totals);
            let b=best(&unit);
            if a!=b {
                assert_eq!(unit[a].mean(),unit[b].mean());
                println!("tie {}",totals[a].mean()-totals[b].mean());
            }
        }
        Ok(legal
""",
        ),
    ]:
        if code.count(old) != 1:
            raise ValueError(f"Unknown frozen card kernel at {old}")
        code = code.replace(old, new)
    search.write_text(code)
    record = work / "steps"
    with record.open("w") as out:
        for board in boards:
            for g in board:
                print(
                    g["seed"],
                    *(",".join(map(str, row[:3])) for row in g["trace"]),
                    file=out,
                )
    env = dict(
        os.environ,
        AUDIT_LOG=str(record),
        PYO3_PYTHON=sys.executable,
        CARGO_BUILD_JOBS="1",
        CARGO_TARGET_DIR=str(work / "target"),
    )
    proc = subprocess.run(
        [
            "cargo",
            "test",
            "--locked",
            "--manifest-path",
            str(work / "rust/Cargo.toml"),
            "--lib",
            "--features",
            "rl",
            "--release",
            "audit_inference",
            "--",
            "--nocapture",
        ],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"Frozen probe failed. Last output\n{proc.stdout[-1000:]}")
    return proc.stdout


def analyse(boards, output):
    games = iter(g for board in boards for g in board)
    cal = defaultdict(lambda: defaultdict(list))
    dev = defaultdict(list)
    rows = []
    bids = {}
    ties = []
    neutral = None
    for line in output.splitlines():
        if line.startswith("neutral "):
            neutral = line
        elif line.startswith("tie "):
            ties.append(float(line.split()[1]))
        elif line.startswith("end "):
            _, seed, *rest = line.split(maxsplit=6)
            g = next(games)
            if (int(seed), list(map(float, rest[:4])), rest[4]) != (
                g["seed"],
                g["scores"],
                g["contract"],
            ):
                raise ValueError("Frozen replay differs from log")
        elif line.startswith("cal "):
            _, seed, _, phase, _, model, gain, ess = line.split()
            cal[phase, model][seed].append((float(gain), float(ess)))
        elif line.startswith("row "):
            _, i, x, w = line.split()
            rows.append((int(i), float(x), float(w)))
        elif line.startswith("bid "):
            _, seed, infer, choice, passed, opened, ess, visits = line.split()
            data = np.array(rows).reshape(128, 8, 3)
            rows = []
            # Frozen legal order for this prefix ends in open Miserie then Pass.
            if not np.all(data[:, :, 0] == np.arange(8)) or not np.all(
                data[:, :, 2] == data[:, 0:1, 2]
            ):
                raise ValueError("Incomplete paired sweep")
            points = data[:, [7, 6], 1]
            weights = data[:, 0, 2]
            if not np.allclose(
                np.average(points, axis=0, weights=weights),
                [float(passed), float(opened)],
            ):
                raise ValueError("Reconstructed Pass or open value differs")
            bids[seed, infer] = points, weights
            print("reconstruction", seed, infer, choice, passed, opened, ess, visits)
            if infer != "uniform":
                baseline = bids[seed, "uniform"][0]
                print("changed Pass/open payouts", np.sum(points != baseline, axis=0))
            if infer == "both":
                u = bids[seed, "uniform"][0]
                print(
                    "outer only",
                    np.average(u, axis=0, weights=weights),
                    "inner only",
                    points.mean(axis=0),
                    "min/max",
                    weights.min(),
                    weights.max(),
                )
        elif line.startswith("dev "):
            _, seed, stream, i, move, ev = line.split()
            if int(i) != len(dev[seed, stream]):
                raise ValueError("Wrong development order")
            dev[seed, stream].append((int(move), float(ev)))
    if next(games, None) is not None or len(bids) != 8 or len(dev) != 256:
        raise ValueError("Incomplete diagnostic output")
    if not neutral:
        raise ValueError("Missing controls")
    print(
        neutral,
        "tie changes",
        len(ties),
        "maximum artificial edge",
        max(ties, default=0),
    )
    for key, by_seed in cal.items():
        values = [np.mean(v, axis=0) for v in by_seed.values()]
        ess = [e for v in by_seed.values() for _, e in v]
        print(
            key,
            len(values),
            len(ess),
            "gain",
            estimate([float(v[0]) for v in values], fmean),
            "ESS",
            fmean(v[1] for v in values),
            min(ess),
            sum(e < 63.5 for e in ess),
        )
    seeds = sorted({seed for seed, _ in dev})
    if len(seeds) != 128 or any(len(v) != 4 for v in dev.values()):
        raise ValueError("Incomplete development pairs")
    # Millinats make the small marginal card effect visible.
    delta = [
        1000
        * fmean(v[0] - u[0] for v, u in zip(rows, cal["Play", "0"][seed], strict=True))
        for seed, rows in cal["Play", "2"].items()
    ]
    print("Extra card evidence in millinats", estimate(delta, fmean))
    print("Development modes 0 uniform, 1 bids, 2 plays, 3 both")
    for model, ref in [(1, 0), (2, 0), (3, 0), (3, 1), (3, 2)]:
        gains = [
            fmean(dev[s, t][model][1] - dev[s, t][ref][1] for t in ("83", "86"))
            for s in seeds
        ]
        print(
            "dev",
            model,
            ref,
            sum(v[model][0] != v[ref][0] for v in dev.values()),
            estimate(gains, fmean),
            sum(x > 0 for x in gains),
            sum(x < 0 for x in gains),
        )
    for model in range(4):
        print(
            "repeat changes",
            model,
            sum(dev[s, "83"][model][0] != dev[s, "86"][model][0] for s in seeds),
        )


def neutral_control(binary):
    """Four identical Pass factors and a forced lead carry no relative weight."""
    if digest(binary) != BINARY:
        raise ValueError("Wrong binary")
    spec = importlib.util.spec_from_file_location("_wiezen_core", binary)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    mismatches = Counter()
    n = 0
    for seed in range(87 << 56, (87 << 56) + 10000):
        view = native.position_case(seed, "forced_open")
        if not view:
            continue
        prefix, _, menu, phase, _, _, _ = view
        if phase != "play" or prefix != [52] * 4 or len(menu) != 1:
            raise ValueError("Expected the forced Troel or Troela lead")
        prefix, _, menu, _, _, _, obs = native.position_view(seed, prefix + menu)
        if len(menu) < 2:
            continue
        results = [
            native.position_search(
                seed, prefix, obs, mode, 1000, (stream << 56) + n, 12
            )
            for mode, stream in [("uniform", 88), ("inference", 88), ("uniform", 89)]
        ]
        for label, other in zip(("model", "resample"), results[1:], strict=True):
            for field in ("choice", "visits", "value"):
                delta = abs(results[0][field] - other[field])
                mismatches[label, field] += delta > 1e-8
        n += 1
        if n == 64:
            break
    if n != 64:
        raise ValueError("Incomplete neutral controls")
    print("Neutral controls", n, mismatches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument(
        "--binary",
        type=Path,
        help="Original API 11 shared library for fixed-work controls",
    )
    args = parser.parse_args()
    boards = load(args.directory)
    summaries(boards)
    if args.binary:
        neutral_control(args.binary)
    if args.probe:
        with tempfile.TemporaryDirectory() as tmp:
            analyse(boards, run_probe(boards, Path(tmp)))


if __name__ == "__main__":
    main()
