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
            yield ("Bid", seat, tuple(prefix)), action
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
            yield ("Card", seat, context, tuple(played)), card
        played.append((seat, card))


def differences(boards):
    counts = defaultdict(Counter)
    for board in boards:
        shared = defaultdict(list)
        for game in board:
            for key, choice in decisions(game):
                agent = game["agent_by_seat"][key[1]]
                shared[key].append((agent, choice))
        for key, entries in shared.items():
            for (i, x), (j, y) in combinations(sorted(entries), 2):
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
