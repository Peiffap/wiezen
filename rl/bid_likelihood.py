"""Batched frozen inference only. Rust supplies hypothetical actor observations."""

import sys

import torch
from residual import Residual
from safetensors.torch import load_file
from train import tensors


@torch.inference_mode()
def run(path):
    torch.set_num_threads(1)
    net = Residual()
    net.load_state_dict(load_file(path))
    net.eval()
    for header in sys.stdin:
        rows, chosen = [], []
        for _ in range(int(header)):
            a, n, *ids = map(int, input().split())
            menu = ids[:n]
            assert a in menu
            chosen.append(a)
            rows.append((ids[n:], menu, [0.0] * n, 0.0))
        x, mask, _, _ = tensors(rows)
        logits, _ = net(x, mask)
        p = logits.softmax(1)[range(len(rows)), chosen]
        if not (torch.isfinite(p).all() and (p > 0).all()):
            raise ValueError("Invalid observed bid probability")
        print(*p.tolist(), flush=True)


if __name__ == "__main__":
    run(sys.argv[1])
