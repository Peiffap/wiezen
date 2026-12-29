"""Validate completed synthetic support records. No deal generation or game logic."""

import re
from collections import Counter

from experiments.ordered_measure import check

TEST = "test table::ordered_fixtures::support::vraag_support ... "
HEX = re.compile("[0-9a-f]{16}")
MAX = 2**64 - 1
COUNTERS = "visits trials cache invites iw iv it accepts aw av at worlds".split()


def _uint(token):
    check(
        token.isascii() and token.isdecimal() and int(token) <= MAX,
        "Invalid unsigned field",
    )
    return int(token)


def _requests(requests):
    spans = []
    for params in requests:
        deal, d, e, sweeps, effort, limit = params
        check(
            all(type(x) is int and 0 <= x <= MAX for x in params)
            and 1 <= sweeps <= 4096
            and 1 <= effort <= 32
            and 1 <= limit <= 256
            and max(d, e) + limit <= MAX,
            "Invalid support settings",
        )
        spans.extend(((deal, deal + 1), (d, d + limit), (e, e + limit)))
    spans.sort()
    check(
        spans and all(a[1] <= b[0] for a, b in zip(spans, spans[1:])),
        "Empty or overlapping direct streams",
    )


def _work(rows, i, turn, arm, key, menu, sweeps):
    row = next(rows, [])
    prefix = [str(i), str(turn), arm]
    if key is None:
        check(row == ["skip", *prefix], "Expected explicit skip")
        return None
    check(
        len(row) == 21
        and row[:5] == ["work", *prefix, str(key)]
        and HEX.fullmatch(row[-1]),
        "Missing or changed decision work",
    )
    choice, screen, confirm, *fields = map(_uint, row[5:-1])
    check(
        choice in menu and screen + confirm == sweeps,
        "Decision outside ordered menu or budget",
    )
    work = dict(zip(COUNTERS, fields, strict=True))
    for label, field in zip(("visits", "trials", "worlds"), "vtw", strict=True):
        inv, acc = work["i" + field], work["a" + field]
        check(
            inv + acc <= work[label]
            and (work["invites"] or not inv)
            and (work["accepts"] or not acc),
            "Inconsistent nested work",
        )
    return dict(
        key=key, choice=choice, screen=screen, confirm=confirm, tickets=row[-1], **work
    )


def _deal(rows, i, params):
    deal, d, e, sweeps, _, limit = params
    header = next(rows, [])
    check(
        len(header) == 13
        and header[:3] == ["deal", str(i), str(deal)]
        and header[7:] == ["53", *map(str, params[1:])],
        "Changed request or Vraag ID",
    )
    dealer, turned = map(_uint, header[3:5])
    decl, caller = header[5:7]
    check(
        dealer < 4
        and turned < 52
        and (
            (decl, caller) == ("-", "-")
            or (decl in ("Troel", "Troela") and caller in {"0", "1", "2", "3"})
        ),
        "Invalid public header",
    )
    totals = Counter(D=0, E=0)
    hands = {}
    steps = []
    opportunities = set()
    while True:
        row = next(rows, [])
        turn = len(steps)
        if row[:1] == ["end"]:
            check(
                turn
                and len(row) == 7
                and row[1] == str(i)
                and row[2] in ("Play", "Exchange", "Done")
                and list(map(_uint, row[4:]))
                == [len(opportunities), totals["D"], totals["E"]],
                "Invalid terminal or debit",
            )
            return dict(
                deal=deal,
                dealer=dealer,
                turned=turned,
                declaration=decl,
                caller=caller,
                phase=row[2],
                contract=row[3],
                steps=steps,
                visits=dict(totals),
            )
        seq = [str(i), str(turn)]
        check(
            turn < limit and len(row) == 19 and row[:3] == ["step", *seq],
            "Missing or reordered step",
        )
        (
            phase,
            obs,
            seat,
            size,
            key,
            choice,
            visits,
            draws,
            played,
            contract,
            ids,
            groups,
            *voids,
        ) = row[3:]
        actor = _uint(seat)
        menu = tuple(map(_uint, ids.split(",")))
        paid = len(menu) > 1
        check(
            phase in ("Auction", "Alone")
            and HEX.fullmatch(obs)
            and actor < 4
            and len(menu) == _uint(size) == _uint(groups) == len(set(menu))
            and all(
                a in (range(52, 80) if phase == "Auction" else range(80, 82))
                for a in menu
            )
            and _uint(choice) in menu
            and key == (str(d + turn) if paid else "-")
            and _uint(draws) == (sweeps if paid else 0)
            and played == "0"
            and voids == ["0"] * 4,
            "Changed D step",
        )
        pos = (actor - dealer - 1) % 4
        paired = 53 in menu
        support = next(rows, [])
        index = str(len(opportunities)) if paired else "-"
        check(
            len(support) == 7
            and support[:4] == ["support", *seq, str(pos)]
            and HEX.fullmatch(support[4])
            and hands.setdefault(actor, support[4]) == support[4]
            and support[5:] == [index, str(e + turn)],
            "Changed actor or opportunity",
        )
        if paired:
            check(
                paid
                and phase == "Auction"
                and decl == "-"
                and pos not in opportunities,
                "Invalid repeated opportunity",
            )
            opportunities.add(pos)
        first = _work(rows, i, turn, "D", d + turn if paid else None, menu, sweeps)
        second = _work(rows, i, turn, "E", e + turn if paired else None, menu, sweeps)
        check(
            (first is None or int(choice) == first["choice"])
            and _uint(visits) == (first["visits"] if first else 0),
            "D work differs from step",
        )
        totals["D"] += int(visits)
        if second:
            totals["E"] += second["visits"]
        steps.append(
            dict(
                actor=actor,
                position=pos,
                phase=phase,
                contract=contract,
                menu=menu,
                observation=obs,
                hand=support[4],
                choice=int(choice),
                D=first,
                E=second,
            )
        )


def completed(requests, output, log, *, cap, returncode):
    """Use independently supplied ordered six-integer requests, never inferred headers."""
    requests = list(requests)
    _requests(requests)
    check(
        returncode == 0
        and type(cap) is int
        and 0 < cap <= MAX
        and output.endswith("\n"),
        "Incomplete capped invocation",
    )
    rows = iter(line.split() for line in output.splitlines())
    games = [_deal(rows, i, params) for i, params in enumerate(requests)]
    check(next(rows, None) is None, "Extra fixture rows")
    remaining = cap
    for game in games:
        for step in game["steps"]:
            for arm in ("D", "E"):
                work = step[arm]
                if work is not None:
                    check(
                        remaining > 0 and work["visits"] <= remaining,
                        "No budget for completed call",
                    )
                    remaining -= work["visits"]
    # With --nocapture the first stdout record can follow the test name.
    markers = [
        line.removeprefix(TEST).split()
        for line in log.splitlines()
        if "charged" in line
    ]
    check(
        log.count(TEST) == 1
        and "stopped" not in log
        and "FAILED" not in log
        and markers == [["charged", str(cap - remaining), str(remaining)]]
        and log.count("test result: ok. 1 passed; 0 failed;") == 1,
        "Missing or inconsistent successful charge",
    )
    return games
