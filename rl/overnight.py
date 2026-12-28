"""Log milestone diagnostics and private-view rechecks separately from rated boards."""

import argparse
import json
import time
from collections import Counter
from datetime import datetime
from itertools import combinations
from pathlib import Path
from statistics import fmean

import torch
from evaluate import elo_delta, estimate, interval
from match_dashboard import completed, forecasts, net
from model import load
from player_names import player_name
from progress import rows
from train import BID_NAMES, JOIN, auction_counts, native, tensors

RULES = "clockwise_reopen_v1"
BOARDS = 102
BLOCK = 12


def milestones(factory):
    for settings in factory.glob("after-*/settings.json"):
        if not settings.stat().st_size:
            continue
        config = json.loads(settings.read_text())
        if config.get("auction_rules") != RULES:
            continue
        for path in settings.parent.glob("*.safetensors"):
            n = int(path.stem)
            total = config["previous_deals"] + n
            if n and total // 100000 != (total - config["games"]) // 100000:
                yield total, path, config.get("suit_augmentation", False)


def returning_joins(model, batch):
    """Separate reopening opportunities, learned policy, search and action choice."""
    # The only legal prefix before asking is a sequence of opening passes.
    asks = Counter(
        i + 1 for _, bids, _ in batch for i, b in enumerate(bids) if b[0] == 53
    )
    data = {"asks_by_turn": [asks[i] for i in range(1, 5)]}
    records = [r for (_, rs), _, _ in batch for r in rs[4:] if JOIN in r[1]]
    if records:
        x, mask, pi, _ = tensors(records)
        logits, _ = model(x, mask)
        data.update(
            join_prior=float(logits.softmax(dim=1)[:, JOIN].mean()),
            join_search=float(pi[:, JOIN].mean()),
            join_visited=int(pi[:, JOIN].count_nonzero()),
        )
    return data


@torch.no_grad()
def diagnose(total, path, augmented):
    model = load(path)
    seed = (1 << 56) + total
    batch = native.rl_training_outcomes(
        model.export(), seed, 256, 48, bid_temperature=0.5
    )
    counts = auction_counts(batch)
    report = dict(
        deals=total,
        model=str(path),
        augmented=augmented,
        seed=seed,
        contracts=Counter(game[0] for game, _, _ in batch),
        offers=counts["return_offers"],
        joins=counts["return_joined"],
        **returning_joins(model, batch),
    )
    for stage, phase in (("auction", 928), ("play", 931)):
        records = [r for (_, records), _, _ in batch for r in records if phase in r[0]]
        if records:
            x, legal, _, target = tensors(records)
            value = model(x, legal)[1]
            report[stage] = round(float((value - target).abs().mean() * 30), 3)
    return report


def name(action):
    suits = "♥♣♦♠"
    if action < 52:
        return "23456789TJQKA"[action % 13] + suits[action // 13]
    if 56 <= action < 72:
        return BID_NAMES[action] + " " + suits[(action - 56) % 4]
    if 74 <= action <= 78:
        return "Solo " + (suits + "N")[action - 74]
    return "Keep" if action == 82 else BID_NAMES[action]


def contrast(boards, stage):
    """First disagreement across policies on exactly the same deal and public prefix."""
    fallback = None
    for board in boards:
        for a, b in combinations(board, 2):
            prefix = []
            for x, y in zip(a["trace"], b["trace"], strict=False):
                seat, action, legal = x[:3]
                if (seat, legal) != (y[0], y[2]):
                    raise ValueError("Inconsistent observations on identical histories")
                # Only phase-aware traces distinguish play from requests explicitly.
                card = (
                    x[6] == "play" if len(x) == 8 else action < 52 and 72 not in prefix
                )
                relevant = (stage == "auction" and 52 <= action <= 81) or (
                    stage == "play" and card
                )
                if relevant and legal > 1 and (a["mask"] ^ b["mask"]) & (1 << seat):
                    pair = [(a, x), (b, y)]
                    if not a["mask"] & (1 << seat):
                        pair.reverse()
                    item = dict(
                        seed=a["seed"],
                        stage=stage,
                        prefix=prefix.copy(),
                        seat=seat,
                        rotations=[g["rotation"] for g, _ in pair],
                        actions=[r[1] for _, r in pair],
                        estimates=[r[5] for _, r in pair],
                        actual=[g["scores"][seat] for g, _ in pair],
                    )
                    if action != y[1]:
                        return item
                    fallback = fallback or item
                if action != y[1]:
                    break
                prefix.append(action)
    return fallback


def recheck(item):
    clock = 60000 if item["stage"] == "auction" else 10000
    seed = item["seed"] ^ (len(item["prefix"]) << 40) ^ (1 << 60)
    seat, action, value = native.rl_recheck(item["seed"], item["prefix"], clock, seed)
    if seat != item["seat"]:
        raise ValueError("Replayed seat mismatch")
    return dict(item, clock=clock, search_seed=seed, deep=action, value=value)


def observed(games, candidate):
    bids, plays = [], []
    for g in games:
        for p, a, k, _, visits, _, *extra in g["trace"]:
            if k < 2 or bool(g["mask"] & (1 << p)) != candidate:
                continue
            if 52 <= a <= 81:
                bids.append((a, visits))
            elif extra[0] == "play" if extra else a < 52 and g["contract"] != "Miserie":
                plays.append(visits)
    stats = []
    if bids:
        stats.append(
            f"{sum(a == 52 for a, _ in bids)}/{len(bids)} passes, {fmean(n for _, n in bids):,.0f} visits/bid"
        )
    if plays:
        stats.append(f"{fmean(plays):,.0f} visits/card")
    return ", ".join(stats) or "No decisions"


def verdict(delta):
    if len(delta) != BOARDS:
        return "In progress"
    if sum(d != 0 for d in delta) < 30:
        return "Too few decisive boards"
    bounds = [interval(delta, stat) for stat in (fmean, elo_delta)]
    if all(b and b[0] > 0 for b in bounds):
        return "Confirm on fresh boards"
    return "Keep reference"


def report(root, matches, reviews, diagnostics):
    lines = [
        "# Wiezen overnight log",
        datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z"),
        "[Anchored ratings](index.html) · [Training](../az-factory/index.html)",
        "Only clockwise reopening games enter this pool. Each board rotates all four seats. Brackets give 95% bootstrap intervals over whole boards. Early estimates are provisional. A positive lower bound for both measures at 102 boards and ≥30 decisive boards qualifies for independent confirmation.",
        "## Experiment notes",
    ]
    notes = root / "notes.md"
    if notes.exists():
        lines.append(notes.read_text())
    for directory, boards in matches.items():
        lines.append(
            f"## [{directory.name}]({directory.name}/index.html) · {len(boards)}/{BOARDS} boards"
        )
        if not boards:
            continue
        games = [g for board in boards for g in board]
        first = games[0]
        delta = [sum(map(net, b)) / 4 for b in boards]
        revision = directory / "revision"
        lines.append(
            f"{player_name(first['candidate_mode'], first['candidate'])} vs {player_name(first['reference_mode'], first['reference'])} · {first['card_ms']} ms/card · {first['bid_ms']} ms/bid · commit {revision.read_text()[:8] if revision.exists() else 'unrecorded'}"
        )
        eligible = (
            first["reference_mode"] == "rust_a"
            and first["card_ms"] == first["reference_card_ms"] >= 1000
            and first["bid_ms"] == first["reference_bid_ms"] >= 15000
        )
        decision = verdict(delta) if eligible else "Diagnostic comparison only"
        lines.append(
            f"**{decision}** · W/D/L {sum(v > 0 for v in delta)}/{delta.count(0)}/{sum(v < 0 for v in delta)} · gap/seat {estimate(delta, fmean)} · ΔElo {estimate(delta, elo_delta)}"
        )
        if first.get("candidate_hash"):
            lines.append(
                f"Frozen checkpoint `{first['candidate']}` · SHA-256 `{first['candidate_hash']}`"
            )
        for side in ("candidate", "reference"):
            lines.append(f"{side.title()} · {observed(games, side == 'candidate')}")
        lines.append(
            "Visit counts exclude forced decisions and exchanges. Legacy counts also exclude closed Miserie cards. Neural simulations and Rust tree visits measure different work."
        )
        estimates = list(forecasts(games))
        if estimates:
            lines.append(
                "Seat points per recorded decision, excluding forced moves and exchanges. Longer hands contribute more card decisions.\n\n"
                "| Side | Phase | Recorded / choices | Estimate | Actual | Mean absolute error |\n"
                "|---|---|---:|---:|---:|---:|\n"
                + "\n".join(
                    f"| {side} | {phase} | {n}/{total} | {v:+.2f} | {actual:+.2f} | {error:.2f} |"
                    for side, phase, n, total, v, actual, error in estimates
                )
            )
        lines.append(
            " · ".join(
                f"{k} × {v}"
                for k, v in Counter(g["contract"] for g in games).most_common()
            )
        )
    lines.extend(
        [
            "## Training milestones",
            "256 fresh ordinary self-play deals each with 48 card trials and 192 per bid. Mean absolute seat-point errors depend on the deals and policy. These checks do not award Elo.",
            "| Deals | Suit augmentation | Redeals | Returning joins / offers | Bid error | Play error |\n|---|---|---|---|---|---|"
            + "".join(
                f"\n| {d['deals']:,} | {d['augmented']} | {d['contracts'].get('Redeal', 0)} | {d['joins']} / {d['offers']} | {d.get('auction', '—')} | {d.get('play', '—')} |"
                for d in diagnostics
            ),
            "Fourth bidder concentration and returning Meegaan decisions. Prior and search are mean legal policy probability and mean visit share. The selected action also depends on temperature.",
            "| Deals | Vraag by turn 1 / 2 / 3 / 4 | Join prior | Search | Visited / offered |\n|---|---|---|---|---|"
            + "".join(
                f"\n| {d['deals']:,} | {' / '.join(map(str, d['asks_by_turn']))} | {d['join_prior']:.1%} | {d['join_search']:.1%} | {d['join_visited']} / {d['offers']} |"
                for d in diagnostics
                if "join_prior" in d
            ),
            "## Private-view reviews",
            "Each group of up to 12 boards supplies the first matching disagreement per phase, otherwise an agreement. Estimates and final seat points are shown in candidate then reference order. The full rollout reference gets 60 seconds per bid or 10 per card. Its opinion is noisy and reference-biased. Different continuations cannot establish causal losses.",
        ]
    )

    def ev(v):
        return "—" if v is None else f"{v:+.2f}"

    for d in reviews:
        moves = " vs ".join(
            f"{name(a)} ({ev(e)})"
            for a, e in zip(d["actions"], d["estimates"], strict=True)
        )
        lines.append(
            f"- {d['match']} · deal {d['seed']} · seat {d['seat']} · {d['stage']} · step {len(d['prefix']) + 1} · {moves} · deep {name(d['deep'])} ({ev(d['value'])}) · settled {d['actual'][0]:+g} / {d['actual'][1]:+g}"
        )
    tmp = root / "morning.tmp"
    tmp.write_text("\n\n".join(lines) + "\n")
    tmp.replace(root / "morning.md")


def append(path, item):
    with path.open("a") as out:
        print(json.dumps(item), file=out)


def tick(root):
    paths = [root / "reviews.jsonl", root / "diagnostics.jsonl"]
    reviews, diagnostics = [list(rows(p)) if p.exists() else [] for p in paths]
    matches = {}
    pending = []
    done = {(d["match"], d["start"], d["stage"]) for d in reviews}
    for path in sorted(root.glob("*/games.jsonl")):
        games = list(rows(path))
        if any(g.get("auction_rules") != RULES for g in games):
            raise ValueError(f"Incompatible rules in {path}")
        boards = matches[path.parent] = completed(games, BOARDS)
        for start in range(0, len(boards), BLOCK):
            for stage in ("auction", "play"):
                if (path.parent.name, start, stage) in done:
                    continue
                group = boards[start : start + BLOCK]
                item = contrast(group, stage)
                if item and (
                    item["actions"][0] != item["actions"][1]
                    or len(group) == BLOCK
                    or len(boards) == BOARDS
                ):
                    pending.append(dict(item, match=path.parent.name, start=start))
    report(root, matches, reviews, diagnostics)
    latest = max(milestones(root.parent / "az-factory"), default=None)
    if latest and latest[0] > max((d["deals"] for d in diagnostics), default=0):
        append(paths[1], diagnose(*latest))
    elif pending:
        append(paths[0], recheck(pending[0]))
    else:
        return False
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(1)
    if native.AUCTION_RULES != RULES:
        raise SystemExit("Rebuild for clockwise reopening")
    while True:
        if not tick(args.directory):
            if not args.watch:
                break
            time.sleep(60)
