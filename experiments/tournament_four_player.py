"""Paired four-agent Rust tournament at 100 and 250 ms.

Every block of four games uses the same shuffled cards and dealer with
rotating agents. Redeals can diverge if the auctions differ. Both auction
decisions and card-play moves are timed. Rust configurations require the compiled PyO3 extension.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from collections import defaultdict
from pathlib import Path

import rules
import strategy
from experiments import behavior

DEFAULT_BID_MULTIPLIER = 25.0
BASELINES = ("current", "rust", "rust_a", "rust_previous")


def lineup(baseline="current", bid_multiplier=DEFAULT_BID_MULTIPLIER):
    """Keep agent IDs and time budgets paired across both comparisons."""
    if baseline not in BASELINES:
        raise ValueError(f"Unknown tournament engine {baseline!r}")
    if not math.isfinite(bid_multiplier) or bid_multiplier <= 0:
        raise ValueError("Provide a finite, positive bid multiplier")
    return [
        dict(
            name=f"{engine}_{ms}ms"
            + (f"_{replica}" if baseline != "rust_previous" else ""),
            engine=engine,
            enhanced=baseline == "current" or (baseline == "rust_a" and replica == "B"),
            settlement_tiebreak=baseline == "current" and replica == "B",
            budget=ms / 1000,
            # Keep tournament bids at 50 ms or more and round down to whole milliseconds.
            bid_budget=int(min(120_000, max(50, ms * bid_multiplier))) / 1000,
        )
        for replica, engine in (
            ("A", "rust_previous" if baseline == "rust_previous" else "rust"),
            ("B", "rust"),
        )
        for ms in (100, 250)
    ]


CONFIGS = lineup()


def rot(seat: int, origin: int) -> int:
    return (seat - origin) % 4


def _engine(config):
    engine = config["engine"]
    if engine not in ("rust", "rust_previous"):
        raise ValueError(f"Unknown tournament engine {engine!r}")
    strategy._previous_policy = engine == "rust_previous"


def _metrics(rows, elapsed, budget):
    """One draw can be reused for several different action continuations."""
    visits = getattr(strategy._rust_core, "last_tree_visits", None)
    return dict(
        tree_visits=visits() if visits and not strategy._previous_policy else None,
        seconds=elapsed,
        budget_seconds=budget,
        draws=max(
            r.get("attempts", r.get("evaluated_samples", r["samples"])) for r in rows
        ),
        evaluations=sum(r.get("evaluated_samples", r["samples"]) for r in rows),
        effective_samples=rows[0].get("effective_samples"),
        options=len(rows),
        expected_score=rows[0].get("expected_score"),
        positive_probability=rows[0].get(
            "positive_probability", rows[0].get("success_probability")
        ),
    )


def _timed_search(search, *args, **kwargs):
    """Retry only an empty comparison. Keep the same seed and all public facts."""
    started = time.perf_counter()
    failed = None
    try:
        rows = search(*args, **kwargs)
    except ValueError as exc:
        if str(exc) not in {
            "card budget expired before a complete comparison",
            "bid budget expired before a complete comparison",
        }:
            raise
        restart = time.perf_counter()
        failed = restart - started
        started = restart
        rows = search(*args, **kwargs)
    elapsed = time.perf_counter() - started
    if not rows:
        raise RuntimeError("Search returned no choice")
    budget = kwargs.get("time_budget") or kwargs["time_budget_seconds"]
    metrics = _metrics(rows, elapsed, budget)
    if failed is not None:
        metrics["failed_attempt_seconds"] = failed
    return rows, metrics


def _auction_decision(
    config,
    hand,
    dealer,
    turned,
    bids,
    order,
    seat,
    seed,
    troel=None,
    phase="auction",
):
    _engine(config)
    rbids = []
    for b in bids:
        item = {"seat": rot(b["seat"], seat), "action": b["action"]}
        if "joins" in b:
            item["joins"] = rot(b["joins"], seat)
        if "trump" in b:
            item["trump"] = b["trump"]
        rbids.append(item)
    rorder = [rot(p, seat) for p in order]
    rdealer = rot(dealer, seat)
    kwargs = {}
    if troel:
        kwargs = {
            "troel_overcall": True,
            "base_contract": troel["contract"],
            "base_declarer": rot(troel["declarer"], seat),
        }
    budget = config["bid_budget"]
    rows, analysis = _timed_search(
        strategy.auction_tree_advice,
        hand,
        dealer=rdealer,
        turned_card=turned,
        bids=rbids,
        bid_order=rorder,
        phase=phase,
        time_budget=budget,
        enhanced=config.get("enhanced", False),
        settlement_tiebreak=config.get("settlement_tiebreak", False),
        seed=seed,
        **kwargs,
    )
    chosen = rows[0]
    result = {
        "seat": seat,
        "action": chosen["action"],
        "analysis": analysis,
    }
    for key in (
        "contract_probability",
        "contract_expected_score",
        "contract_samples",
        "stands_probability",
    ):
        result["analysis"][key] = chosen.get(key)
    result["alternatives"] = rows
    if chosen.get("trump"):
        result["trump"] = chosen["trump"]
    if result["action"] == "Meegaan":
        asker = next((b["seat"] for b in bids if b["action"] == "Vraag"), None)
        if asker is not None:
            result["joins"] = asker
    return result, analysis["seconds"], analysis["draws"]


def _troel_declaration(hands, dealer):
    for i in range(1, 5):
        p = (dealer + i) % 4
        count = len(rules.ACES.intersection(hands[p]))
        if count >= 3:
            return dict(contract="Troela" if count == 4 else "Troel", declarer=p)
    return None


def _auction(hands, dealer, turned, configs, game_seed):
    order = [(dealer + i) % 4 for i in range(1, 5)]
    troel = _troel_declaration(hands, dealer)
    bids = []
    times = [0.0] * 4
    samples = [0] * 4
    while (seat := rules.next_bidder(dealer, bids)) is not None:
        agent = (seat - game_seed) % 4
        action, elapsed, n = _auction_decision(
            configs[agent],
            hands[seat],
            dealer,
            turned,
            bids,
            order,
            seat,
            (game_seed // 4) * 10007 + len(bids),
            troel=troel,
        )
        bids.append(action)
        times[agent] += elapsed
        samples[agent] += n

    declaration = (troel["contract"], troel["declarer"], None) if troel else None
    spec = rules.resolve(bids, dealer, turned, *(declaration or ()))
    if spec and spec["contract"] == "Vraag alleen":
        seat = spec["declarer"]
        agent = (seat - game_seed) % 4
        decision, elapsed, n = _auction_decision(
            configs[agent],
            hands[seat],
            dealer,
            turned,
            bids,
            order,
            seat,
            (game_seed // 4) * 10007 + len(bids),
            phase="ask_alone",
        )
        times[agent] += elapsed
        samples[agent] += n
        next(b for b in bids if b["action"] == "Vraag")["unjoined"] = decision
        if decision["action"] == "Redeal":
            return None, bids, times, samples
    if spec:
        spec["turned_card"] = turned
        spec["forced_card"] = None
        if spec["contract"] in ("Troel", "Troela"):
            name, d = spec["contract"], spec["declarer"]
            partner = rules.forced_partner(hands, name, d)
            declaration = name, d, partner
            spec["leader"] = spec["partner"] = partner
            spec["forced_card"] = rules.forced_card(hands, *declaration)
            spec["trump"] = spec["forced_card"][0]
        spec["declaration"] = declaration
    return spec, bids, times, samples


def play_game(game_index, seed, configs, *, single_deal=False):
    native = strategy.require_native()
    previous_policy = strategy._previous_policy
    try:
        return _play_game(game_index, seed, configs, native, single_deal)
    finally:
        strategy._previous_policy = previous_policy


def _play_game(game_index, seed, configs, native, single_deal):
    block = game_index // 4
    rng = random.Random(seed + block)
    dealer = block % 4
    redeals = 0
    auction_time = [0.0] * 4
    auction_samples = [0] * 4
    while True:
        deck = strategy.DECK[:]
        rng.shuffle(deck)
        hands = {p: set(deck[p * 13 : (p + 1) * 13]) for p in range(4)}
        turned = deck[13 * (dealer + 1) - 1]
        resolved, bids, times, samples = _auction(
            hands, dealer, turned, configs, game_index
        )
        for i in range(4):
            auction_time[i] += times[i]
            auction_samples[i] += samples[i]
        if resolved is not None:
            break
        if single_deal:
            return dict(
                game=game_index + 1,
                shuffle_block=block,
                dealer=dealer,
                turned_card=turned,
                original_hands=[sorted(hands[i]) for i in range(4)],
                bids=bids,
                contract="Redeal",
                score_changes=[0] * 4,
                tricks=[0] * 4,
                played_records=[],
                card_searches=[],
                agent_by_seat=[(seat - game_index) % 4 for seat in range(4)],
            )
        redeals += 1
        dealer = (dealer + 1) % 4
        if redeals >= 50:
            raise RuntimeError(
                "50 consecutive all-pass redeals; bidding policies may be too passive"
            )

    contract = resolved["contract"]
    target = resolved["target"]
    declarer = resolved["declarer"]
    partner = resolved["partner"]
    miserie_players = resolved.get("miserie_players")
    original_hands = [sorted(hands[i]) for i in range(4)]
    refused = []
    players = miserie_players or [declarer]
    exchange = None
    if contract == "Miserie" and dealer in players:
        previous = configs[(dealer - game_index) % 4]["engine"] == "rust_previous"
        requested = native.exchange_request_fast(
            sorted(hands[dealer]),
            dealer,
            turned,
            players,
            seed + block,
            *((True,) if previous else ()),
        )
        if requested:
            hands, exchange = strategy.resolve_request(
                hands, dealer, turned, players, requested
            )
            if not exchange:
                refused.append(
                    (requested, next(p for p in hands if requested in hands[p]))
                )
    exposed = (miserie_players or [declarer]) if contract == "Miserie op tafel" else []
    trump = resolved["trump"]
    leader = resolved["leader"]
    forced = resolved["forced_card"]
    played = set()
    records = []
    voids = {p: set() for p in range(4)}
    tricks = [0] * 4
    card_time = [0.0] * 4
    card_samples = [0] * 4
    card_decisions = [0] * 4
    card_searches = []
    while any(hands.values()):
        trick = []
        for off in range(4):
            seat = (leader + off) % 4
            if not hands[seat]:
                continue
            agent = (seat - game_index) % 4
            config = configs[agent]
            _engine(config)
            legal = strategy.legal_cards(hands[seat], trick, trump)
            compulsory = forced if not records else None
            if compulsory or (config["engine"] == "rust" and len(legal) == 1):
                chosen = compulsory or legal[0]
                elapsed = 0.0
                samples = 0
                card_searches.append(None)
            else:
                rows, search = _timed_search(
                    strategy.recommend,
                    hands[seat],
                    played,
                    records,
                    trick,
                    tricks,
                    seat,
                    leader,
                    trump,
                    voids,
                    contract=contract,
                    target=target,
                    declarer=declarer,
                    partner=partner,
                    miserie_players=miserie_players,
                    samples=1,
                    seed=seed + block * 100003 + len(records),
                    bids=bids,
                    time_budget_seconds=config["budget"],
                    enhanced=config.get("enhanced", False),
                    settlement_tiebreak=config.get("settlement_tiebreak", False),
                    dealer=dealer,
                    turned_card=resolved["turned_card"],
                    declaration=resolved["declaration"],
                    open_hands={p: hands[p] for p in exposed} or None,
                    exchange=exchange,
                    refused=refused,
                )
                elapsed = search["seconds"]
                chosen = rows[0]["card"]
                search["alternatives"] = rows
                card_searches.append(search)
                samples = rows[0]["samples"]
            if chosen not in legal:
                raise AssertionError(f"illegal move {chosen} by {seat}; legal={legal}")
            if trick and chosen[0] != trick[0][1][0]:
                voids[seat].add(trick[0][1][0])
            hands[seat].remove(chosen)
            played.add(chosen)
            records.append((seat, chosen))
            trick.append((seat, chosen))
            card_time[agent] += elapsed
            card_samples[agent] += samples
            card_decisions[agent] += 1
        winner = strategy.trick_winner(trick, trump)
        tricks[winner] += 1
        leader = winner
        if strategy.payouts_fixed(contract, target, tricks, declarer, miserie_players):
            break
    settlement = strategy.score_game(
        contract, target, tricks, declarer, partner, miserie_players=miserie_players
    )
    return {
        "game": game_index + 1,
        "shuffle_block": block,
        "dealer": dealer,
        "original_hands": original_hands,
        "card_searches": card_searches,
        "turned_card": resolved["turned_card"],
        "declaration": resolved["declaration"],
        "miserie_players": miserie_players,
        "exchange": exchange,
        "refused": refused,
        "played_records": records,
        "agent_by_seat": [(seat - game_index) % 4 for seat in range(4)],
        "contract": contract,
        "target": target,
        "declarer": declarer,
        "partner": partner,
        "trump": trump,
        "bids": bids,
        "tricks": tricks,
        "score_changes": settlement["score_changes"],
        "redeals": redeals,
        "auction_time": auction_time,
        "auction_samples": auction_samples,
        "card_time": card_time,
        "card_samples": card_samples,
        "card_decisions": card_decisions,
    }


def run(args):
    configs = lineup(args.baseline, args.bid_multiplier)
    notes = behavior.comparison_notes(configs)
    for label, note in notes.items():
        print(f"{label} · {note}", flush=True)
    if args.games < 1:
        raise ValueError("Provide at least one game")
    totals = defaultdict(int)
    wins = defaultdict(int)
    draws = defaultdict(int)
    games = []
    times = defaultdict(lambda: [0.0, 0.0, 0, 0])
    for i in range(args.games):
        result = play_game(i, args.seed, configs)
        games.append(result)
        for seat in range(4):
            agent = result["agent_by_seat"][seat]
            name = configs[agent]["name"]
            change = result["score_changes"][seat]
            totals[name] += change
            wins[name] += int(change > 0)
            draws[name] += int(change == 0)
            times[name][0] += result["auction_time"][agent]
            times[name][1] += result["card_time"][agent]
            times[name][2] += result["auction_samples"][agent]
            times[name][3] += result["card_samples"][agent]
        if (i + 1) % max(1, args.progress_every) == 0:
            print(
                f"completed {i + 1}/{args.games}: {result['contract']} · tricks={result['tricks']}",
                flush=True,
            )
    summary = []
    for c in configs:
        name = c["name"]
        a = times[name]
        summary.append(
            {
                "agent": name,
                "engine": c["engine"],
                "budget_seconds": c["budget"],
                "bid_budget_seconds": c["bid_budget"],
                "total_points": totals[name],
                "positive_games": wins[name],
                "neutral_games": draws[name],
                "positive_rate": wins[name] / args.games,
                "bid_draws_per_second": round(a[2] / a[0], 1) if a[0] else None,
                "top_card_samples_per_second": round(a[3] / a[1], 1) if a[1] else None,
                "points_per_game": totals[name] / args.games,
                "auction_seconds": round(a[0], 3),
                "card_seconds": round(a[1], 3),
                "auction_samples": a[2],
                "card_samples": a[3],
            }
        )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "schema_version": 4,
                "players": configs,
                "comparison": notes,
                "bid_multiplier": args.bid_multiplier,
                "seed": args.seed,
                "games": games,
                "summary": summary,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if args.games % 4:
        print("Incomplete block. Use a multiple of four games for balanced seats.")
    print(json.dumps(summary, indent=2))
    print(f"saved {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20261227)
    ap.add_argument("--output", default="tournament_four_player_results.json")
    ap.add_argument("--progress-every", type=int, default=1)
    ap.add_argument("--baseline", choices=BASELINES, default="current")
    ap.add_argument("--bid-multiplier", type=float, default=DEFAULT_BID_MULTIPLIER)
    run(ap.parse_args())
