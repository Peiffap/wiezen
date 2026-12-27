"""100-game Wiezen card-play tournament: three LLM seats vs one Monte Carlo seat.

This benchmark isolates card play under a fixed Vraag-alleen contract. It does
not benchmark bidding. The LLMs see only their own hand and public information.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

import strategy

SYSTEM_PROMPT = """You are a competent Wiezen card player. Choose one legal card.
Think briefly and practically: follow suit when required; consider trump,
current trick winner, who has already played, the contract objective, partner
or opponents (in this benchmark it is Vraag alone, so the declarer plays
against the other three), and preserve useful high cards where sensible.
You only know your own hand and the public information supplied. Never assume
what hidden cards opponents hold. Return ONLY JSON: {\"card\": \"H9\"}.
"""


class OpenAICompatibleClient:
    """Small standard-library client for the OpenAI Responses API."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str,
        timeout: float,
        max_tokens: int = 48,
    ):
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.calls = 0
        self.total_latency = 0.0

    def choose(self, observation: dict) -> str:
        body = {
            "model": self.model,
            "instructions": SYSTEM_PROMPT,
            "input": json.dumps(observation, separators=(",", ":")),
            "reasoning": {"effort": "minimal"},
            "max_output_tokens": self.max_tokens,
            "text": {"format": {"type": "json_object"}},
        }
        request = urllib.request.Request(
            f"{self.base_url}/responses",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(f"LLM request failed: {exc}") from exc
        finally:
            self.calls += 1
            self.total_latency += time.perf_counter() - started
        content = payload.get("output_text", "")
        if not content:
            fragments = []
            for item in payload.get("output", []):
                if item.get("type") == "message":
                    for part in item.get("content", []):
                        if part.get("type") == "output_text":
                            fragments.append(part.get("text", ""))
            content = "\n".join(fragments)
        try:
            parsed = json.loads(content)
            card = str(parsed.get("card", "")).strip().upper()
        except (json.JSONDecodeError, AttributeError):
            match = re.search(r"\b[HCDS](?:10|[2-9JQKA])\b", content.upper())
            card = match.group(0) if match else ""
        return card


class DemoLLMClient:
    """Short native search for local demonstrations and flagged fallback moves."""

    def choose(self, observation: dict) -> str:
        trick = observation["current_trick"]
        played = observation["public_cards_played"]
        seat = observation["your_seat"]
        return strategy.recommend(
            observation["hand"],
            [c for _, c in played],
            played,
            trick,
            observation["tricks_won_so_far"],
            seat,
            trick[0][0] if trick else seat,
            observation["trump"],
            {int(p): suits for p, suits in observation["known_void_suits"].items()},
            contract="Vraag alleen",
            target=5,
            declarer=observation["declarer_seat"],
            samples=1,
            time_budget_seconds=0.001,
        )[0]["card"]


def _public_observation(
    seat, hands, trick, played_records, tricks_won, trump, declarer, voids
):
    legal = strategy.legal_cards(hands[seat], trick, trump)
    return {
        "contract": "Vraag alleen",
        "objective": "Declarer aims for at least 5 tricks; the other three try to prevent it.",
        "trump": trump,
        "declarer_seat": declarer,
        "your_seat": seat,
        "your_role": "declarer" if seat == declarer else "defender",
        "hand": sorted(hands[seat]),
        "legal_cards": sorted(legal),
        "current_trick": [[p, c] for p, c in trick],
        "tricks_won_so_far": list(tricks_won),
        "public_cards_played": [[p, c] for p, c in played_records],
        "known_void_suits": {str(p): sorted(voids[p]) for p in range(4)},
    }


def play_game(
    game_index: int,
    seed: int,
    mc_seat: int,
    declarer: int,
    trump: str,
    clients: dict,
    mc_samples: int = 24,
    mc_budget: float = 0.08,
    opening_leader: int | None = None,
):
    strategy.require_native()
    rng = random.Random(seed + game_index)
    deck = strategy.DECK[:]
    rng.shuffle(deck)
    hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}
    tricks_won = [0] * 4
    leader = opening_leader if opening_leader is not None else (game_index % 4 + 1) % 4
    trick = []
    played_records = []
    played = set()
    voids = {p: set() for p in range(4)}
    llm_fallbacks = 0
    llm_calls = 0
    mc_calls = 0
    mc_seconds = 0.0
    decisions = []

    while any(hands.values()):
        trick = []
        for offset in range(4):
            seat = (leader + offset) % 4
            if not hands[seat]:
                continue
            legal = strategy.legal_cards(hands[seat], trick, trump)
            if seat == mc_seat:
                started = time.perf_counter()
                ranking = strategy.recommend(
                    hand=hands[seat],
                    played=played,
                    played_records=played_records,
                    trick=trick,
                    tricks_won=tricks_won,
                    seat=seat,
                    leader=leader,
                    trump=trump,
                    voids=voids,
                    contract="Vraag alleen",
                    target=5,
                    declarer=declarer,
                    partner=None,
                    samples=mc_samples,
                    seed=seed + game_index * 1009 + len(played_records),
                    bids=[],
                    time_budget_seconds=mc_budget,
                )
                mc_seconds += time.perf_counter() - started
                mc_calls += 1
                card = ranking[0]["card"]
            else:
                observation = _public_observation(
                    seat,
                    hands,
                    trick,
                    played_records,
                    tricks_won,
                    trump,
                    declarer,
                    voids,
                )
                try:
                    card = clients[seat].choose(observation)
                    llm_calls += 1
                    if card not in legal:
                        raise ValueError(f"LLM selected illegal card {card!r}")
                except Exception:
                    if isinstance(clients[seat], DemoLLMClient):
                        raise
                    llm_fallbacks += 1
                    card = DemoLLMClient().choose(observation)
            if card not in legal:
                raise AssertionError(
                    f"Illegal move: seat {seat} played {card}; legal={legal}"
                )
            if trick and card[0] != trick[0][1][0]:
                voids[seat].add(trick[0][1][0])
            hands[seat].remove(card)
            played.add(card)
            played_records.append((seat, card))
            trick.append((seat, card))
            decisions.append(
                {
                    "seat": seat,
                    "card": card,
                    "agent": "MC"
                    if seat == mc_seat
                    else f"LLM-{clients[seat].agent_id}",
                }
            )
        winner = strategy.trick_winner(trick, trump)
        tricks_won[winner] += 1
        leader = winner

    if sum(tricks_won) != 13 or any(hands.values()):
        raise AssertionError("Game did not complete exactly 13 tricks")
    settlement = strategy.score_game("Vraag alleen", 5, tricks_won, declarer, None)
    return {
        "game": game_index + 1,
        "seed": seed + game_index,
        "mc_seat": mc_seat,
        "declarer": declarer,
        "trump": trump,
        "opening_leader": opening_leader
        if opening_leader is not None
        else (game_index % 4 + 1) % 4,
        "tricks_won": tricks_won,
        "declarer_tricks": tricks_won[declarer],
        "score_changes": settlement["score_changes"],
        "utility_per_opponent": settlement["utility_per_opponent"],
        "llm_calls": llm_calls,
        "llm_fallbacks": llm_fallbacks,
        "mc_calls": mc_calls,
        "mc_seconds": round(mc_seconds, 3),
        "decisions": decisions,
    }


def assign_agents(game_index: int, mc_seat: int):
    seats = [p for p in range(4) if p != mc_seat]
    # Rotate LLM identities across the three non-MC seats.
    # Advance identity rotation after a complete four-seat Monte Carlo cycle.
    offset = (game_index // 4) % 3
    identities = [f"LLM-{i + 1}" for i in range(3)]
    identities = identities[offset:] + identities[:offset]
    return {seat: identity for seat, identity in zip(seats, identities)}


def run_tournament(args):
    if not args.demo and not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. Set it before running the real LLM tournament."
        )

    totals = defaultdict(int)
    games = []
    llm_clients = {}
    for agent_id in range(1, 4):
        if args.demo:
            client = DemoLLMClient()
        else:
            client = OpenAICompatibleClient(
                args.model,
                os.environ["OPENAI_API_KEY"],
                args.base_url,
                args.llm_timeout,
                args.max_tokens,
            )
        client.agent_id = agent_id
        llm_clients[f"LLM-{agent_id}"] = client

    started = time.perf_counter()
    for i in range(args.games):
        mc_seat = i % 4
        declarer = (i // 4) % 4
        mapping = assign_agents(i, mc_seat)
        clients = {seat: llm_clients[identity] for seat, identity in mapping.items()}
        result = play_game(
            i,
            args.seed,
            mc_seat,
            declarer,
            strategy.SUITS[i % 4],
            clients,
            args.mc_samples,
            args.mc_seconds,
        )
        result["agent_by_seat"] = {
            str(mc_seat): "MonteCarlo",
            **{str(s): n for s, n in mapping.items()},
        }
        games.append(result)
        for seat, change in enumerate(result["score_changes"]):
            agent = "MonteCarlo" if seat == mc_seat else mapping[seat]
            totals[agent] += change
        print(
            f"Game {i + 1:3}/{args.games}: MC seat={mc_seat}, declarer={declarer}, "
            f"tricks={result['tricks_won']}, score={result['score_changes']}, "
            f"LLM fallbacks={result['llm_fallbacks']}",
            flush=True,
        )

    elapsed = time.perf_counter() - started
    agent_stats = {}
    for agent in ["MonteCarlo", "LLM-1", "LLM-2", "LLM-3"]:
        rows = []
        declarer_rows = []
        defender_rows = []
        for game in games:
            for seat_s, name in game["agent_by_seat"].items():
                if name == agent:
                    seat = int(seat_s)
                    points = game["score_changes"][seat]
                    rows.append(points)
                    (
                        declarer_rows if seat == game["declarer"] else defender_rows
                    ).append(points)
        agent_stats[agent] = {
            "games": len(rows),
            "total_points": sum(rows),
            "average_points_per_game": round(sum(rows) / len(rows), 3) if rows else 0,
            "positive_score_games": sum(x > 0 for x in rows),
            "negative_score_games": sum(x < 0 for x in rows),
            "zero_score_games": sum(x == 0 for x in rows),
            "declarer_games": len(declarer_rows),
            "declarer_average_points": round(sum(declarer_rows) / len(declarer_rows), 3)
            if declarer_rows
            else None,
            "defender_games": len(defender_rows),
            "defender_average_points": round(sum(defender_rows) / len(defender_rows), 3)
            if defender_rows
            else None,
        }

    all_llm_clients = list(llm_clients.values())
    report = {
        "schema_version": 2,
        "benchmark": "3 LLM agents vs 1 Monte Carlo agent",
        "contract": "Vraag alleen (fixed; bidding excluded)",
        "games_requested": args.games,
        "games_completed": len(games),
        "model": "demo-baseline-not-an-LLM" if args.demo else args.model,
        "llm_timeout_seconds": None if args.demo else args.llm_timeout,
        "llm_max_output_tokens": None if args.demo else args.max_tokens,
        "mc_samples_per_decision": args.mc_samples,
        "mc_time_budget_seconds_per_decision": args.mc_seconds,
        "elapsed_seconds": round(elapsed, 2),
        "llm_calls": sum(getattr(c, "calls", 0) for c in all_llm_clients),
        "llm_average_latency_seconds": round(
            sum(getattr(c, "total_latency", 0.0) for c in all_llm_clients)
            / max(1, sum(getattr(c, "calls", 0) for c in all_llm_clients)),
            3,
        ),
        "llm_decisions_expected": args.games * 39,
        "llm_fallbacks": sum(g["llm_fallbacks"] for g in games),
        "benchmark_valid_without_fallbacks": sum(g["llm_fallbacks"] for g in games)
        == 0,
        "mc_calls": sum(g["mc_calls"] for g in games),
        "mc_average_seconds_per_decision": round(
            sum(g["mc_seconds"] for g in games)
            / max(1, sum(g["mc_calls"] for g in games)),
            4,
        ),
        "agent_results": agent_stats,
        "games": games,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    csv_path = output.with_suffix(".csv")
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "game",
                "mc_seat",
                "declarer",
                "trump",
                "tricks_won",
                "score_changes",
                "llm_calls",
                "llm_fallbacks",
                "mc_calls",
                "mc_seconds",
            ],
        )
        writer.writeheader()
        for game in games:
            writer.writerow(
                {
                    k: json.dumps(game[k])
                    if isinstance(game[k], (list, dict))
                    else game[k]
                    for k in writer.fieldnames
                }
            )
    print("\n=== TOURNAMENT SUMMARY ===")
    print(json.dumps({k: v for k, v in report.items() if k != "games"}, indent=2))
    print(f"\nSaved detailed results to {output} and {csv_path}")
    return report


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261226)
    parser.add_argument("--model", default="gpt-6-luna")
    parser.add_argument("--base-url", default="https://api.openai.com/v1")
    parser.add_argument(
        "--llm-timeout",
        type=float,
        default=2.0,
        help="Hard HTTP timeout per LLM move request",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=40,
        help="Short output cap to reduce latency and cost",
    )
    parser.add_argument("--mc-samples", type=int, default=24)
    parser.add_argument("--mc-seconds", type=float, default=0.08)
    parser.add_argument("--output", default="tournament_results/results.json")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use short Rust searches locally without contacting a model endpoint",
    )
    args = parser.parse_args(argv)
    if args.games < 1:
        parser.error("--games must be at least 1")
    if args.llm_timeout <= 0 or args.mc_seconds <= 0 or args.mc_samples < 1:
        parser.error("timeouts and sample counts must be positive")
    return args


if __name__ == "__main__":
    run_tournament(parse_args())
