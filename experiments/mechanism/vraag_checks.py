"""Audit the native Vraag assessment wire without reconstructing prices or dealing cards."""

import re
from collections import Counter
from itertools import combinations

from experiments.ordered_measure import check

from . import vraag_panel as panel
from .panel import GENERATORS
from .vraag_forecasts import fields, forecasts, proposal

ARMS = "AICB"
WORK = ("visits", "worlds", "invite", "accept", "attempts", "fallbacks")
HEX = re.compile("[0-9a-f]{16}")


def history(rows, case, view, price):
    index, phase, obs, actor, n, j0, k0 = fields(rows, "case")
    check(
        (int(index), phase, int(actor)) == (case, "Auction", view["actor"])
        and HEX.fullmatch(obs)
        and obs == view.get("observation", obs),
        "Changed later view",
    )
    k = menu = 0
    target = ("-", "-")
    identities = []
    for j, (seat, action, legal) in enumerate(view["events"]):
        own = seat == view["actor"]
        key = "-" if own else str(panel.event_key(price, j))
        index, compact, player, chosen, status, seed, *ids = fields(rows, "event")
        actions = list(map(int, ids))
        check(
            (int(index), compact, int(player), int(chosen), status, seed)
            == (
                j,
                "-" if own else str(k),
                seat,
                action,
                "own" if own else "include",
                key,
            )
            and action in actions
            and len(set(actions)) == len(actions)
            and (legal is None or actions == legal),
            "Historical event or menu mismatch",
        )
        identities.append((seat, action, actions))
        if not own:
            # 54 is Meegaan in the native pre-action menu.
            if 54 in actions and target == ("-", "-"):
                target = (str(j), str(k))
            k += 1
            for item in actions:
                menu = ((menu ^ item) * 0x100000001B3) & panel.MASK
    check(
        (j0, k0) == target
        and int(n) == k
        and int(n) > 0
        and not (view["declared"] and j0 != "-"),
        "Wrong first eligible response",
    )
    return (obs, identities), k, j0 != "-", f"{menu:016x}"


def arm_work(rows, case, q, name, flips, menu, n, declared):
    i, ordinal, arm, mask, *rest = fields(rows, "arm")
    work = tuple(map(int, rest[:6]))
    visits, worlds, invite, accept, attempts, fallbacks = work
    direct, nested, path, ids = rest[6:]
    check(
        (int(i), int(ordinal), arm, int(mask)) == (case, q, name, flips)
        and all(map(HEX.fullmatch, rest[6:]))
        and ids == menu
        and direct != "0" * 16,
        "Wrong arm, orientation or trace",
    )
    check(
        min(work) >= 0
        and worlds >= 4 * n
        and invite + accept <= visits
        and 8 * fallbacks <= attempts <= 8 * worlds,
        "Impossible arm work",
    )
    # A fallback consumes eight failed attempts instead of the usual minimum one.
    if declared:
        check(attempts == fallbacks == 0, "Ace-limit attempts under a declaration")
    else:
        check(attempts >= worlds + 7 * fallbacks, "Missing ace-limit attempts")
    return direct, work, nested, path


def complements(words):
    return sum(a ^ b == 15 for a, b in combinations(words, 2))


def bank(rows, case, view, price, count, base, *, capture=None):
    identity, n, target, menu = history(rows, case, view, price)
    stats = Counter()
    deals = []
    direct = set()
    logs = {a: [] for a in ARMS}
    balanced = []
    independent = []
    schedules = []
    for q in range(count):
        i, index, deal, c, r, unequal, high, actors = fields(rows, "row")
        c, r, unequal, high = map(int, (c, r, unequal, high))
        check(
            (int(i), int(index)) == (case, q)
            and HEX.fullmatch(deal)
            and HEX.fullmatch(actors)
            and all(0 <= x < 16 for x in (c, r, unequal, high))
            and high & ~unequal == 0
            and (target or unequal == 0),
            "Invalid proposal or masks",
        )
        deals.append((deal, actors))
        balanced.append(c)
        independent.append(r)
        if len(balanced) == 16 or q == count - 1:
            check(len(set(balanced)) == len(balanced), "Broken balanced block")
            if len(balanced) == 16:
                schedules.append((tuple(balanced), tuple(independent)))
            stats["schedule_blocks"] += 1
            for arm, words in (("I", independent), ("C", balanced)):
                stats[arm + "_complements"] += complements(words)
                words.clear()
            stats["partial_blocks"] += int((q + 1) % 16 != 0)
        stats["proposals"] += 1
        stats["non_ties"] += unequal.bit_count()
        stats["ties"] += 4 * int(target) - unequal.bit_count()
        oriented = {}
        masks = {}
        for name, word in (("A", high), ("I", r), ("C", c), ("B", high)):
            flips = (word ^ high) & unequal
            masks[name] = flips
            trace = arm_work(rows, case, q, name, flips, menu, n, view["declared"])
            if name == "A":
                reference = trace
                direct.add((q, trace[0]))
            if name in "IC":
                check(trace[0] == reference[0], "Different direct stream")
                check(flips or trace == reference, "Changed unflipped work or path")
                check(
                    oriented.setdefault(flips, trace) == trace,
                    "Different work or path for identical orientations",
                )
                stats[name + "_flips"] += flips.bit_count()
            for field, value in zip(WORK, trace[1], strict=True):
                stats[f"{name}_{field}"] += value
        proposal(rows, case, q, masks, logs)
    check(
        base.setdefault("proposals", (identity, deals)) == (identity, deals),
        "Changed proposal or actor view across repeats",
    )
    records = forecasts(rows, view["actor"], deals, logs, base)
    end = list(map(int, fields(rows, "end")))
    visits = sum(stats[a + "_visits"] for a in ARMS)
    check(end == [case, count, visits], "Unbalanced bank")
    # The caller gives each view its own state. The outer deals are common,
    # but every historical call must get a fresh pricing stream per repeat.
    for b, (permutation, choices) in enumerate(schedules):
        # The independent arm prints entries chosen through the permutation.
        # Recover its index stream only when the entire permutation is known.
        inverse = {word: i for i, word in enumerate(permutation)}
        indices = tuple(inverse[word] for word in choices)
        for kind, words in (
            ("balanced", permutation),
            ("independent", choices),
            ("indices", indices),
        ):
            previous = base.setdefault((kind, b), set())
            check(words not in previous, f"Replayed schedule block ({kind})")
            previous.add(words)
    seen = base.setdefault("direct", set())
    check(seen.isdisjoint(direct), "Replayed A pricing stream")
    seen.update(direct)
    if capture is not None:
        capture.append(
            dict(
                records=records,
                keys=[d for d, _ in deals],
                stats=stats,
                eligible=target,
            )
        )
    return dict(visits=visits, eligible=target, stats=stats)


def gate(strong):
    a = strong["A_visits"]
    return {
        arm: a > 0 and 95 * a <= 100 * strong[arm + "_visits"] <= 105 * a
        for arm in "IC"
    }


def ratios(rows):
    a = sum(row["stats"].get("A_visits", 0) for row in rows)
    costs = {
        arm: sum(row["stats"].get(arm + "_visits", 0) for row in rows) for arm in "IC"
    }
    return dict(
        views=len(rows),
        A_visits=a,
        **{arm: x / a if a else None for arm, x in costs.items()},
    )


def support(groups, hands):
    counts = Counter(hands=len(hands), views_0=0, views_1=0, views_2=0)
    for hand in hands:
        views = [row for row in groups if row["cluster"] == hand]
        counts[f"views_{len(views)}"] += 1
        counts["views"] += len(views)
        for flag in ("eligible", "exposed"):
            n = sum(v[flag] for v in views)
            counts[flag + "_hands"] += int(n > 0)
            counts[flag + "_views"] += n
    return counts


def summarize(views, banks):
    groups = []
    for view, block in zip(views, banks, strict=True):
        check(
            len(block) == panel.REPEATS and len({b["eligible"] for b in block}) == 1,
            "Incomplete repeat coverage",
        )
        stats = Counter()
        for b in block:
            stats.update(b["stats"])
        groups.append(
            dict(
                cluster=view["cluster"],
                world=view["world"],
                generator=view["generator"],
                eligible=block[0]["eligible"],
                exposed=stats["non_ties"] > 0,
                stats=stats,
            )
        )
    table = {}
    common = {}
    for pos in (None, 0, 1, 2, 3):
        hands = [h for h in range(panel.STUDY.hands) if pos is None or h % 4 == pos]
        suffix = "" if pos is None else f"-{pos + 1}"
        matched = []
        for g in GENERATORS:
            subset = [
                t for t in groups if t["cluster"] in hands and t["generator"] == g
            ]
            matched.append({(t["cluster"], t["world"]) for t in subset})
            summary = support(subset, hands)
            for name in (
                *[a + "_" + k for a in ARMS for k in WORK],
                "C_complements",
                "I_complements",
                "C_flips",
                "I_flips",
                "ties",
                "non_ties",
                "proposals",
                "partial_blocks",
                "schedule_blocks",
            ):
                summary[name] = 0
            for t in subset:
                summary.update(t["stats"])
            scheduled = len(hands) * panel.REDRAWS * panel.REPEATS
            actual = len(subset) * panel.REPEATS
            summary.update(
                dict(
                    banks=actual,
                    skipped_banks=scheduled - actual,
                    skipped_proposals=(scheduled - actual) * panel.PROPOSALS,
                    skipped_blocks=(scheduled - actual) * (panel.PROPOSALS // 16),
                    independent_choices=summary["proposals"],
                )
            )
            table[g + suffix] = dict(
                summary,
                ratios={
                    key: ratios(
                        [
                            t
                            for t in subset
                            if exposed is None or t["exposed"] == exposed
                        ]
                    )
                    for key, exposed in (
                        ("all", None),
                        ("exposed", True),
                        ("unexposed", False),
                    )
                },
            )
        shared = set.intersection(*matched)
        common[suffix or "all"] = [
            sum(sum(i == h for i, _ in shared) == n for h in hands) for n in range(3)
        ]
    criteria = gate(Counter(table["strong"]))
    return dict(
        groups=table, common_hands=common, gates=criteria, passed=all(criteria.values())
    )


def read_banks(lines, views):
    rows = iter(lines)
    data = []
    for v, view in enumerate(views):
        base = {}
        for r in range(panel.REPEATS):
            price = panel.STUDY.seeds(panel.slot(view), r)[1]
            data.append(
                bank(rows, panel.REPEATS * v + r, view, price, panel.PROPOSALS, base)
            )
    check(next(rows, None) is None, "Extra bank rows")
    return data, summarize(
        views, [data[i : i + panel.REPEATS] for i in range(0, len(data), panel.REPEATS)]
    )
