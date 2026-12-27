"""Compare Python reference and native Rust simulation throughput.

Run after `uv sync` has built `wiezen_core._wiezen_core`:
    uv run python -m experiments.bench_engine --deals 256
The script checks exact trick-total parity before reporting speedup.
"""

from __future__ import annotations

import argparse
import random
import time

import strategy
from wiezen_core import _wiezen_core


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--deals", type=int, default=256)
    args = parser.parse_args()
    if _wiezen_core is None:
        raise SystemExit("Rust extension is not built. Run `uv sync` first.")
    count = max(1, args.deals)
    rng = random.Random(20261227)
    deck = strategy.DECK[:]
    deals = []
    for _ in range(count):
        cards = deck[:]
        rng.shuffle(cards)
        deals.append({p: set(cards[p * 13 : (p + 1) * 13]) for p in range(4)})

    scenario = dict(
        first_leader=0, trump="H", declarer=0, partner=2, contract="Vraag + meegaan"
    )
    original_core = strategy._rust_core
    try:
        strategy._rust_core = None
        started = time.perf_counter()
        python_results = [
            strategy.rollout(
                deal,
                scenario["first_leader"],
                scenario["trump"],
                declarer=scenario["declarer"],
                partner=scenario["partner"],
                contract=scenario["contract"],
            )
            for deal in deals
        ]
        python_seconds = time.perf_counter() - started
    finally:
        strategy._rust_core = original_core

    started = time.perf_counter()
    rust_results = _wiezen_core.rollouts_batch_fast(
        [{p: sorted(cards) for p, cards in deal.items()} for deal in deals],
        [scenario["first_leader"]] * count,
        [scenario["trump"]] * count,
        [scenario["declarer"]] * count,
        [scenario["partner"]] * count,
        [scenario["contract"]] * count,
    )
    rust_seconds = time.perf_counter() - started
    if python_results != rust_results:
        mismatches = [
            (i, python_results[i], rust_results[i])
            for i in range(count)
            if python_results[i] != rust_results[i]
        ]
        raise SystemExit(
            f"Python/Rust parity failed for {len(mismatches)} deals; first: {mismatches[0]}"
        )

    print(f"Deals: {count}")
    print(
        f"Python reference: {python_seconds:.3f}s ({count / python_seconds:.1f} deals/s)"
    )
    print(f"Rust + Rayon:     {rust_seconds:.3f}s ({count / rust_seconds:.1f} deals/s)")
    print(f"Speedup:          {python_seconds / rust_seconds:.2f}x")


if __name__ == "__main__":
    main()
