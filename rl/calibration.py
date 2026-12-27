"""Small frozen opening-value check on original and alternate trumps."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean

import torch
from checkpoints import checkpoint
from model import load

from wiezen_core import _wiezen_core as native


def diagnostics(model, count=256):
    weights = model.export()
    starts = [(i, False) for i in range(1200, 1200 + count)]
    results = native.rl_practice(
        weights, 12099442, starts, 48, 0.5, False, paired_trumps=True
    )
    suited = [
        r for r in results[:count] if r[0] == "Solo" or r[0].startswith("Abondance ")
    ]
    data = defaultdict(list)
    for original, alternate in zip(suited, results[count:], strict=True):
        if original[0] != alternate[0]:
            raise ValueError("Mismatched contracts")
        for variant, row in (("original", original), ("alternate", alternate)):
            name, _, actual, examples = row
            x, legal, *_ = examples[0]
            value = 30 * native.rl_predict(weights, x, legal)[1]
            data[f"{name} {variant}"].append((value, actual))
    return {k: summarize(v) for k, v in sorted(data.items())}


def summarize(pairs):
    return dict(
        starts=len(pairs),
        wins=sum(s > 0 for _, s in pairs),
        missed=sum(v <= 0 < s for v, s in pairs),
        false_positive=sum(s < 0 < v for v, s in pairs),
        predicted=round(fmean(v for v, _ in pairs), 3),
        realized=round(fmean(s for _, s in pairs), 3),
        mae=round(fmean(abs(v - s) for v, s in pairs), 3),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    with args.output.open("x") as stream:
        for path in map(checkpoint, args.models):
            report = diagnostics(load(path))
            print(
                json.dumps(dict(model=str(path), report=report)),
                file=stream,
                flush=True,
            )
            print(path, flush=True)
            for k, v in report.items():
                print(k, v, flush=True)


if __name__ == "__main__":
    main()
