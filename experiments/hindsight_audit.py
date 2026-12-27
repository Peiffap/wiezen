"""Re-evaluate recorded moves with the actual deal revealed (hindsight only)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import strategy


def audit(path):
    core = strategy.require_native()
    p = Path(path)
    report = json.loads(p.read_text(encoding="utf-8"))
    rows = []
    for game in report["games_detail"]:
        initial = {
            int(seat): set(cards) for seat, cards in game["initial_hands"].items()
        }
        for d in game["decisions"]:
            pos = d["position"]
            remaining = {seat: set(cards) for seat, cards in initial.items()}
            for seat, card in pos["played_records"]:
                remaining[int(seat)].remove(card)
            seat = int(pos["seat"])
            legal = strategy.legal_cards(remaining[seat], pos["trick"], pos["trump"])
            values = []
            candidates = sorted(legal)
            outcomes = core.evaluate_candidates_fast(
                [{p: sorted(cards) for p, cards in remaining.items()}],
                candidates,
                seat,
                [tuple(play) for play in pos["trick"]],
                pos["tricks_won"],
                pos["leader"],
                pos["trump"],
                pos["declarer"],
                None,
                "Vraag alleen",
                5,
                None,
            )[0]
            for card, won in zip(candidates, outcomes, strict=True):
                value = strategy.contract_utility(
                    "Vraag alleen", 5, won[pos["declarer"]], won[pos["declarer"]]
                )
                if seat != pos["declarer"]:
                    value = -value
                values.append(
                    {"card": card, "utility": value, "tricks": won[pos["declarer"]]}
                )
            values.sort(key=lambda x: x["utility"], reverse=True)
            played = next(x for x in values if x["card"] == d["chosen_card"])
            best = values[0]
            row = {
                "game": game["game"],
                "deck_id": game.get("deck_id"),
                "permutation_id": game.get("permutation_id"),
                "decision": d["index"],
                "agent": d["agent"],
                "seat": seat,
                "played": d["chosen_card"],
                "hindsight_best": best["card"],
                "hindsight_best_utility": best["utility"],
                "played_utility": played["utility"],
                "hindsight_regret": best["utility"] - played["utility"],
                "all_candidate_values": values,
            }
            d["revealed_deal_hindsight"] = row
            rows.append(row)
    report["revealed_deal_hindsight"] = {
        "description": "Deterministic rollout diagnostic with the actual remaining deal revealed; not information available to the player and not an optimal-play proof.",
        "decisions": rows,
    }
    out = p.with_name(p.stem + "_with_hindsight" + p.suffix)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "games": len(report["games_detail"]),
                "decisions": len(rows),
                "different_from_hindsight_best": sum(
                    x["played"] != x["hindsight_best"] for x in rows
                ),
                "mean_hindsight_regret": sum(x["hindsight_regret"] for x in rows)
                / max(1, len(rows)),
                "regret_gt_0": sum(x["hindsight_regret"] > 0 for x in rows),
                "output": str(out),
            },
            indent=2,
        )
    )
    return out


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("input")
    args = a.parse_args()
    audit(args.input)
