"""Self-play, visit-policy distillation and seat-settlement regression."""

import argparse
import json
import random
import time
from collections import Counter, deque
from pathlib import Path

import torch
from model import ACTIONS, FEATURES, Net, load
from safetensors.torch import save_file
from torch.nn import functional as F

from wiezen_core import _wiezen_core as native

JOIN = 54  # Stable Meegaan id in rust/src/rl/game.rs


def tensors(records):
    x = torch.zeros(len(records), FEATURES)
    mask = torch.zeros(len(records), ACTIONS, dtype=torch.bool)
    pi = torch.zeros_like(mask, dtype=torch.float)
    value = torch.empty(len(records))
    for i, (features, actions, visits, score) in enumerate(records):
        x[i, features] = 1
        mask[i, actions] = True
        pi[i, actions] = torch.tensor(visits)
        value[i] = score
    return x, mask, pi, value


def update(net, optimizer, batch):
    x, mask, pi, returns = batch
    logits, value = net(x, mask)
    # Avoid 0 * -inf for illegal actions.
    logp = F.log_softmax(logits, dim=-1).masked_fill(~mask, 0)
    policy_loss = -(pi * logp).sum(dim=-1).mean()
    value_loss = F.mse_loss(value, returns)
    loss = policy_loss + value_loss
    optimizer.zero_grad(set_to_none=True)
    loss.backward()
    torch.nn.utils.clip_grad_norm_(net.parameters(), 2.0, error_if_nonfinite=True)
    optimizer.step()
    return policy_loss.item(), value_loss.item()


def train(args):
    if getattr(native, "RL_SEARCH", None) != "observer_puct_v1":
        raise SystemExit("Rebuild the RL wheel for neural leaf evaluation")
    torch.manual_seed(args.seed)
    torch.set_num_threads(1)
    rng = random.Random(args.seed)
    net = load(args.start) if args.start else Net(args.width)
    net.train().to(args.device)
    optimizer = torch.optim.AdamW(net.parameters(), lr=args.lr)
    memory = deque(maxlen=args.replay)
    args.output.mkdir(parents=True, exist_ok=False)
    config = dict(
        vars(args),
        parameters=sum(p.numel() for p in net.parameters()),
        torch=torch.__version__,
        search=native.RL_SEARCH,
    )
    (args.output / "settings.json").write_text(
        json.dumps(config, default=str, indent=2)
    )
    print(config, flush=True)

    def save(n):
        save_file(net.state_dict(), str(args.output / f"{n:07d}.safetensors"))

    save(0)
    count = 0
    start = time.monotonic()
    with (args.output / "training.jsonl").open("x") as stream:
        for i in range(args.rounds):
            tick = time.monotonic()
            games = native.rl_self_play(
                net.export(), args.seed + count, args.games, args.simulations
            )
            generated = time.monotonic()
            records = [row for _, rows in games for row in rows]
            memory.extend(records)
            count += len(games)
            if not memory:
                raise RuntimeError("No trainable decisions")
            pool = list(memory)
            losses = []
            for _ in range(args.steps):
                batch = rng.sample(pool, min(len(pool), args.batch))
                losses.append(
                    update(net, optimizer, [t.to(args.device) for t in tensors(batch)])
                )
            if (i + 1) % args.save_every == 0 or i + 1 == args.rounds:
                save(count)
            report = dict(
                games=count,
                seconds=round(time.monotonic() - start, 3),
                simulation_s=round(generated - tick, 3),
                decisions=len(records),
                join_available=sum(JOIN in legal for _, legal, _, _ in records),
                join_visited=sum(
                    JOIN in legal and pi[legal.index(JOIN)] > 0
                    for _, legal, pi, _ in records
                ),
                contracts=Counter(k for k, _ in games),
                policy_loss=sum(p for p, _ in losses) / len(losses),
                value_loss=sum(v for _, v in losses) / len(losses),
            )
            line = json.dumps(report)
            print(line, file=stream, flush=True)
            print(line, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--start",
        type=Path,
        help="Warm start weights with a fresh optimizer and replay pool",
    )
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda", "mps"))
    parser.add_argument("--lr", type=float, default=0.003)
    parser.add_argument("--seed", type=int, default=314159)
    for name, default in dict(
        width=64,
        rounds=16,
        games=64,
        simulations=24,
        replay=32768,
        batch=256,
        steps=16,
        save_every=4,
    ).items():
        parser.add_argument("--" + name.replace("_", "-"), type=int, default=default)
    args = parser.parse_args()
    if (
        args.seed < 0
        or args.lr <= 0
        or any(
            v < 1 for k, v in vars(args).items() if isinstance(v, int) and k != "seed"
        )
        or args.width > 512
    ):
        parser.error("Use positive settings and a hidden width at most 512")
    train(args)


if __name__ == "__main__":
    main()
