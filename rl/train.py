"""Self-play, visit-policy distillation and seat-settlement regression."""

import argparse
import hashlib
import json
import random
import time
from collections import Counter
from itertools import permutations
from pathlib import Path

import torch
from checkpoints import checkpoint
from model import ACTIONS, FEATURES, Net, load
from safetensors.torch import save_file
from torch.nn import functional as F

from wiezen_core import _wiezen_core as native

JOIN = 54  # Stable Meegaan id in rust/src/table/game.rs


# The network has one output per level and suit. Pool suits only for display.
BID_NAMES = {
    52: "Pass",
    53: "Vraag",
    JOIN: "Meegaan",
    55: "Piccolo",
    **{i: f"Abondance {9 + (i - 56) // 4}" for i in range(56, 72)},
    72: "Miserie",
    73: "Miserie op tafel",
    **dict.fromkeys(range(74, 79), "Solo"),
    79: "Solo slim",
    80: "Vraag alleen",
    81: "Decline",
}


def auction_counts(batch):
    """Count sampled bids before overcalls and final declarers separately."""
    counts = Counter()
    for (contract, records), bids, settlements in batch:
        actions = {a for a, *_ in bids}
        if 53 in actions:
            counts["asked"] += 1
            # A Vraag can only follow opening passes. Every join option
            # after the first four turns belongs to an opening passer.
            offers = sum(JOIN in legal for _, legal, _, _ in records[4:])
            counts["return_offers"] += offers
            if offers and JOIN in actions:
                counts["return_joined"] += 1
                counts["return_points"] += int(next(b[3] for b in bids if b[0] == JOIN))
            if JOIN in actions:
                counts["joined"] += 1
                if contract != "Vraag + meegaan":
                    counts["joined_overbid"] += 1
            elif 81 in actions:
                counts["declined"] += 1
            elif 80 not in actions:
                counts["overbid"] += 1
        if 53 in actions and any(JOIN in legal for _, legal, _, _ in records):
            counts["join_possible"] += 1
        key = "Meegaan" if contract == "Vraag + meegaan" else contract
        standing = []
        for action, best, visits, points in bids:
            counts[BID_NAMES[best] + "_favored"] += 1
            if action == 52:
                continue
            group = BID_NAMES[action]
            counts[group] += 1
            counts[group + "_top"] += action == best
            counts[group + "_one"] += visits == 1
            counts[group + "_pass_top"] += best == 52
            if group == key:
                standing.append((action == best, points))

        # Troel and Troela have no voluntary bid. Use the final spec for totals.
        for points in settlements:
            counts[key + "_played"] += 1
            counts[key + "_won"] += points > 0
            counts[key + "_points"] += int(points)

        # Only the last same-level trump raise survives. For independent
        # contracts each matched bid survives, with that bidder's own points.
        if key.startswith("Abondance "):
            standing = standing[-1:]
        for preferred, points in standing:
            prefix = key + ("_preferred" if preferred else "_exploratory")
            counts[prefix + "_played"] += 1
            counts[prefix + "_won"] += points > 0
            counts[prefix + "_points"] += int(points)
    return counts


def bid_visits(records, trials, bid_temperature=0.5):
    """Count each legal level once per decision, including unvisited options."""
    counts = Counter()
    for _, legal, pi, _ in records:
        if 52 not in legal:
            continue
        total = sum(p * p for p in pi) if bid_temperature == 0.5 else 1.0
        available = set()
        for action, p in zip(legal, pi, strict=True):
            label = BID_NAMES[action]
            available.add(label)
            counts[label + "_visits"] += round(trials * p)
            # Apply temperature before grouping by level, just like Rust.
            counts[label + "_expected"] += (
                p * p / total if bid_temperature == 0.5 else p
            )
        counts.update(available)
    return counts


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


def suit_indices(order):
    """Gather indices for Game::features and bid_id. Hearts is fixed for Troela."""
    suits = (0, *order)
    cards = [13 * s + rank for s in suits for rank in range(13)]
    actions = list(range(ACTIONS))
    actions[:52] = cards
    for start in (56, 60, 64, 68, 74):  # Abondance 9–12 and Solo
        actions[start : start + 4] = [start + s for s in suits]
    features = list(range(FEATURES))
    for start in range(0, 676, 52):  # hand, played, public, trick, turned card
        features[start : start + 52] = [start + c for c in cards]
    for start in (*range(732, 748, 4), 957, 970):  # voids, trump, lead
        features[start : start + 4] = [start + s for s in suits]
    for start in range(748, 888, 28):  # bid history by seat and current contract
        features[start : start + 28] = [start + a - 52 for a in actions[52:80]]
    features[988:] = [988 + 9 * s + n for s in suits for n in range(9)]
    return torch.tensor(features), torch.tensor(actions)


def permute_batch(batch, indices):
    x, mask, pi, returns = batch
    features, actions = indices
    return (
        x.index_select(1, features),
        mask.index_select(1, actions),
        pi.index_select(1, actions),
        returns,
    )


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


class Curriculum:
    """Uniform restarts from a rolling archive, independent of replay sampling."""

    def __init__(self, seed):
        self.rng = random.Random(seed ^ 0xC011EC7)
        self.archive = []

    def starts(self, games):
        # Approximately 85/10/5 ordinary, post-bid and open-auction starts.
        new = [self.rng.getrandbits(64) for _ in range(max(1, round(2 * games / 17)))]
        old = self.rng.sample(
            self.archive, min(len(self.archive), max(1, round(games / 17)))
        )
        self.archive.extend(new)
        del self.archive[:-2048]
        return [(s, False) for s in new] + [(s, True) for s in old]

    def practice(self, weights, args):
        starts = self.starts(args.games)
        results = native.rl_practice(
            weights,
            self.rng.getrandbits(64),
            starts,
            args.simulations,
            args.bid_temperature,
            args.active_bids,
            paired_trumps=True,
        )
        records = []
        counts = Counter()
        for (_, revisit), (name, _, points, examples) in zip(
            starts, results[: len(starts)], strict=True
        ):
            records.extend(examples)
            if revisit:
                counts["revisits"] += 1
                counts[name + "_revisits"] += 1
                _, legal, pi, _ = examples[0]
                counts[name + "_visits"] += sum(
                    round(8 * args.simulations * p)
                    for a, p in zip(legal, pi, strict=True)
                    if BID_NAMES[a] == name
                )
            else:
                counts["starts"] += 1
                counts[name + "_played"] += 1
                counts[name + "_won"] += points > 0
                counts[name + "_points"] += round(points)
        for name, _, points, examples in results[len(starts) :]:
            records.extend(examples)
            counts["trump_pairs"] += 1
            counts["alternate_wins"] += points > 0
        counts["examples"] = len(records)
        return records, counts


def train(args):
    if getattr(native, "AUCTION_RULES", None) != "clockwise_reopen_v1":
        raise SystemExit("Rebuild the RL wheel for clockwise bidding after every raise")
    if getattr(native, "RL_SEARCH", None) != "observer_puct_v1" or not hasattr(
        native, "rl_training_outcomes"
    ):
        raise SystemExit("Rebuild the RL wheel for self-play auction diagnostics")
    if args.curriculum and not hasattr(native, "rl_practice"):
        raise SystemExit("Rebuild the RL wheel for curriculum starts")
    previous = 0
    if args.start:
        args.start = checkpoint(args.start)
        settings = args.start.parent / "settings.json"
        if settings.exists() and args.start.stem.isdecimal():
            parent = json.loads(settings.read_text())
            if parent.get("search") != native.RL_SEARCH:
                raise ValueError("Start from a compatible search run")
            previous = parent.get("previous_deals", 0) + int(args.start.stem)
            if args.seed is None:
                args.seed = parent["seed"] + int(args.start.stem)
    if args.seed is None:
        args.seed = 314159
    if args.seed < 0 or args.seed + args.rounds * args.games > 2**64:
        raise ValueError("Expected unsigned 64-bit deal seeds")
    torch.manual_seed(args.seed)
    torch.set_num_threads(1)
    rng = random.Random(args.seed)
    # Independent stream keeps deal selection and minibatches reproducible.
    suit_rng = random.Random(args.seed ^ 0x5A17)
    mappings = [suit_indices(order) for order in permutations((1, 2, 3))]
    curriculum = Curriculum(args.seed) if args.curriculum else None
    if args.start:
        net = load(args.start)
        if args.width is not None:
            net = net.widen(args.width)
    else:
        net = Net(args.width or 64)
    net.train().to(args.device)
    optimizer = torch.optim.AdamW(net.parameters(), lr=args.lr)
    memory = None
    size = cursor = 0
    args.output.mkdir(parents=True, exist_ok=False)
    config = dict(
        vars(args),
        previous_deals=previous,
        paired_trumps=args.curriculum,
        self_play="latest_batch",
        parameters=sum(p.numel() for p in net.parameters()),
        torch=torch.__version__,
        search=native.RL_SEARCH,
        auction_rules=native.AUCTION_RULES,
        native_sha256=hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest(),
    )
    config["width"] = net.hidden.out_features
    (args.output / "settings.json").write_text(
        json.dumps(config, default=str, indent=2)
    )
    print(config, flush=True)

    def save(n):
        path = args.output / f"{n:07d}.safetensors"
        tmp = path.with_suffix(".tmp")
        save_file(net.state_dict(), str(tmp))
        tmp.replace(path)

    save(0)
    count = 0
    start = time.monotonic()
    with (args.output / "training.jsonl").open("x") as stream:
        for i in range(args.rounds):
            tick = time.monotonic()
            # Publish the current network to all seats for this batch.
            # Saving to disk is independent of updating self-play weights.
            weights = net.export()
            episodes = native.rl_training_outcomes(
                weights,
                args.seed + count,
                args.games,
                args.simulations,
                active_bids=args.active_bids,
                bid_temperature=args.bid_temperature,
            )
            practice, stats = (
                curriculum.practice(weights, args) if curriculum else ([], None)
            )
            generated = time.monotonic()
            games = [game for game, _, _ in episodes]
            records = [row for _, rows in games for row in rows]
            count += len(games)
            if not records:
                raise RuntimeError("No trainable decisions")
            # Encode each example once. Store only recent rows in a CPU ring.
            if practice and len(practice) >= args.replay:
                raise ValueError(
                    "Increase replay capacity to keep ordinary examples alongside practice"
                )
            fresh = tensors((records + practice)[-args.replay :])
            if memory is None:
                memory = [t.new_empty((args.replay, *t.shape[1:])) for t in fresh]
            indices = (torch.arange(len(fresh[0])) + cursor) % args.replay
            for buffer, values in zip(memory, fresh, strict=True):
                buffer[indices] = values
            cursor = (cursor + len(indices)) % args.replay
            size = min(args.replay, size + len(indices))
            losses = []
            for _ in range(args.steps):
                batch = torch.tensor(rng.sample(range(size), min(size, args.batch)))
                examples = [t[batch] for t in memory]
                if args.suit_augmentation:
                    examples = permute_batch(examples, suit_rng.choice(mappings))
                losses.append(
                    update(net, optimizer, [t.to(args.device) for t in examples])
                )
            # Keep crash recovery independent from 100k strength checkpoints.
            total = previous + count
            milestone = total // 100_000 != (total - len(games)) // 100_000
            if milestone or (i + 1) % args.save_every == 0 or i + 1 == args.rounds:
                save(count)
            report = dict(
                games=count,
                trained_deals=previous + count,
                self_play_step=i * args.steps,
                updates=(i + 1) * args.steps,
                seconds=round(time.monotonic() - start, 3),
                simulation_s=round(generated - tick, 3),
                decisions=len(records),
                join_available=sum(JOIN in legal for _, legal, _, _ in records),
                join_visited=sum(
                    JOIN in legal and pi[legal.index(JOIN)] > 0
                    for _, legal, pi, _ in records
                ),
                contracts=Counter(k for k, _ in games),
                auction=auction_counts(episodes),
                bid_visits=bid_visits(
                    records, 4 * args.simulations, args.bid_temperature
                ),
                policy_loss=sum(p for p, _ in losses) / len(losses),
                value_loss=sum(v for _, v in losses) / len(losses),
            )
            if stats is not None:
                report["practice"] = stats
            line = json.dumps(report)
            print(line, file=stream, flush=True)
            print(line, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--start",
        type=Path,
        help="Weights file or run directory (latest checkpoint). Fresh optimizer and replay.",
    )
    parser.add_argument(
        "--suit-augmentation",
        action=argparse.BooleanOptionalAction,
        help="Randomly rename non-heart suits in replay (default on for curriculum runs)",
    )
    parser.add_argument(
        "--active-bids",
        action="store_true",
        help="Experiment with splitting auction exploration between noise and learned legal bids besides Pass",
    )
    parser.add_argument(
        "--bid-temperature",
        type=float,
        choices=(0.5, 1.0),
        default=0.5,
        help="Sample auction choices by squared visits (0.5) or raw visits (1).",
    )
    parser.add_argument(
        "--curriculum",
        action="store_true",
        help="Add contract starts and revisit their auctions from a rolling archive",
    )
    parser.add_argument("--device", default="cpu", choices=("cpu", "cuda", "mps"))
    parser.add_argument("--lr", type=float, default=0.003)
    parser.add_argument(
        "--seed",
        type=int,
        help="Defaults to the next unused deal after the start checkpoint",
    )
    parser.add_argument(
        "--width",
        type=int,
        help="Hidden units. Defaults to 64 or the starting model's width. May widen a checkpoint.",
    )
    for name, default in dict(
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
    if args.suit_augmentation is None:
        args.suit_augmentation = args.curriculum
    if (
        args.lr <= 0
        or any(v < 1 for k, v in vars(args).items() if type(v) is int and k != "seed")
        or (args.width is not None and args.width > 512)
    ):
        parser.error("Use positive settings and a hidden width at most 512")
    train(args)


if __name__ == "__main__":
    main()
