"""Descriptive comparisons using recorded actions only. No engine replay."""

from collections import Counter, defaultdict
from itertools import combinations
from statistics import fmean


def decisions(game):
    """Use only the public prefix as a key within the same duplicate board."""
    prefix = []
    for bid in game["bids"]:
        seat = bid["seat"]
        action = bid["action"], bid.get("trump"), bid.get("joins")
        if bid["analysis"]["options"] > 1:
            yield ("Bid", seat, tuple(prefix)), action, bid
        prefix.append((seat, action))
    if game["contract"] == "Redeal":
        return
    context = (
        tuple(prefix),
        game["contract"],
        tuple(game["exchange"] or ()),
        tuple(map(tuple, game.get("refused") or ())),
    )
    played = []
    for play, search in zip(game["played_records"], game["card_searches"], strict=True):
        seat, card = play
        if search and search["options"] > 1:
            yield ("Card", seat, context, tuple(played)), card, search
        played.append((seat, card))


def matched(boards):
    """Match only while the same seat has the same information on this board."""
    for board in boards:
        shared = defaultdict(list)
        for game in board:
            for key, choice, decision in decisions(game):
                agent = game["agent_by_seat"][key[1]]
                shared[key].append((agent, choice, decision, game))
        for key, entries in shared.items():
            for left, right in combinations(sorted(entries, key=lambda r: r[0]), 2):
                yield key, left, right


def differences(boards):
    counts = defaultdict(Counter)
    for key, (i, x, *_), (j, y, *_) in matched(boards):
        counts[i, j][key[0]] += 1
        counts[i, j][key[0] + " changed"] += int(x != y)
    return counts


def report(names, boards):
    bids = [Counter() for _ in names]
    roles = [Counter() for _ in names]
    passes = defaultdict(list)
    choices = defaultdict(list)
    for board in boards:
        for game in board:
            agents = game["agent_by_seat"]
            if game["contract"] != "Redeal":
                declaring = set(game["miserie_players"] or [game["declarer"]])
                if game["partner"] is not None:
                    declaring.add(game["partner"])
                for p, agent in enumerate(agents):
                    role = "declare" if p in declaring else "defend"
                    roles[agent][role] += 1
                    roles[agent][role + " points"] += game["score_changes"][p]
            standing = game["declaration"][0] if game.get("declaration") else "No bid"
            for bid in game["bids"]:
                p = bid["seat"]
                action = bid["action"]
                bids[agents[p]][action] += 1
                actual = game["score_changes"][p]
                value = bid["analysis"]["expected_score"]
                if action == "Pass":
                    passes[standing].append((value, actual))
                else:
                    standing = action
                    alternative = next(
                        r for r in bid["alternatives"] if r["action"] == "Pass"
                    )
                    choices[action].append(
                        (value, alternative["expected_score"], actual)
                    )
    rows = [
        "",
        "## How the players differed",
        "",
        "Counts include rebids. A high bid can be displaced. Declaration and defense points use only the final roles, excluding redeals. Each partnership member counts once.",
        "",
        "| Player | Pass | Vraag | Join | Piccolo | Closed | Open | Abondance | Solo incl. slim | Declared | Points declaring | Defended | Points defending |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, b, r in zip(names, bids, roles, strict=True):
        abondance = sum(n for a, n in b.items() if a.startswith("Abondance"))
        rows.append(
            f"| {name} | {b['Pass']} | {b['Vraag']} | {b['Meegaan']} | {b['Piccolo']} | {b['Miserie']} | {b['Miserie op tafel']} | {abondance} | {b['Solo'] + b['Solo slim']} | {r['declare']} | {r['declare points']:+} | {r['defend']} | {r['defend points']:+} |"
        )
    rows.extend(
        [
            "",
            "### Same decisions on the same hand",
            "",
            "Count disagreements over shared decisions with multiple legal options. Require the same board, seat and bid history. For play also require the same final contract, exchange, refusals and preceding cards. Count different trump choices as different bids. Exclude the separate unjoined decision. Once histories diverge subsequent decisions no longer match.",
            "",
            "| Pair | Different bids / shared | Different cards / shared |",
            "|---|---:|---:|",
        ]
    )
    pairs = differences(boards)
    for i, j in combinations(range(len(names)), 2):
        c = pairs[i, j]
        rows.append(
            f"| {names[i]} vs {names[j]} | {c['Bid changed']} / {c['Bid']} | {c['Card changed']} / {c['Card']} |"
        )
    rows.extend(
        [
            "",
            "### Passing and alternatives",
            "",
            "Means are signed seat points across decisions, including subsequent overcalls and redeals. A rebid can contribute the same final score again. Compare actual points only with the action taken. An unchosen Pass has no observed outcome.",
            "",
            "| Standing bid when passing | Passes | Pass forecast | Actual |",
            "|---|---:|---:|---:|",
        ]
    )
    for action, observed in sorted(passes.items()):
        pred, actual = zip(*observed, strict=True)
        rows.append(
            f"| {action} | {len(actual)} | {fmean(pred):+.2f} | {fmean(actual):+.2f} |"
        )
    rows.extend(
        [
            "",
            "A negative chosen estimate means the bidder expected a loss even on the selected bid. A negative Pass estimate alone does not establish that the bid was an attempt to avoid a loss.",
            "",
            "| Selected bid | Count | Pass below zero | Both below zero | Pass EV | Chosen EV | Actual |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for action, observed in sorted(choices.items()):
        chosen, alternative, actual = zip(*observed, strict=True)
        rows.append(
            f"| {action} | {len(actual)} | {sum(p < 0 for p in alternative)} | {sum(p < 0 and c < 0 for c, p, _ in observed)} | {fmean(alternative):+.2f} | {fmean(chosen):+.2f} | {fmean(actual):+.2f} |"
        )
    return rows


def _option(row):
    if "card" in row:
        return row["card"]
    return " ".join(filter(None, (row["action"], row.get("trump"))))


def policy(player):
    """Version 4 logs used enhanced alone to distinguish A and B."""
    return player.get("enhanced", False), player.get("settlement_tiebreak", False)


def comparisons(boards, players):
    """One row per shared option, including bids B dropped after screening."""
    for key, (i, x, left, g), (j, y, right, h) in matched(boards):
        if players[i]["budget"] != players[j]["budget"] or policy(players[i]) == policy(
            players[j]
        ):
            continue
        a, b = (d["alternatives"] for d in (left, right))
        other = {_option(r): r for r in b}
        for row in a:
            name = _option(row)
            r = other[name]
            yield dict(
                board=g["shuffle_block"] + 1,
                game_a=g["game"],
                game_b=h["game"],
                seat=key[1],
                ms=round(1000 * players[i]["budget"]),
                phase=key[0],
                turn=len(key[-1]) + 1,
                changed=x != y,
                choice_a=_option(a[0]),
                choice_b=_option(b[0]),
                option=name,
                ev_a=row["expected_score"],
                ev_b=r["expected_score"],
                initial_b=r.get("initial_score"),
                confirmed_b=r.get("confirmed"),
                made_a=row.get("contract_probability"),
                made_b=r.get("contract_probability"),
                samples_a=row["samples"],
                samples_b=r["samples"],
                effective_b=r["effective_samples"],
                result_a=g["score_changes"][key[1]],
                result_b=h["score_changes"][key[1]],
            )


def comparison_report(boards, players):
    by_clock = defaultdict(list)
    for r in comparisons(boards, players):
        if (
            r["phase"] == "Bid"
            and r["changed"]
            and r["option"] in (r["choice_a"], r["choice_b"], "Pass")
        ):
            by_clock[r["ms"], r["option"] == "Pass"].append(r)
    rows = [
        "",
        "### Same hand and clock, different bids",
        "",
        "Averages below cover only disagreements. Both evaluate Pass on the same seat and public prefix. B's estimate for A's bid may be from its initial screen. Actual scores include all subsequent differences in play.",
        "",
        "| Clock | Disagreements | Pass EV A | Pass EV B | A pick EV A | A pick EV B | B pick EV A | B pick EV B | Actual A | Actual B |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for ms in sorted({k[0] for k in by_clock}):
        passes = by_clock[ms, True]
        all_rows = passes + by_clock[ms, False]
        cells = []
        for choice in (None, "choice_a", "choice_b"):
            selected = (
                [r for r in all_rows if r["option"] == r[choice]] if choice else passes
            )
            cells.extend(fmean(r[f"ev_{side}"] for r in selected) for side in "ab")
        cells.extend(fmean(r[f"result_{side}"] for r in passes) for side in "ab")
        rows.append(
            f"| {ms} ms | {len(passes)} | "
            + " | ".join(f"{n:+.2f}" for n in cells)
            + " |"
        )
    rows.extend(
        [
            "",
            "### Fresh bid estimates",
            "",
            "Re-evaluate the highest initial estimate on new deals. Ties at the top count as retained. Effective deals adjust the final choice's sample size for unequal weights.",
            "",
            "| Player | Rechecks | Changed leader | Initial leader EV | Same bid rechecked | Final choice EV | Deals | Effective deals |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for i, player in enumerate(players):
        trials = []
        for board in boards:
            for g in board:
                for bid in g["bids"]:
                    ranks = bid["alternatives"]
                    if g["agent_by_seat"][bid["seat"]] != i or not ranks[0].get(
                        "confirmed"
                    ):
                        continue
                    first = max(
                        (r for r in ranks if r["confirmed"]),
                        key=lambda r: r["initial_score"],
                    )
                    top = ranks[0]
                    trials.append(
                        (
                            first["initial_score"] > top["initial_score"],
                            first["initial_score"],
                            first["expected_score"],
                            top["expected_score"],
                            top["samples"],
                            top["effective_samples"],
                        )
                    )
        if trials:
            changed, initial, again, chosen, n, eff = map(
                fmean, zip(*trials, strict=True)
            )
            rows.append(
                f"| {player['name']} | {len(trials)} | {changed:.1%} | {initial:+.2f} | {again:+.2f} | {chosen:+.2f} | {n:.1f} | {eff:.1f} |"
            )
    return rows
