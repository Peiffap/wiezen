"""Check native scalar and batch rollouts, then report batch throughput."""

import argparse
import random
import time

import strategy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deals", type=int, default=256)
    count = parser.parse_args().deals
    if count < 1:
        parser.error("--deals must be positive")
    core = strategy.require_native()
    rng = random.Random(20261227)
    deals = []
    for _ in range(count):
        cards = strategy.DECK[:]
        rng.shuffle(cards)
        deals.append({p: cards[p * 13 : (p + 1) * 13] for p in range(4)})
    contract = "Vraag + meegaan"
    scalar = [
        strategy.rollout(deal, 0, "H", declarer=0, partner=2, contract=contract)
        for deal in deals
    ]
    started = time.perf_counter()
    batch = core.rollouts_batch_fast(
        deals, [0] * count, ["H"] * count, [0] * count, [2] * count, [contract] * count
    )
    seconds = time.perf_counter() - started
    if batch != scalar or any(len(won) != 4 or sum(won) != 13 for won in batch):
        raise SystemExit("Native scalar and batch rollouts disagree or lost tricks")
    print(
        f"Rust + Rayon · {count} deals in {seconds:.3f}s ({count / seconds:.1f} deals/s)"
    )


if __name__ == "__main__":
    main()
