"""Audit synthetic ordered banks, then score against separate replay labels."""

import math
from collections import defaultdict
from itertools import takewhile

import numpy as np

ARMS = ("A", "U", "B")
PHASES = {"Auction": "bid", "Alone": "alone", "Play": "play", "Exchange": "exchange"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def blocks(lines):
    """Split the native stream without shifting cases after a missing row."""
    block = []
    index = 0
    for line in lines:
        words = line.split()
        if words[0] == "case":
            if block:
                yield block
            block = []
            check(int(words[1]) == index, "Misordered native case")
            index += 1
        check(block or words[0] == "case", "Missing case header")
        block.append(words)
    if block:
        yield block


def header(case, block):
    _, _, phase, obs = block[0]
    check(
        (PHASES[phase], obs) == (case["phase"], case["observation"]),
        "Changed private observation",
    )


def bids(case):
    return list(takewhile(lambda a: 52 <= a <= 80, case["prefix"]))


def labels(case, block):
    header(case, block)
    lines = {k: v for k, *v in block[1:]}
    check(len(lines) == len(block) - 1, "Duplicate label row")
    seat, dealer, turned, decl, caller, primary, partner = lines["public"]
    check(
        int(seat) == case["actor"] and list(map(int, lines["legal"])) == case["legal"],
        "Changed seat or menu",
    )

    def pairs(k):
        return [tuple(map(int, item.split(":"))) for item in lines[k]]

    def cards(k):
        values = dict(pairs(k))
        check(
            len(values) == len(lines[k]) and values.keys() <= set(range(52)),
            "Duplicate or invalid card",
        )
        return values

    truth, known, feasible = map(cards, ("truth", "known", "feasible"))
    check(
        truth.keys() == feasible.keys()
        and not truth.keys() & known.keys()
        and len(truth) + len(known) + case["played"] == 52,
        "Invalid ownership partition",
    )
    check(all(p in range(4) for p in known.values()), "Invalid known owner")
    for c, p in truth.items():
        mask = feasible[c]
        check(
            p in range(4)
            and 1 <= mask <= 15
            and mask & (1 << p)
            and not mask & (1 << int(seat)),
            "Infeasible label",
        )
    events = pairs("bids")
    check(
        [b for _, b in events if b != 80] == [b for b in bids(case) if b != 80],
        "Changed public bids",
    )
    return dict(
        truth=truth,
        feasible=feasible,
        known=known,
        events=events,
        turned=int(turned),
        voids=list(map(int, lines["voids"])),
        declaration=decl,
        caller=caller,
        primary=primary,
        partner=partner,
    )


def event_log(words, i, j, observer):
    _, world, index, actor, bid, reason, digest, factor, effort, visits, *menu = words
    actor, bid = int(actor), int(bid)
    check(int(world) == i and int(index) == j and actor in range(4), "Misaligned event")
    if actor == observer:
        check(
            reason == "own"
            and not int(digest, 16)
            and float(factor) == 0
            and int(effort) == int(visits) == 0
            and bid in map(int, menu),
            "Own action charged",
        )
    else:
        check(reason == "include" and menu, "Missing priced event")
        options = [item.split(":") for item in menu]
        probs = {int(a): float(p) for a, _, p in options}
        check(
            len(probs) == len(options)
            and min(probs.values()) > 0
            and math.isclose(sum(probs.values()), 1)
            and bid in probs,
            "Invalid action mass",
        )
        check(
            math.isclose(math.log(probs[bid]), float(factor), abs_tol=1e-10),
            "Wrong observed probability",
        )
    return actor, bid, float(factor)


def bank(case, block, count, exponent=0.5):
    """Verify event chronology, ownership and weight moments before seeing truth."""
    header(case, block)
    observer = case["actor"]
    history = bids(case)
    logs = {"A": [], "B": [], "U": [0.0] * count}
    owners = {arm: {} for arm in ARMS}
    mass = {}
    keys = []
    events = []
    order = None
    work = [0] * 4
    support = None
    for row in block[1:]:
        kind = row[0]
        if kind == "event":
            events.append(event_log(row, len(keys), len(events), observer))
        elif kind == "world":
            _, i, key, a, b, *cost = row
            check(
                int(i) == len(keys) and [e[1] for e in events] == history,
                "Changed auction prefix",
            )
            who = [(p, act) for p, act, _ in events]
            check(order is None or order == who, "Event seats changed across worlds")
            order = who
            factors = [f for p, _, f in events if p != observer]
            expected = sum(factors) / max(1, len(factors)) ** exponent
            check(
                math.isclose(expected, float(b), abs_tol=1e-10),
                "Wrong combined likelihood",
            )
            check(case["phase"] != "play" or float(a) == 0, "Reference play discount")
            logs["A"].append(float(a))
            logs["B"].append(float(b))
            work = [x + int(y) for x, y in zip(work, cost, strict=True)]
            keys.append(key)
            events = []
        elif kind == "support":
            check(support is None, "Duplicate support")
            support = list(map(int, row[1:]))
        elif kind == "mass":
            check(row[1] not in mass, "Duplicate mass")
            mass[row[1]] = list(map(float, row[2:]))
        elif kind == "owner":
            arm, card = row[1], int(row[2])
            p = list(map(float, row[3:]))
            check(
                card not in owners[arm]
                and len(p) == 4
                and min(p) >= 0
                and math.isclose(sum(p), 1)
                and p[observer] == 0,
                "Invalid owner probabilities",
            )
            owners[arm][card] = p
        else:
            raise ValueError("Unknown bank row")
    check(
        not events
        and len(keys) == count
        and support == [observer, count, len(set(keys))]
        and set(mass) == set(ARMS),
        "Incomplete support",
    )
    weights = {}
    for arm in ARMS:
        check(owners[arm].keys() == owners["U"].keys(), "Mismatched scored cards")
        log = logs[arm]
        shift = max(log)
        w = [math.exp(x - shift) for x in log]
        total = sum(w)
        sq = sum(x * x for x in w)
        actual = [shift, total, sq, 1 / total, total**2 / sq, count, 0]
        check(
            all(
                math.isclose(x, y, abs_tol=1e-10)
                for x, y in zip(actual, mass[arm], strict=True)
            ),
            "Unreconciled or degenerate weights",
        )
        weights[arm] = [x / total for x in w]
        if max(log) == min(log):
            check(owners[arm] == owners["U"], "Constant weights changed ownership")
    return dict(
        owners=owners, mass=mass, keys=keys, work=work, weights=weights, events=order
    )


def score(case, forecast, label, *, restrict_to=None):
    """Equal weight per uncertain card. The floor is for reporting only."""
    truth = label["truth"]
    # Standalone acceptance is outside the saved auction. It is always
    # the asker's choice, even when the observer now occupies that seat.
    events = label["events"]
    expected = [(p, a) for p, a in events if a != 80]
    if 80 in bids(case):
        askers = [p for p, a in expected if a == 53]
        check(len(askers) == 1, "Missing unique Vraag asker")
        expected.append((askers[0], 80))
    check(
        events == expected or events == [e for e in expected if e[1] != 80],
        "Wrong acceptance actor in labels",
    )
    check(forecast["events"] == expected, "Event order or actor differs from replay")
    cards = [c for c in truth if label["feasible"][c].bit_count() > 1]
    if restrict_to is not None:
        cards = [c for c in cards if c in restrict_to]
    result = dict(
        cards=len(cards),
        unique=len(set(forecast["keys"])),
        n=len(forecast["keys"]),
        work=forecast["work"],
    )
    for arm, dist in forecast["owners"].items():
        check(dist.keys() == truth.keys(), "Forecast and truth differ on unknown cards")
        for c, ps in dist.items():
            check(
                all(
                    p == 0 or label["feasible"][c] & (1 << s) for s, p in enumerate(ps)
                ),
                "Mass on impossible owner",
            )
        stat = dict(ess=forecast["mass"][arm][4], peak=forecast["mass"][arm][3])
        result[arm] = stat
        if not cards:
            continue

        def lp(c, epsilon):
            return math.log(
                (1 - epsilon) * dist[c][truth[c]]
                + epsilon / label["feasible"][c].bit_count()
            )

        for eps, key in ((0.001, "log"), (0.0001, "fine"), (0.01, "coarse")):
            stat[key] = sum(lp(c, eps) for c in cards) / len(cards)
        stat["zeros"] = sum(dist[c][truth[c]] == 0 for c in cards)
        stat["brier"] = sum(
            sum((v - int(s == truth[c])) ** 2 for s, v in enumerate(dist[c]))
            for c in cards
        ) / len(cards)
        stat["accuracy"] = sum(
            (dist[c][truth[c]] == max(dist[c])) / dist[c].count(max(dist[c]))
            for c in cards
        ) / len(cards)
        aces = [c for c in cards if c % 13 == 12]
        if aces:
            stat["ace_log"] = sum(lp(c, 0.001) for c in aces) / len(aces)
        # One-vs-rest reliability with equal-width probability bins.
        bins = [[0, 0.0, 0] for _ in range(10)]
        for c in cards:
            for seat, p in enumerate(dist[c]):
                if label["feasible"][c] & (1 << seat):
                    cell = bins[min(9, int(p * 10))]
                    cell[0] += 1
                    cell[1] += p
                    cell[2] += int(seat == truth[c])
        stat["bins"] = bins
        if case["contract"] == "Vraag + meegaan":
            roles = {a: s for s, a in label["events"] if a in (53, 54)}
            check(set(roles) == {53, 54}, "Missing partnership")
            if case["actor"] in roles.values():
                role = 54 if roles[53] == case["actor"] else 53
                seat = roles[role]
                trumps = [c for c in cards if c // 13 == label["turned"] // 13]
                result["observer"] = "asker" if role == 54 else "volunteer"
                if trumps:
                    error = sum(dist[c][seat] - int(truth[c] == seat) for c in trumps)
                    stat.update(partner_bias=error, partner_mae=abs(error))
    return result


def estimate(pairs, *, bootstrap_seed=20270103):
    """Mean within each deal, then resample paired whole deals."""
    grouped = defaultdict(list)
    for seed, value in pairs:
        grouped[seed].append(value)
    if not grouped:
        return None
    data = np.array([np.mean(v, axis=0) for v in grouped.values()])
    mean = data.mean(axis=0)
    if len(data) == 1:
        return dict(n=1, mean=mean.tolist(), low=None, high=None)
    rng = np.random.default_rng(bootstrap_seed)
    samples = np.concatenate(
        [
            data[rng.integers(len(data), size=(500, len(data)))].mean(axis=1)
            for _ in range(20)
        ]
    )
    lo, hi = np.quantile(samples, [0.025, 0.975], axis=0)
    return dict(n=len(data), mean=mean.tolist(), low=lo.tolist(), high=hi.tolist())
