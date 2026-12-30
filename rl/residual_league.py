"""One low-priority offline learner. Rust owns every move and simulated table."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
from hybrid import learn, metrics, replay
from residual import Residual, frozen
from rotations import rotations
from safetensors.torch import load_file, save_file
from train import native, tensors

POOL = ("reference", "pass", "ask", "join", "raise")
TRAIN = 0xEBB0000000000000
TEST = {"reference": 0xEBB1000000000000, "ordered": 0xEBB2000000000000}


def mask(seats):
    return (1 << seats[0]) | (1 << seats[1])


def assignment(i):
    if i % 2 == 0:
        return 15, ["reference"] * 4
    j = i // 2
    seats = list(rotations(j // 4))[j % 4]
    return mask(seats), [POOL[(j + seat) % len(POOL)] for seat in range(4)]


def generate(net, start, counts):
    predict = frozen(net)
    fresh = [[], []]
    for i in range(start, start + 16):
        seats, styles = assignment(i)
        ((_, rows), _, _, _), actions = native.rl_pool(
            predict, TRAIN + i, seats, 4, True, styles, strong=True
        )
        fresh[i % 2].extend(rows)
        for p, values in enumerate(actions):
            key = "learner" if seats & (1 << p) else styles[p]
            counts[key] = [a + b for a, b in zip(counts[key], values, strict=True)]
    return [tensors(rows) for rows in fresh]


def summary(boards, seed):
    # Every row already averages the same four rotations for both networks.
    parent, current = np.asarray(boards, dtype=float).T
    diff = current - parent
    rng = np.random.default_rng(seed)
    draws = rng.choice(diff, (10000, len(diff))).mean(axis=1)
    return dict(
        deals=len(diff),
        parent=float(parent.mean()),
        current=float(current.mean()),
        change=float(diff.mean()),
        interval=np.quantile(draws, [0.025, 0.975]).tolist(),
        worst=float(diff.min()),
        better=int((diff > 0).sum()),
        worse=int((diff < 0).sum()),
    )


def assess(out, games, parent, net):
    models = [parent, frozen(net)]
    results = {}
    tmp = out / "pending.jsonl"
    with tmp.open("w") as log:
        for style, base in TEST.items():
            boards = []
            n = 6 if games == 64 else (24 if style == "reference" else 12)
            for i in range(n):
                seed = base + games + i
                score = [0.0, 0.0]
                for seats in rotations(i):
                    m = mask(seats)
                    for k, predict in enumerate(models):
                        ((contract, _), points, visits, sims), counts = native.rl_pool(
                            predict, seed, m, 4, False, [style] * 4, strong=True
                        )
                        score[k] += (points[seats[0]] + points[seats[1]]) / 8
                        print(
                            json.dumps(
                                [seed, m, k, contract, points, visits, sims, counts]
                            ),
                            file=log,
                        )
                boards.append(score)
                print("Evaluating", games, style, i + 1, "/", n, flush=True)
            results[style] = summary(boards, base + games)
    tmp.replace(out / f"matches-{games}.jsonl")
    return results


def atomic(path, write):
    tmp = path.with_suffix(".tmp")
    write(tmp)
    tmp.replace(path)


def run(archive, initial, out, until=None):
    torch.set_num_threads(1)
    torch.manual_seed(20261230)
    out.mkdir(exist_ok=True)
    identity = [
        hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (archive, initial, Path(native.__file__))
    ]
    state = out / "resume.pt"
    base = Residual()
    base.load_state_dict(load_file(initial))
    parent = frozen(base)
    net = Residual().to(memory_format=torch.channels_last)
    net.load_state_dict(base.state_dict())
    opt = torch.optim.AdamW(net.parameters(), lr=0.0003)
    games = 0
    counts = {style: [0] * 6 for style in (*POOL, "learner")}
    if state.exists():
        saved = torch.load(state, weights_only=True, map_location="cpu")
        if saved["identity"] != identity:
            raise ValueError("archive, parent or engine changed")
        net.load_state_dict(saved["net"])
        opt.load_state_dict(saved["opt"])
        torch.set_rng_state(saved["rng"])
        games, counts = saved["games"], saved["counts"]
    train, test = replay(archive)
    while True:
        report = out / f"panel-{games}.json"
        if (games == 64 or games % 512 == 0) and not report.exists():
            result = dict(
                games=games,
                held=metrics(net, test),
                counts=counts,
                identity=identity,
                rust_sweeps=[32, 8],
                neural_trials=[16, 4],
            )
            if games:
                result["matches"] = assess(out, games, parent, net)
            save_file(
                {k: v.contiguous() for k, v in net.state_dict().items()},
                out / f"model-{games}.safetensors",
            )
            atomic(report, lambda p: p.write_text(json.dumps(result, allow_nan=False)))
            print("Panel", games, result.get("matches", {}), flush=True)
        if until is not None and games >= until:
            return
        fresh = generate(net, games, counts)
        learn(net, opt, train, 12, fresh)
        games += 16
        progress = dict(games=games, counts=counts, examples=[len(t[0]) for t in fresh])
        save = dict(
            net=net.state_dict(),
            opt=opt.state_dict(),
            rng=torch.get_rng_state(),
            identity=identity,
            **progress,
        )
        atomic(state, lambda p: torch.save(save, p))
        atomic(out / "current.json", lambda p: p.write_text(json.dumps(progress)))
        print("Trained", games, "games", flush=True)


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:4]), int(sys.argv[4]) if len(sys.argv) > 4 else None)
