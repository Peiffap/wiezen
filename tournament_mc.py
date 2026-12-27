"""Self-play experiment: four Monte Carlo agents with different per-move budgets.

A separate post-game auditor re-evaluates every recorded decision with a larger
reference budget using only information available at that decision. Fixed
contract: Vraag alleen (five-trick target), to isolate card-play strength.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import time
from collections import defaultdict
from pathlib import Path

import strategy

DEFAULT_HORIZONS = [0.001, 0.002, 0.004, 0.008]


def _agent_map(game_index):
    # Each agent occupies each seat equally often over a four-game block.
    shift = game_index % 4
    return {seat: (seat - shift) % 4 for seat in range(4)}


def _recommend(position, budget, seed, samples=1):
    return strategy.recommend(
        hand=position["hand"],
        played=position["played"],
        played_records=position["played_records"],
        trick=position["trick"],
        tricks_won=position["tricks_won"],
        seat=position["seat"],
        leader=position["leader"],
        trump=position["trump"],
        voids={int(seat): suits for seat, suits in position["voids"].items()},
        contract="Vraag alleen",
        target=5,
        declarer=position["declarer"],
        partner=None,
        samples=samples,
        seed=seed,
        bids=[],
        time_budget_seconds=budget,
    )


def play_game(game_index, seed, horizons):
    rng = random.Random(seed + game_index)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}
    initial_hands = {p: sorted(h) for p, h in hands.items()}
    played, played_records = set(), []
    voids = {p: set() for p in range(4)}
    tricks_won = [0] * 4
    declarer = (game_index // 4) % 4
    trump = strategy.SUITS[game_index % 4]
    leader = (game_index % 4 + 1) % 4
    agent_by_seat = _agent_map(game_index)
    decisions = []
    agent_runtime = [0.0] * 4
    agent_samples = [0] * 4

    while any(hands.values()):
        trick = []
        for offset in range(4):
            seat = (leader + offset) % 4
            if not hands[seat]:
                continue
            position = {
                "hand": sorted(hands[seat]),
                "played": sorted(played),
                "played_records": list(played_records),
                "trick": list(trick),
                "tricks_won": list(tricks_won),
                "seat": seat,
                "leader": leader,
                "trump": trump,
                "voids": {p: sorted(v) for p, v in voids.items()},
                "declarer": declarer,
            }
            agent = agent_by_seat[seat]
            budget = horizons[agent]
            started = time.perf_counter()
            ranking = _recommend(
                position, budget, seed + game_index * 100003 + len(played_records)
            )
            elapsed = time.perf_counter() - started
            agent_runtime[agent] += elapsed
            if not ranking:
                raise RuntimeError(f"No recommendation for seat {seat}")
            legal = strategy.legal_cards(hands[seat], trick, trump)
            chosen = ranking[0]["card"]
            if chosen not in legal:
                raise AssertionError(f"Agent {agent} chose illegal card {chosen}")
            decisions.append(
                {
                    "index": len(decisions),
                    "game": game_index + 1,
                    "seat": seat,
                    "agent": agent,
                    "budget_seconds": budget,
                    "position": position,
                    "legal_cards": sorted(legal),
                    "ranking": ranking,
                    "chosen_card": chosen,
                    "decision_runtime_seconds": elapsed,
                    "decision_samples": ranking[0].get("samples", 0),
                }
            )
            agent_samples[agent] += ranking[0].get("samples", 0)
            if trick and chosen[0] != trick[0][1][0]:
                voids[seat].add(trick[0][1][0])
            hands[seat].remove(chosen)
            played.add(chosen)
            played_records.append((seat, chosen))
            trick.append((seat, chosen))
        winner = strategy.trick_winner(trick, trump)
        tricks_won[winner] += 1
        leader = winner

    settlement = strategy.score_game("Vraag alleen", 5, tricks_won, declarer, None)
    return {
        "game": game_index + 1,
        "seed": seed + game_index,
        "trump": trump,
        "declarer": declarer,
        "opening_leader": (game_index % 4 + 1) % 4,
        "initial_hands": initial_hands,
        "agent_by_seat": agent_by_seat,
        "tricks_won": tricks_won,
        "score_changes": settlement["score_changes"],
        "decisions": decisions,
        "agent_runtime_seconds": agent_runtime,
        "agent_samples": agent_samples,
    }


def audit_games(games, audit_budget, seed):
    """Independent, post-game re-evaluation from each decision's original info set."""
    audit_rows = []
    for game in games:
        for d in game["decisions"]:
            pos = d["position"]
            ref = _recommend(
                pos, audit_budget, seed + game["game"] * 1000003 + d["index"] * 97 + 17
            )
            if not ref:
                continue
            ref_best = ref[0]
            chosen_stats = next((x for x in ref if x["card"] == d["chosen_card"]), None)
            chosen_value = chosen_stats["expected_value"] if chosen_stats else None
            gap = (
                (ref_best["expected_value"] - chosen_value)
                if chosen_value is not None
                else None
            )
            d["posthoc_audit"] = {
                "reference_budget_seconds": audit_budget,
                "reference_best_card": ref_best["card"],
                "reference_best_expected_value": ref_best["expected_value"],
                "played_card_expected_value": chosen_value,
                "estimated_regret": gap,
                "reference_samples": ref_best.get("samples", 0),
                "flagged": bool(gap is not None and gap > 0.75),
            }
            audit_rows.append(
                {
                    "game": game["game"],
                    "decision": d["index"],
                    "agent": d["agent"],
                    "seat": d["seat"],
                    "played": d["chosen_card"],
                    "reference_best": ref_best["card"],
                    "estimated_regret": gap,
                    "flagged": d["posthoc_audit"]["flagged"],
                }
            )
    return audit_rows


def run(args):
    horizons = args.horizons
    if len(horizons) != 4 or any(x <= 0 for x in horizons):
        raise ValueError("Provide exactly four positive --horizons values")
    start = time.perf_counter()
    games = []
    for i in range(args.start_index, args.start_index + args.games):
        game = play_game(i, args.seed, horizons)
        games.append(game)
        print(
            f"Game {i + 1}/{args.games}: tricks={game['tricks_won']} points={game['score_changes']}",
            flush=True,
        )
    audit_rows = (
        audit_games(games, args.audit_seconds, args.seed + 7919) if args.audit else []
    )
    elapsed = time.perf_counter() - start

    totals = [0] * 4
    appearances = [0] * 4
    agent_points = defaultdict(list)
    agent_runtime = [0.0] * 4
    agent_samples = [0] * 4
    for game in games:
        for seat, agent in game["agent_by_seat"].items():
            points = game["score_changes"][seat]
            agent_points[agent].append(points)
            totals[agent] += points
            appearances[agent] += 1
        for i in range(4):
            agent_runtime[i] += game["agent_runtime_seconds"][i]
            agent_samples[i] += game["agent_samples"][i]

    summary = {}
    for agent, budget in enumerate(horizons):
        rows = agent_points[agent]
        summary[f"MC-{agent + 1}"] = {
            "budget_seconds_per_move": budget,
            "games": len(rows),
            "total_points": sum(rows),
            "average_points_per_game": round(sum(rows) / len(rows), 4)
            if rows
            else None,
            "positive_score_rate": round(sum(x > 0 for x in rows) / len(rows), 4)
            if rows
            else None,
            "average_decision_runtime_seconds": round(
                agent_runtime[agent] / max(1, len(rows) * 13), 5
            ),
            "average_samples_per_decision": round(
                agent_samples[agent] / max(1, len(rows) * 13), 1
            ),
            "posthoc_flags": sum(
                1 for r in audit_rows if r["agent"] == agent and r["flagged"]
            ),
            "posthoc_decisions": sum(1 for r in audit_rows if r["agent"] == agent),
        }
    report = {
        "schema_version": 2,
        "benchmark": "Four-agent Monte Carlo self-play; compute-budget ablation",
        "contract": "Vraag alleen (fixed five-trick target)",
        "games": len(games),
        "seed": args.seed,
        "horizons_seconds_per_move": horizons,
        "audit_enabled": args.audit,
        "audit_budget_seconds": args.audit_seconds if args.audit else None,
        "elapsed_seconds": round(elapsed, 2),
        "agents": summary,
        "posthoc_decisions_flagged": sum(r["flagged"] for r in audit_rows),
        "posthoc_decisions_total": len(audit_rows),
        "games_detail": games,
        "posthoc_audit": audit_rows,
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "game",
                "decision",
                "agent",
                "seat",
                "played",
                "reference_best",
                "estimated_regret",
                "flagged",
            ],
        )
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
    print(f"Results: {out} and {out.with_suffix('.csv')}")
    return report


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=100)
    p.add_argument("--seed", type=int, default=20261226)
    p.add_argument(
        "--start-index",
        type=int,
        default=0,
        help="Zero-based game index for chunked runs",
    )
    p.add_argument(
        "--horizons",
        type=float,
        nargs=4,
        default=DEFAULT_HORIZONS,
        metavar=("FAST", "SHORT", "MEDIUM", "LONG"),
    )
    p.add_argument(
        "--audit",
        action="store_true",
        help="Run independent post-game decision audit after the games",
    )
    p.add_argument(
        "--audit-existing",
        action="store_true",
        help="Audit a previously completed JSON tournament file; set --output to its path",
    )
    p.add_argument("--audit-start-game", type=int, default=1)
    p.add_argument("--audit-game-count", type=int, default=10)
    p.add_argument("--audit-seconds", type=float, default=0.01)
    p.add_argument("--output", default="tournament_results/mc_selfplay.json")
    a = p.parse_args()
    if a.games < 1 or a.start_index < 0 or a.audit_seconds <= 0:
        p.error("games and audit budget must be positive")
    return a


def audit_existing(path, audit_seconds, start_game=1, game_count=10):
    path = Path(path)
    report = json.loads(path.read_text(encoding="utf-8"))
    # Preserve the initial fast screen separately; the stronger audit is run in
    # resumable game batches so a long audit cannot lose completed work.
    if "posthoc_audit" in report and "posthoc_audit_fast" not in report:
        report["posthoc_audit_fast"] = report.pop("posthoc_audit")
    selected = [
        g
        for g in report["games_detail"]
        if start_game <= g["game"] < start_game + game_count
    ]
    rows = audit_games(selected, audit_seconds, int(report["seed"]) + 7919)
    existing = report.get("posthoc_audit", [])
    done_games = {g for g in range(start_game, start_game + game_count)}
    existing = [r for r in existing if r["game"] not in done_games]
    rows = existing + rows
    rows.sort(key=lambda r: (r["game"], r["decision"]))
    report["audit_enabled"] = True
    report["audit_budget_seconds"] = audit_seconds
    report["audit_game_range_completed"] = [
        min((r["game"] for r in rows), default=None),
        max((r["game"] for r in rows), default=None),
    ]
    report["posthoc_decisions_flagged"] = sum(r["flagged"] for r in rows)
    report["posthoc_decisions_total"] = len(rows)
    report["posthoc_audit"] = rows
    for agent in range(4):
        key = f"MC-{agent + 1}"
        report["agents"][key]["posthoc_flags"] = sum(
            1 for r in rows if r["agent"] == agent and r["flagged"]
        )
        report["agents"][key]["posthoc_decisions"] = sum(
            1 for r in rows if r["agent"] == agent
        )
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "game",
                "decision",
                "agent",
                "seat",
                "played",
                "reference_best",
                "estimated_regret",
                "flagged",
            ],
        )
        w.writeheader()
        w.writerows(rows)
    print(
        json.dumps(
            {
                "games_audited_this_batch": len(selected),
                "decisions_audited_this_batch": len(rows) - len(existing),
                "total_decisions_audited": len(rows),
                "flagged": report["posthoc_decisions_flagged"],
                "audit_budget_seconds": audit_seconds,
            },
            indent=2,
        )
    )
    print(f"Audit saved into {path} and {path.with_suffix('.csv')}")


if __name__ == "__main__":
    args = parse_args()
    if args.audit_existing:
        audit_existing(
            args.output,
            args.audit_seconds,
            args.audit_start_game,
            args.audit_game_count,
        )
    else:
        run(args)
