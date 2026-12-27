"""Follow a running curriculum experiment and continue it in fresh blocks."""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from progress import render, rows


def follow(run, dashboard, child=None):
    """Only hand off a completed training log with its exact final weights."""
    size = -1
    while True:
        log = run / "training.jsonl"
        if log.exists() and log.stat().st_size != size:
            size = log.stat().st_size
            config = json.loads((run / "settings.json").read_text())
            target = config["rounds"] * config["games"]
            last = next(reversed(list(rows(log))), None)
            done = last and last["games"] == target
            parent = Path(config["start"]).parent if config.get("start") else None
            page = render(run, watch=True, related=parent)
            tmp = dashboard.with_suffix(".tmp")
            tmp.write_text(page)
            tmp.replace(dashboard)
            if child or run.parent == dashboard.parent:
                tmp = run / "progress.tmp"
                tmp.write_text(render(run) if done else page)
                tmp.replace(run / "progress.html")
            if done:
                weights = run / f"{target:07d}.safetensors"
                if not weights.is_file():
                    raise FileNotFoundError(weights)
                return weights, config["previous_deals"] + target
        if child and child.poll() is not None:
            # The log may have changed between the size check and poll.
            if log.exists() and log.stat().st_size != size:
                continue
            raise RuntimeError(f"Training stopped early in {run}")
        time.sleep(10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reattach the dashboard to an existing training block after an upgrade",
    )
    args = parser.parse_args()
    if args.resume:
        if args.run.parent != args.output or not (args.run / "settings.json").is_file():
            parser.error(
                "--resume requires a training block inside the output directory"
            )
    else:
        args.output.mkdir(parents=True, exist_ok=False)
    dashboard = args.output / "index.html"
    weights, total = follow(args.run, dashboard)
    while True:
        if shutil.disk_usage(args.output).free < 5 * 1024**3:
            raise SystemExit("Paused between blocks with less than 5 GiB free")
        run = args.output / f"after-{total}"
        # Reserve a separate seed range from ordinary training and evaluations.
        command = [
            sys.executable,
            str(Path(__file__).with_name("train.py")),
            "--start",
            str(weights),
            "--output",
            str(run),
            "--seed",
            str((1 << 40) + total),
            "--curriculum",
            "--rounds",
            "2048",
            "--games",
            "64",
            "--simulations",
            "48",
            "--save-every",
            "64",
            "--lr",
            "0.001",
            "--bid-temperature",
            "0.5",
        ]
        print("Starting", run, "from", weights, flush=True)
        with subprocess.Popen(command, stdout=subprocess.DEVNULL) as child:
            weights, total = follow(run, dashboard, child)
            if child.wait():
                raise SystemExit(f"Training failed in {run}")


if __name__ == "__main__":
    main()
