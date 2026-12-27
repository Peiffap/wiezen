"""Paired Monte Carlo self-play: identical four 13-card partitions, all 24 seat permutations.
Each shuffled deck is partitioned once; every assignment of those four hands to seats
is played. Budget agents compete in the same game, and an independent post-hoc MC
critic re-evaluates every decision from its original information set.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import time
from collections import defaultdict
from pathlib import Path

import strategy

DEFAULT_HORIZONS = [0.05, 0.2, 0.75, 2.0]
# Orthogonal schedule: across the 24 hand permutations, every budget agent
# receives every physical seat and every original hand partition exactly 6 times.
AGENT_OFFSETS = [0, 1, 2, 3, 3, 1, 3, 2, 1, 0, 0, 1, 2, 3, 0, 2, 2, 1, 1, 3, 0, 3, 0, 2]


# One full permutation block balances declarer seats, hands, agents and opening agents.
DECLARER_SEATS = (
    0,
    0,
    2,
    3,
    3,
    1,
    3,
    1,
    1,
    1,
    0,
    0,
    0,
    2,
    3,
    3,
    3,
    1,
    1,
    2,
    0,
    2,
    2,
    2,
)


def balanced_agent_mapping(game_index, permutation):
    offset = AGENT_OFFSETS[game_index % 24]
    return {
        seat: (partition + offset) % 4 for seat, partition in enumerate(permutation)
    }


def recommend(position, budget, seed):
    return strategy.recommend(
        hand=position["hand"],
        played=position["played"],
        played_records=position["played_records"],
        trick=position["trick"],
        tricks_won=position["tricks_won"],
        seat=position["seat"],
        leader=position["leader"],
        trump=position["trump"],
        voids={int(p): suits for p, suits in position["voids"].items()},
        contract="Vraag alleen",
        target=5,
        declarer=position["declarer"],
        partner=None,
        samples=1,
        seed=seed,
        bids=[],
        time_budget_seconds=budget,
    )


def play_game(game_id, deck_id, perm_id, base_hands, permutation, horizons, seed):
    strategy.require_native()
    # permutation[seat] is the original partition dealt to that seat.
    hands = {seat: set(base_hands[permutation[seat]]) for seat in range(4)}
    initial_hands = {p: sorted(h) for p, h in hands.items()}
    # Orthogonal assignment balances both agent-vs-seat and agent-vs-hand-partition.
    agent_by_seat = balanced_agent_mapping(perm_id, permutation)
    declarer = DECLARER_SEATS[perm_id]
    trump = "H"
    leader = (declarer + 1) % 4
    played, records = set(), []
    voids = {p: set() for p in range(4)}
    won = [0] * 4
    decisions = []
    runtime = [0.0] * 4
    samples = [0] * 4
    while any(hands.values()):
        trick = []
        for offset in range(4):
            seat = (leader + offset) % 4
            if not hands[seat]:
                continue
            pos = {
                "hand": sorted(hands[seat]),
                "played": sorted(played),
                "played_records": list(records),
                "trick": list(trick),
                "tricks_won": list(won),
                "seat": seat,
                "leader": leader,
                "trump": trump,
                "voids": {p: sorted(v) for p, v in voids.items()},
                "declarer": declarer,
            }
            agent = agent_by_seat[seat]
            budget = horizons[agent]
            t = time.perf_counter()
            ranking = recommend(
                pos, budget, seed + game_id * 1000003 + len(records) * 101
            )
            elapsed = time.perf_counter() - t
            if not ranking:
                raise RuntimeError(f"No recommendation at game {game_id}, seat {seat}")
            card = ranking[0]["card"]
            legal = strategy.legal_cards(hands[seat], trick, trump)
            if card not in legal:
                raise AssertionError(f"Illegal card {card}; legal={legal}")
            runtime[agent] += elapsed
            samples[agent] += ranking[0].get("samples", 0)
            decisions.append(
                {
                    "index": len(decisions),
                    "seat": seat,
                    "agent": agent,
                    "budget_seconds": budget,
                    "position": pos,
                    "legal_cards": sorted(legal),
                    "ranking": ranking,
                    "chosen_card": card,
                    "decision_runtime_seconds": elapsed,
                    "decision_samples": ranking[0].get("samples", 0),
                }
            )
            if trick and card[0] != trick[0][1][0]:
                voids[seat].add(trick[0][1][0])
            hands[seat].remove(card)
            played.add(card)
            records.append((seat, card))
            trick.append((seat, card))
        leader = strategy.trick_winner(trick, trump)
        won[leader] += 1
    settlement = strategy.score_game("Vraag alleen", 5, won, declarer, None)
    return {
        "game": game_id,
        "deck_id": deck_id,
        "permutation_id": perm_id,
        "hand_partition_to_seat": list(permutation),
        "initial_hands": initial_hands,
        "agent_by_seat": agent_by_seat,
        "declarer": declarer,
        "trump": trump,
        "tricks_won": won,
        "score_changes": settlement["score_changes"],
        "decisions": decisions,
        "agent_runtime_seconds": runtime,
        "agent_samples": samples,
    }


def audit(games, audit_budget, seed):
    rows = []
    for game in games:
        for d in game["decisions"]:
            ref = recommend(
                d["position"],
                audit_budget,
                seed + game["game"] * 100003 + d["index"] * 997,
            )
            if not ref:
                continue
            chosen = next((x for x in ref if x["card"] == d["chosen_card"]), None)
            gap = (
                (ref[0]["expected_value"] - chosen["expected_value"])
                if chosen
                else None
            )
            d["posthoc_audit"] = {
                "critic_budget_seconds": audit_budget,
                "critic_best_card": ref[0]["card"],
                "critic_best_value": ref[0]["expected_value"],
                "played_card_value": chosen["expected_value"] if chosen else None,
                "estimated_regret": gap,
                "critic_samples": ref[0].get("samples", 0),
                "flagged": bool(gap is not None and gap > 0.75),
            }
            rows.append(
                {
                    "game": game["game"],
                    "deck_id": game.get("deck_id"),
                    "permutation_id": game.get("permutation_id"),
                    "decision": d["index"],
                    "agent": d["agent"],
                    "seat": d["seat"],
                    "played": d["chosen_card"],
                    "critic_best": ref[0]["card"],
                    "estimated_regret": gap,
                    "flagged": bool(gap is not None and gap > 0.75),
                    "critic_samples": ref[0].get("samples", 0),
                }
            )
    return rows


def run(a):
    if a.audit_existing:
        original = json.loads(a.audit_existing.read_text(encoding="utf-8"))
        rows = audit(original["games_detail"], a.audit_seconds, a.seed)
        out = Path(a.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8") as stream:
            json.dump(
                dict(
                    source=str(a.audit_existing),
                    seed=a.seed,
                    audit_budget_seconds=a.audit_seconds,
                    posthoc_audit=rows,
                ),
                stream,
                indent=2,
            )
        return
    if a.decks < 1 or a.audit_seconds <= 0:
        raise ValueError("Deck count and audit time must be positive")
    if len(a.horizons) != 4 or min(a.horizons) <= 0:
        raise ValueError("Need four positive horizons")
    t0 = time.perf_counter()
    games = []
    game_id = 0
    for deck_id in range(a.decks):
        deck = strategy.DECK[:]
        random.Random(a.seed + deck_id * 7919).shuffle(deck)
        partitions = [deck[i * 13 : (i + 1) * 13] for i in range(4)]
        for perm_id, perm in enumerate(itertools.permutations(range(4))):
            game_id += 1
            g = play_game(
                game_id, deck_id, perm_id, partitions, perm, a.horizons, a.seed
            )
            games.append(g)
            print(
                f"game {game_id}/{a.decks * 24} deck={deck_id} perm={perm_id} tricks={g['tricks_won']} points={g['score_changes']}",
                flush=True,
            )
    audit_rows = audit(games, a.audit_seconds, a.seed + 99173) if a.audit else []
    elapsed = time.perf_counter() - t0
    points = defaultdict(list)
    total_runtime = [0.0] * 4
    total_samples = [0] * 4
    for g in games:
        for seat, agent in g["agent_by_seat"].items():
            points[agent].append(g["score_changes"][seat])
        for i in range(4):
            total_runtime[i] += g["agent_runtime_seconds"][i]
            total_samples[i] += g["agent_samples"][i]
    agents = {}
    for i, b in enumerate(a.horizons):
        vals = points[i]
        flags = [r for r in audit_rows if r["agent"] == i]
        agents[f"MC-{i + 1}"] = {
            "budget_seconds_per_move": b,
            "games": len(vals),
            "total_points": sum(vals),
            "average_points_per_game": sum(vals) / len(vals),
            "positive_score_rate": sum(v > 0 for v in vals) / len(vals),
            "average_runtime_per_decision": total_runtime[i] / (len(vals) * 13),
            "average_samples_per_decision": total_samples[i] / (len(vals) * 13),
            "audit_flagged": sum(r["flagged"] for r in flags),
            "audit_decisions": len(flags),
            "audit_flag_rate": sum(r["flagged"] for r in flags) / max(1, len(flags)),
        }
    # Every deck/permutation is shared by all four budget agents by construction.
    report = {
        "schema_version": 2,
        "benchmark": "paired full-permutation Monte Carlo self-play",
        "contract": "Vraag alleen, target 5",
        "decks": a.decks,
        "games": len(games),
        "permutations_per_deck": 24,
        "same_deal_partitions_for_all_agents": True,
        "seed": a.seed,
        "horizons_seconds_per_move": a.horizons,
        "audit_budget_seconds": a.audit_seconds if a.audit else None,
        "elapsed_seconds": elapsed,
        "agents": agents,
        "audit_flagged": sum(r["flagged"] for r in audit_rows),
        "audit_decisions": len(audit_rows),
        "games_detail": games,
        "posthoc_audit": audit_rows,
    }
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        fields = [
            "game",
            "deck_id",
            "permutation_id",
            "decision",
            "agent",
            "seat",
            "played",
            "critic_best",
            "estimated_regret",
            "flagged",
            "critic_samples",
        ]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(audit_rows)
    print(
        "\nSUMMARY\n"
        + json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in ("games_detail", "posthoc_audit")
            },
            indent=2,
        )
    )
    print(f"Wrote {out} and {out.with_suffix('.csv')}")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--decks", type=int, default=1)
    p.add_argument("--seed", type=int, default=20261227)
    p.add_argument(
        "--horizons",
        type=float,
        nargs=4,
        default=DEFAULT_HORIZONS,
        metavar=("FAST", "SHORT", "MEDIUM", "LONG"),
    )
    p.add_argument("--audit", action="store_true")
    p.add_argument(
        "--audit-existing",
        type=Path,
        metavar="INPUT",
        help="Review a paired or unpaired fixed-contract log and write a fresh --output file",
    )
    p.add_argument("--audit-seconds", type=float, default=0.08)
    p.add_argument("--output", default="tournament_results/paired_extended_budget.json")
    run(p.parse_args())
