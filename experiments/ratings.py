"""Audit duplicate deals, summarize search effort and fit relative Elo ratings."""

import argparse
import csv
import itertools
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

import rules
import strategy
from experiments import behavior


def load_boards(path):
    with path.open() as stream:
        meta = json.loads(next(stream))
        games = [json.loads(line) for line in stream]
    if len(games) != 4 * meta["boards"] or not games:
        raise ValueError("Incomplete tournament")
    if meta.get("schema_version", 1) >= 3:
        games.sort(key=lambda g: g["game"])
        if [g["game"] for g in games] != list(range(1, len(games) + 1)):
            raise ValueError("Missing or repeated game number")
    boards = []
    for i in range(meta["boards"]):
        games4 = games[4 * i : 4 * i + 4]
        for seat in range(4):
            if sorted(g["agent_by_seat"][seat] for g in games4) != list(range(4)):
                raise ValueError("A player missed a hand")
        for game in games4:
            if game["shuffle_block"] != i or any(
                game[k] != games4[0][k]
                for k in ("dealer", "turned_card", "original_hands")
            ):
                raise ValueError("The deal changed across rotations")
            validate_game(game)
        boards.append(games4)
    return meta, boards


def validate_game(game):
    """Check all four hands, exchanges, turns, legal moves and actual scores."""
    hands = [set(h) for h in game["original_hands"]]
    if (
        any(len(h) != 13 for h in hands)
        or set.union(*hands) != rules.DECK
        or game["turned_card"] not in hands[game["dealer"]]
        or sorted(game["agent_by_seat"]) != list(range(4))
    ):
        raise ValueError("Invalid deal or agent seating")
    if game["contract"] == "Redeal":
        if game["played_records"] or any(game["score_changes"]):
            raise ValueError("Redeal with plays or nonzero scores")
        return
    if (
        not 0 < len(game["played_records"]) <= 52
        or len(game["played_records"]) % 4
        or len(game["card_searches"]) != len(game["played_records"])
    ):
        raise ValueError("Missing card records")
    if game["exchange"]:
        turned, requested, owner = game["exchange"]
        dealer = game["dealer"]
        hands[dealer].remove(turned)
        hands[owner].remove(requested)
        hands[dealer].add(requested)
        hands[owner].add(turned)
    contract = game["contract"]
    d, p = game["declarer"], game["partner"]
    leader = (game["dealer"] + 1) % 4
    if contract in ("Troel", "Troela"):
        leader = p
        forced = rules.forced_card(dict(enumerate(hands)), contract, d, p)
        if game["played_records"][0][1] != forced:
            raise ValueError("Invalid forced opening")
    elif contract.startswith(("Solo", "Abondance")):
        leader = d
    trick = []
    won = [0] * 4
    for i, (seat, card) in enumerate(game["played_records"]):
        legal = strategy.legal_cards(hands[seat], trick, game["trump"])
        if seat != (leader + len(trick)) % 4 or card not in legal:
            raise ValueError("Illegal recorded play")
        if (
            game["card_searches"][i] is None
            and len(legal) > 1
            and not (i == 0 and contract in ("Troel", "Troela"))
        ):
            raise ValueError("Missing search for a non-forced play")
        hands[seat].remove(card)
        trick.append((seat, card))
        if len(trick) == 4:
            leader = strategy.trick_winner(trick, game["trump"])
            won[leader] += 1
            trick = []
    scores = strategy.score_game(
        contract, game["target"], won, d, p, game["miserie_players"]
    )
    if won != game["tricks"] or scores["score_changes"] != game["score_changes"]:
        raise ValueError("Incorrect result")


def board_scores(board):
    points = [0] * 4
    wins = [0] * 4
    for game in board:
        for i, score in zip(game["agent_by_seat"], game["score_changes"], strict=True):
            points[i] += score
            wins[i] += int(score > 0)
    return points, wins


def elo(totals):
    """Bradley–Terry fit to all six pairwise comparisons per independent board.

    Each pair has one extra draw for finite estimates even in a sweep.
    The mean rating is fixed to 1500. Batch fitting avoids ordering effects.
    """
    games = len(totals) + 1
    observed = [
        1.5
        + sum(
            (x[i] > x[j]) + 0.5 * (x[i] == x[j])
            for x in totals
            for j in range(4)
            if j != i
        )
        for i in range(4)
    ]
    rating = [0.0] * 4
    for _ in range(500):
        predicted = [
            sum(1 / (1 + math.exp(rating[j] - rating[i])) for j in range(4) if j != i)
            for i in range(4)
        ]
        residual = [observed[i] / games - predicted[i] for i in range(4)]
        if max(map(abs, residual)) < 1e-9:
            break
        rating = [a + b for a, b in zip(rating, residual, strict=True)]
    return [1500 + r * 400 / math.log(10) for r in rating]


def interval(values, samples=4000):
    """Percentile interval resampling whole paired boards, never single tricks."""
    rng = random.Random(20261227)
    means = sorted(fmean(rng.choices(values, k=len(values))) for _ in range(samples))
    return fmean(values), means[int(samples * 0.025)], means[int(samples * 0.975)]


def collect(boards):
    steps = defaultdict(list)
    forecasts = defaultdict(list)
    for board in boards:
        for game in board:
            agents = game["agent_by_seat"]
            seen = set()
            for n, bid in enumerate(game["bids"], 1):
                seat = bid["seat"]
                player = agents[seat]
                row = bid["analysis"]
                steps["All bids", player].append(row)
                steps[f"Auction turn {n}", player].append(row)
                if seat not in seen:
                    steps["First bid", player].append(row)
                    forecasts[player].append((row, game["score_changes"][seat]))
                    seen.add(seat)
                else:
                    steps["Rebid", player].append(row)
                if "unjoined" in bid:
                    decision = bid["unjoined"]["analysis"]
                    steps["Unjoined Vraag", player].append(decision)
                    steps["All bids", player].append(decision)
            for index, ((seat, _), row) in enumerate(
                zip(game["played_records"], game["card_searches"], strict=True)
            ):
                if row is not None:
                    player = agents[seat]
                    steps["All plays", player].append(row)
                    steps[f"Card {index + 1}", player].append(row)
                    steps[f"Trick {index // 4 + 1}", player].append(row)
    return steps, forecasts


def export_steps(path, meta, boards):
    """Provide one row per player per auction turn or play position."""
    steps, _ = collect(boards)
    with path.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "stage",
                "index",
                "trick",
                "position",
                "player",
                "decisions",
                "mean_ms",
                "mean_draws",
                "mean_evaluations",
                "mean_options",
                "mean_tree_visits",
            ]
        )
        last_bid = max(len(g["bids"]) for b in boards for g in b)
        stages = [("Auction turn", last_bid), ("Unjoined Vraag", 1), ("Card", 52)]
        for stage, n in stages:
            for index in range(1, n + 1):
                key = stage if stage == "Unjoined Vraag" else f"{stage} {index}"
                for player, config in enumerate(meta["players"]):
                    data = steps[key, player]
                    trick, pos = divmod(index - 1, 4)
                    summary = [
                        round(fmean(row[field] for row in data) * scale, 3)
                        if data
                        else None
                        for field, scale in [
                            ("seconds", 1000),
                            ("draws", 1),
                            ("evaluations", 1),
                            ("options", 1),
                        ]
                    ]
                    if data and all(row.get("tree_visits") is not None for row in data):
                        summary.append(
                            round(fmean(row["tree_visits"] for row in data), 3)
                        )
                    else:
                        summary.append(None)
                    writer.writerow(
                        [
                            stage,
                            index,
                            trick + 1 if stage == "Card" else None,
                            pos + 1 if stage == "Card" else None,
                            config["name"],
                            len(data),
                            *summary,
                        ]
                    )


def _contract_bid(game, seat):
    """Match the decision that fixed the contract, before any cards were played."""
    name = game["contract"]
    action = name
    if name == "Vraag + meegaan":
        seat, action = game["partner"], "Meegaan"
    elif name == "Vraag alleen":
        action = "Vraag"
    elif name in ("Troel", "Troela"):
        action = "Pass"
    bid = next(
        (
            b
            for b in reversed(game["bids"])
            if b["seat"] == seat and b["action"] == action
        ),
        {},
    )
    if name == "Vraag alleen":
        bid = bid.get("unjoined", {})
        if bid.get("action") != name:
            return {}
    return bid.get("analysis", {})


def _mean_forecast(rows, key, fmt):
    values = [r[key] for r in rows if r.get(key) is not None]
    if not values:
        return "—"
    coverage = f" ({len(values)}/{len(rows)})" if len(values) < len(rows) else ""
    return format(fmean(values), fmt) + coverage


def contract_forecasts(boards, players=None):
    outcomes = defaultdict(list)
    for board in boards:
        for game in board:
            name = game["contract"]
            if name == "Redeal":
                continue
            for seat in game.get("miserie_players") or [game["declarer"]]:
                tricks = game["tricks"][seat]
                if game.get("partner") is not None:
                    tricks += game["tricks"][game["partner"]]
                made = (
                    tricks == game["target"]
                    if name in rules.MULTI
                    else tricks >= game["target"]
                )
                label = name
                if players:
                    actor = game["partner"] if name == "Vraag + meegaan" else seat
                    label += " · " + players[game["agent_by_seat"][actor]]["name"]
                outcomes[label].append(
                    (_contract_bid(game, seat), made, game["score_changes"][seat])
                )
    if not outcomes:
        return []
    lines = [
        "",
        "### Played contracts by bidder" if players else "### Played contracts",
        "",
        "Count each partnership once and independent declarers separately. Forecasts are conditional on the contract standing, using the joiner for a partnership Vraag, the final acceptance for Vraag alone and the caller’s pass for Troel or Troela. Points are per declaring seat. Actuals cover all attempts. Partial forecast coverage appears in parentheses. A dash means no estimate.",
        "",
        "| Contract | Attempts | Forecast success | Made | Actual success | Forecast points | Actual points |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, records in sorted(outcomes.items()):
        predictions, successes, points = zip(*records, strict=True)
        chance = _mean_forecast(predictions, "contract_probability", ".1%")
        score = _mean_forecast(predictions, "contract_expected_score", "+.2f")
        lines.append(
            f"| {name} | {len(records)} | {chance} | {sum(successes)} | {fmean(successes):.1%} | {score} | {fmean(points):+.2f} |"
        )
    return lines


def vraag_funnel(boards):
    counts = Counter()
    declined = []
    for board in boards:
        for game in board:
            bids = game["bids"]
            asker = next((b for b in bids if b["action"] == "Vraag"), None)
            contract = game["contract"]
            if not asker:
                counts["passed"] += contract == "Redeal"
                continue
            counts["asked"] += 1
            if any(b["action"] == "Meegaan" for b in bids):
                counts["joined"] += 1
                counts["together"] += contract == "Vraag + meegaan"
            elif contract == "Redeal":
                alternatives = asker.get("unjoined", {}).get("alternatives", [])
                declined.append(
                    next((b for b in alternatives if b["action"] == "Vraag alleen"), {})
                )
            elif contract == "Vraag alleen":
                counts["alone"] += 1
            else:
                counts["overcalled"] += 1
    lines = [
        "",
        "### Vraag and redeals",
        "",
        f"{counts['asked']} asks. {counts['joined']} joined ({counts['together']} played together, {counts['joined'] - counts['together']} overcalled). "
        f"{counts['overcalled']} overcalled before a join. {counts['alone'] + len(declined)} reached the solo decision ({counts['alone']} accepted, {len(declined)} declined).",
        "",
        f"Redeals scored zero. {counts['passed']} all-pass and {len(declined)} declined Vraag.",
    ]
    if declined:
        chance = _mean_forecast(declined, "contract_probability", ".1%")
        score = _mean_forecast(declined, "contract_expected_score", "+.2f")
        lines.append(
            f"The declined solo alternatives had estimated success {chance} and estimated points {score}."
        )
    return lines


def timing_report(meta, steps):
    lines = [
        "",
        "### Decision timing",
        "",
        "Include unjoined Vraag in bids. Count any measured time above the budget as an overrun. Exclude skipped plays.",
        "",
        "| Player | Stage | Searches | Budget ms | Mean ms | Over budget | Largest excess ms |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for i, player in enumerate(meta["players"]):
        for stage in ("All bids", "All plays"):
            searches = steps[stage, i]
            if not searches:
                continue
            nominal = player.get("bid_budget") if stage == "All bids" else None
            budgets = [
                s.get("budget_seconds", nominal or player["budget"]) for s in searches
            ]
            elapsed = [s["seconds"] for s in searches]
            excess = [max(0, t - b) for t, b in zip(elapsed, budgets, strict=True)]
            lines.append(
                f"| {player['name']} | {stage} | {len(searches)} | {1000 * fmean(budgets):.1f} | {1000 * fmean(elapsed):.2f} | {sum(e > 0 for e in excess)} | {1000 * max(excess):.2f} |"
            )
    return lines


def replay_changes(game):
    """Replace the quick policy with one more actual card at each step.

    The prefix order matters. This is a hindsight diagnostic on recorded
    deals, never an estimator of the quality of an isolated move.
    """
    core = strategy.require_native()
    name = game["contract"]
    if name not in rules.MULTI:
        raise ValueError("This diagnostic requires independent declarers")
    primary = game["declarer"]
    multi = game["miserie_players"]
    players = multi or [primary]
    target = game["target"]
    # Reconstruct the playing hands after any dealer exchange.
    hands = {seat: list(cards) for seat, cards in enumerate(game["original_hands"])}
    if game.get("exchange"):
        turned, requested, owner = game["exchange"]
        dealer = game["dealer"]
        hands[dealer].remove(turned)
        hands[owner].remove(requested)
        hands[dealer].append(requested)
        hands[owner].append(turned)
    leader = (game["dealer"] + 1) % 4
    first = strategy.rollout(
        hands,
        leader,
        None,
        declarer=primary,
        contract=name,
        target=target,
        miserie_players=multi,
    )
    previous = first
    won = [0] * 4
    trick = []
    changes = Counter()
    for seat, card in game["played_records"]:
        after = core.evaluate_candidates_fast(
            [hands],
            [card],
            seat,
            trick,
            won,
            leader,
            None,
            primary,
            None,
            name,
            target,
            multi,
        )[0][0]
        for player in players:
            role = (
                "self" if player == seat else "other" if seat in players else "defense"
            )
            changes[role] += (after[player] == target) - (previous[player] == target)
        previous = after
        trick.append((seat, card))
        hands[seat].remove(card)
        if len(trick) == 4:
            leader = strategy.trick_winner(trick, None)
            won[leader] += 1
            trick = []
    if won != game["tricks"] or any(
        (won[p] == target) != (previous[p] == target) for p in players
    ):
        raise ValueError("Replay does not reach the recorded outcome")
    start = sum(first[p] == target for p in players)
    finish = sum(won[p] == target for p in players)
    return len(players), start, finish, changes


def replay_report(boards):
    lines = [
        "",
        "## Replay on the actual hands",
        "",
        "Keep each final contract and the hands used in play. Start with the previous Rust quick policy for every card. Substitute the recorded plays in order, completing the rest with the quick policy after each substitution. The last three columns count net changes in successful declarations when the indicated player acted. They sum to recorded successes minus replay successes. These changes depend on order and include interactions between moves.",
        "",
        "| Contract | Attempts | Quick policy | Recorded | Own plays | Other declarers | Defenders |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in sorted(rules.MULTI):
        count = start = finish = 0
        totals = Counter()
        for board in boards:
            for game in board:
                if game["contract"] == name:
                    n, quick, actual, changes = replay_changes(game)
                    count += n
                    start += quick
                    finish += actual
                    totals.update(changes)
        if count:
            lines.append(
                f"| {name} | {count} | {start} ({start / count:.1%}) | {finish} ({finish / count:.1%}) | {totals['self']:+} | {totals['other']:+} | {totals['defense']:+} |"
            )
    return lines


def report(meta, boards, *, replay=False):
    names = [p["name"] for p in meta["players"]]
    results = [board_scores(board) for board in boards]
    points, wins = zip(*results, strict=True)
    ratings = elo(points)
    steps, forecasts = collect(boards)
    games = 4 * len(boards)
    contracts = Counter(g["contract"] for b in boards for g in b)
    rows = [
        "# Duplicate Wiezen tournament",
        "",
        f"{len(boards)} shuffles × four rotations = {games} auctions. Each player held each hand once per shuffle, with the same dealer and turned card. Opponent order cycles across six blocks. All 24 seat assignments occur once per six shuffles. Unplayed deals score zero.",
        "",
        f"Seed {meta['seed']}, {meta['workers']} concurrent games, {meta['rayon_threads']} Rayon worker per game. Player names show card budgets. The nominal bidding multiplier is {meta.get('bid_multiplier', 1):g}×. Search evaluates settlements through trick 13 or stops once all payouts are fixed. The timing report includes scheduling and Python overhead.",
        "",
        *(
            f"**{label}** · {note}\n"
            for label, note in behavior.match_notes(meta).items()
        ),
        "## Results",
        "",
        "| Player | Points | Points per deal | Positive | Neutral | Negative | Positive rate | Relative Elo |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, name in enumerate(names):
        score = sum(x[i] for x in points)
        positive = sum(x[i] for x in wins)
        zero = sum(
            g["score_changes"][g["agent_by_seat"].index(i)] == 0
            for b in boards
            for g in b
        )
        rows.append(
            f"| {name} | {score:+} | {score / games:+.2f} | {positive} | {zero} | {games - positive - zero} | {positive / games:.1%} | {ratings[i]:.1f} |"
        )
    rows.extend(
        [
            "",
            "The win rate counts positive personal settlements. A player can gain points while defending. Relative Elo uses each player's summed points over the four rotations of a shuffle. Compare all six pairs on that sum, awarding half for ties. Fit a Bradley–Terry model with one extra draw per pair, centered on 1500. These are provisional ratings within this field. Do not compare separate pools without shared opponents.",
            "",
            "## Paired comparisons",
            "",
            "Differences are the first player minus the second. Intervals are 95% percentile bootstrap intervals from 4,000 resamples of complete shuffles. The last column compares four-game totals by shuffle.",
            "",
            "| Comparison | Points per deal [interval] | Positive rate difference in percentage points [interval] | Boards won / tied / lost |",
            "|---|---:|---:|---:|",
        ]
    )

    def estimate(values):
        avg, lo, hi = interval(values)
        return f"{avg:+.2f} [{lo:+.2f}, {hi:+.2f}]"

    for i, j in itertools.combinations(range(4), 2):
        if i < 2 <= j:
            i, j = j, i
        delta = [(x[i] - x[j]) / 4 for x in points]
        rate = [25 * (x[i] - x[j]) for x in wins]
        rows.append(
            f"| {names[i]} vs {names[j]} | {estimate(delta)} | {estimate(rate)} | {sum(d > 0 for d in delta)} / {delta.count(0)} / {sum(d < 0 for d in delta)} |"
        )
    if all(
        p["engine"] == "rust" and not p.get("enhanced") and not p.get("contract_ranks")
        for p in meta["players"]
    ) and [p["budget"] for p in meta["players"]] == [0.1, 0.25, 0.1, 0.25]:
        # Each pair has eight observations per shuffle. Keep all eight together.
        def difference(board):
            return board[1] + board[3] - board[0] - board[2]

        rows.extend(
            [
                "",
                "### Same engine at both time budgets",
                "",
                "Both replicas pooled, 250 ms minus 100 ms card budgets with corresponding bid budgets, resampling whole shuffles.",
                "",
                f"Points per deal {estimate([difference(b) / 8 for b in points])}. "
                f"Positive rate in percentage points {estimate([100 * difference(b) / 8 for b in wins])}.",
            ]
        )
    rows.extend(
        [
            "",
            "## Auction forecasts",
            "",
            "Each player's first bid is compared with their eventual score. Lower mean absolute point error and lower Brier score for a positive result are better. These measure forecasting against actual play, which also depends on opponents and later decisions. They cannot isolate bidding strength.",
            "",
            "| Player | Forecasts | Mean absolute point error | Brier score |",
            "|---|---:|---:|---:|",
        ]
    )

    def append_forecasts(group):
        for i, name in enumerate(names):
            pairs = [
                (r, v)
                for r, v in group[i]
                if r.get("expected_score") is not None
                and r.get("positive_probability") is not None
            ]
            if not pairs:
                rows.append(f"| {name} | 0 | — | — |")
                continue
            mae = fmean(abs(row["expected_score"] - v) for row, v in pairs)
            brier = fmean(
                (row["positive_probability"] - (v > 0)) ** 2 for row, v in pairs
            )
            rows.append(f"| {name} | {len(pairs)} | {mae:.2f} | {brier:.4f} |")

    append_forecasts(forecasts)
    rows.extend(
        [
            "",
            "### Opening bidder only",
            "",
            "These decisions start from identical bidding information for all four agents on each shuffle. No ordinary bid has yet been made. The selected actions and the actual continuation can still differ.",
            "",
            "| Player | Forecasts | Mean absolute point error | Brier score |",
            "|---|---:|---:|---:|",
        ]
    )
    opening = defaultdict(list)
    for board in boards:
        for game in board:
            first = game["bids"][0]
            seat = first["seat"]
            opening[game["agent_by_seat"][seat]].append(
                (first["analysis"], game["score_changes"][seat])
            )
    append_forecasts(opening)
    rows.extend(contract_forecasts(boards))
    rows.extend(vraag_funnel(boards))
    if meta.get("schema_version", 1) >= 3:
        retried = [
            g["game"] for board in boards for g in board if g.get("timeout_retry")
        ]
        if retried:
            rows.extend(
                [
                    "",
                    f"After a timeout these games restarted at the original clocks, with only the completed attempt counted in scores and timings. Game numbers {sorted(retried)}.",
                ]
            )
        retries = [
            (stage, r["failed_attempt_seconds"])
            for stage in ("All bids", "All plays")
            for i in range(4)
            for r in steps[stage, i]
            if "failed_attempt_seconds" in r
        ]
        if retries:
            bids = sum(stage == "All bids" for stage, _ in retries)
            rows.extend(
                [
                    "",
                    f"Retried {bids} bid and {len(retries) - bids} card decisions at the same clock and seed. The incomplete attempts used {sum(s for _, s in retries):.2f} seconds across workers, excluded from completed decision metrics. Earlier decisions were retained.",
                ]
            )
        if any(p.get("contract_ranks") for p in meta["players"]):
            rows.extend(
                [
                    "",
                    "### Consecutive cards",
                    "",
                    "Counts cover searched table decisions. A grouped card keeps its representative's estimate and uses zero extra evaluations. Inner searches also group cards.",
                    "",
                    "| Player | Legal cards | Representatives | Grouped | All choices in one run |",
                    "|---|---:|---:|---:|---:|",
                ]
            )
            for i, name in enumerate(names):
                cards = steps["All plays", i]
                legal = sum(r["options"] for r in cards)
                kept = sum(r["representatives"] for r in cards)
                one = sum(r["representatives"] == 1 for r in cards)
                rows.append(f"| {name} | {legal} | {kept} | {legal - kept} | {one} |")
        rows.extend(behavior.report(names, boards))
    if any(p.get("enhanced") or p.get("contract_ranks") for p in meta["players"]):

        def advantage(totals):
            return [(b[2] + b[3] - b[0] - b[1]) / 8 for b in totals]

        rows.extend(
            [
                "",
                "## Paired A/B audit",
                "",
                f"Both clocks pooled, B minus A in points per seat per game {estimate(advantage(points))}. Positive rate difference in percentage points {estimate([100 * x for x in advantage(wins)])}. Intervals resample whole boards.",
            ]
        )
        rows.extend(behavior.comparison_report(boards, meta["players"]))
        rows.extend(contract_forecasts(boards, meta["players"]))
    if meta.get("schema_version", 1) >= 4:
        played = [g for board in boards for g in board if g["contract"] != "Redeal"]
        lengths = [sum(g["tricks"]) for g in played]
        saved = sum(13 - n for n in lengths)
        rows.extend(
            [
                "",
                "### Settlement and work",
                "",
                f"{sum(n < 13 for n in lengths)} of {len(played)} played games ended early, skipping {saved} tricks ({saved * 4} card entries). Redeals are excluded. Both players share this stopping rule. Visits include repeated positions and incomplete sweeps. Rates divide total visits by measured search time.",
                "",
                "| Player | Stage | Searches | Total visits | Visits per search | Visits per second |",
                "|---|---|---:|---:|---:|---:|",
            ]
        )
        for i, name in enumerate(names):
            for phase in ("All bids", "All plays"):
                data = steps[phase, i]
                if not data or any(s.get("tree_visits") is None for s in data):
                    continue
                count = sum(s["tree_visits"] for s in data)
                seconds = sum(s["seconds"] for s in data)
                if seconds:
                    rows.append(
                        f"| {name} | {phase} | {len(data)} | {count:,} | {count / len(data):,.0f} | {count / seconds:,.0f} |"
                    )
    rows.extend(timing_report(meta, steps))
    if replay:
        rows.extend(replay_report(boards))
    phases = [
        "All bids",
        "First bid",
        "Rebid",
        "Unjoined Vraag",
        "All plays",
        *(f"Trick {n}" for n in range(1, 14)),
    ]
    rows.extend(
        [
            "",
            "## Search effort per decision",
            "",
            "A draw is one sampled hidden deal. Evaluations count all tested actions on those draws, including continuations ending in a redeal. Early pruning reduces evaluations. A dash indicates no searches. Forced Troel and Troela openings use no search and are excluded. Single-option searches still count. Late-game draws can repeat the same remaining deal.",
        ]
    )
    if meta.get("skip_single_card"):
        skipped = ", ".join(meta["skip_single_card"])
        rows.extend(
            [
                "",
                f"The {skipped} agents skip the search when only one card is legal. Skipped plays remain in the game log and are excluded from search averages.",
            ]
        )
    rows.extend(
        [
            "",
            "### Decisions with multiple options",
            "",
            "Rates divide total work by measured decision time. Evaluations count root action and deal pairs. Tree visits count every card position traversed in private trials, including repeats. Distinct states and cache hits are unmeasured.",
            "",
            "| Player | Stage | Decisions | Deals per decision | Root evaluations per decision | Root evaluations per second |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for i, name in enumerate(names):
        for phase in ("All bids", "All plays"):
            searches = [s for s in steps[phase, i] if s["options"] > 1]
            seconds = sum(s["seconds"] for s in searches)
            if seconds:
                n = len(searches)
                draws = sum(s["draws"] for s in searches)
                count = sum(s["evaluations"] for s in searches)
                rows.append(
                    f"| {name} | {phase} | {n} | {draws / n:,.1f} | {count / n:,.1f} | {count / seconds:,.1f} |"
                )

    for key, label in (
        ("draws", "Mean hidden deals sampled"),
        ("evaluations", "Mean candidate evaluations"),
        ("tree_visits", "Mean private tree visits"),
        ("seconds", "Mean milliseconds"),
        (None, "Decisions counted"),
    ):
        rows.extend(
            [
                "",
                f"### {label}",
                "",
                "| Phase | " + " | ".join(names) + " |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for phase in phases:
            cells = []
            for i in range(4):
                data = steps[phase, i]
                if key is None:
                    cells.append(str(len(data)))
                elif data and all(r.get(key) is not None for r in data):
                    value = fmean(r[key] for r in data) * (
                        1000 if key == "seconds" else 1
                    )
                    cells.append(f"{value:,.1f}")
                else:
                    cells.append("—")
            rows.append("| " + phase + " | " + " | ".join(cells) + " |")
    rows.extend(
        [
            "",
            "## Final contracts",
            "",
            *(f"- {k} · {v}" for k, v in contracts.most_common()),
        ]
    )
    return "\n".join(rows) + "\n"


def summarize(path):
    """Validate all rotations before publishing a post-match analysis."""
    meta, boards = load_boards(path)
    text = report(meta, boards)
    with path.with_suffix(".report.md").open("x", encoding="utf-8") as out:
        out.write(text)
    export_steps(path.with_suffix(".steps.csv"), meta, boards)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument(
        "--steps", type=Path, help="Fresh CSV path for every bid and card position"
    )
    parser.add_argument(
        "--comparisons",
        type=Path,
        help="Fresh CSV of shared A/B decisions and estimates by option",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Compare the previous Rust quick policy with actual play on independent contracts",
    )
    args = parser.parse_args()
    metadata, boards = load_boards(args.results)
    if args.steps:
        export_steps(args.steps, metadata, boards)
    if args.comparisons:
        records = iter(behavior.comparisons(boards, metadata["players"]))
        first = next(records, None)
        if first is None:
            parser.error("No matched A/B options in this log")
        with args.comparisons.open("x", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=first.keys())
            writer.writeheader()
            writer.writerow(first)
            writer.writerows(records)
    print(report(metadata, boards, replay=args.replay), end="")
