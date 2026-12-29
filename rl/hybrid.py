"""Offline scaled residual pilot. Pass a synthetic replay file and a new directory."""

import json
import sys
import time
from itertools import permutations
from pathlib import Path

import torch
from residual import Residual, frozen
from rotations import rotations
from safetensors.torch import save_file
from train import native, permute_batch, suit_indices, tensors, update


def replay(path):
    data = [[], []]
    seen = set()
    for i, line in enumerate(path.read_text().splitlines()):
        seed, *rest = map(int, line.split())
        if i % 4 == 0:
            assert seed not in seen
            seen.add(seed)
            board = seed
        assert seed == board
        _, rows = native.rl_replay(seed, rest[4:], rest[:4])
        data[i >= 306 * 4].extend(rows)
    assert len(seen) == 408 and i == 1631
    return tuple(map(tensors, data))


@torch.no_grad()
def metrics(net, test):
    net.eval()
    x, mask, pi, returns = test
    logits, values = (
        torch.cat(t)
        for t in zip(*(net(a, b) for a, b in zip(x.split(256), mask.split(256))))
    )
    ce = -(pi * logits.log_softmax(1).masked_fill(~mask, 0)).sum(1)
    mae = (returns - values).abs() * 30
    return {
        k: [int(m.sum()), ce[m].mean().item(), mae[m].mean().item()]
        for k, m in [
            ("bid", mask[:, 52]),
            ("join", mask[:, 54]),
            ("card", mask[:, :52].any(1) & ~mask[:, 82]),
        ]
        if m.any()
    }


def sample(data, size):
    # Balance nontrivial auction decisions and the much longer play phase.
    bids = data[1][:, 52].nonzero().flatten()
    idx = torch.randint(len(data[0]), (size,))
    if len(bids):
        idx[: size // 4] = bids[torch.randint(len(bids), (size // 4,))]
    return [v[idx] for v in data]


def learn(net, opt, train, n, new=None, log=None):
    indices = [suit_indices(p) for p in permutations([1, 2, 3])]
    net.train()
    for i in range(n):
        batch = sample(train, 128 if new is None else 64)
        if new is not None:
            batch = [torch.cat([a, b]) for a, b in zip(batch, sample(new[0], 32))]
            batch = [torch.cat([a, b]) for a, b in zip(batch, sample(new[1], 32))]
        losses = update(net, opt, permute_batch(batch, indices[i % 6]))
        if log and (i + 1) % 100 == 0:
            log("replay", steps=i + 1, loss=losses)


def pilot(path, out):
    torch.manual_seed(20261230)
    torch.set_num_threads(1)
    out.mkdir()
    start = time.monotonic()

    def log(stage, **data):
        record = dict(stage=stage, seconds=round(time.monotonic() - start, 2), **data)
        with (out / "progress.jsonl").open("a") as f:
            print(json.dumps(record, allow_nan=False), file=f)
        print(record, flush=True)

    train, test = replay(path)
    net = Residual().to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.002)
    log(
        "replayed",
        train=len(train[0]),
        test=len(test[0]),
        parameters=sum(p.numel() for p in net.parameters()),
    )

    def save(name):
        save_file(
            {k: v.contiguous() for k, v in net.state_dict().items()},
            out / (name + ".safetensors"),
        )
        log(name, held=metrics(net, test))

    learn(net, opt, train, 600, log=log)
    save("imitation")
    opt.param_groups[0]["lr"] = 0.0003
    for generation in range(4):
        predict = frozen(net)
        fresh = [[], []]
        visits = sims = 0
        for i in range(16):
            mode = i % 2
            mask = 15 if not mode else (3, 6, 12, 9)[(i // 2) % 4]
            (_, rows), _, v, s = native.rl_hybrid(
                predict, 0xEB94000000000000 + 16 * generation + i, mask, 4, True
            )
            fresh[mode].extend(rows)
            visits += v
            sims += s
        log(
            "generation",
            index=generation,
            examples=list(map(len, fresh)),
            engine_visits=visits,
            simulations=sims,
        )
        learn(net, opt, train, 12, list(map(tensors, fresh)))
    save("hybrid")


def evaluate(out, boards):
    """Match both frozen checkpoints against Rust A. Keep all four rotations."""
    predictors = []
    for name in ["imitation", "hybrid"]:
        from safetensors.torch import load_file

        net = Residual()
        net.load_state_dict(load_file(out / (name + ".safetensors")))
        predictors.append(frozen(net))
    with (out / "matches.jsonl").open("x") as f:
        for i in range(boards):
            for seats in rotations(i):
                mask = (1 << seats[0]) | (1 << seats[1])
                for j, p in enumerate(predictors):
                    (contract, _), points, v, s = native.rl_hybrid(
                        p, 0xEB95000000000000 + i, mask, 4, False
                    )
                    print(
                        json.dumps([i, mask, j, contract, points, v, s]),
                        file=f,
                        flush=True,
                    )
            print("board", i + 1, flush=True)


if __name__ == "__main__":
    torch.set_num_threads(1)
    if sys.argv[1] == "match":
        evaluate(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        pilot(Path(sys.argv[1]), Path(sys.argv[2]))
