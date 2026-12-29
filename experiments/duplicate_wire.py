"""Audit synthetic fixed-work duplicate records. Does not launch a player."""

from collections import Counter, defaultdict

from experiments.duel_report import trace_rows
from experiments.ordered_measure import check
from experiments.visit_cap import HEX, MAX, Ledger, uint
from rl.duel import net
from rl.measurement import valid_scores
from rl.rotations import rotations

TEST = "table::tournament::fixed::wire::fixed_duplicate"
POLICIES = ("ordered_outer_v2", "rust_a")
FIELDS = "bids bid_visits bid_draws bid_confirmations bid_full plays play_visits draws grouped_cards full eliminated".split()


def validate(requests):
    """Check all independent requests before looking at any result."""
    seen, seeds, boards = set(), {}, {}
    for request in requests:
        board, seed, bids, cards, *masks = request
        check(
            all(type(x) is int and 0 <= x <= MAX for x in request)
            and 1 <= bids <= 4096
            and 1 <= cards <= 4096
            and masks == [sum(1 << p for p in seats[:2]) for seats in rotations(board)],
            "Incorrect duplicate settings or absolute mask order",
        )
        key = board, bids, cards
        check(
            key not in seen
            and seeds.setdefault(board, seed) == seed
            and boards.setdefault(seed, board) == board,
            "Repeated tier or changed board identity",
        )
        seen.add(key)
    check(seen, "Empty duplicate requests")


def records(stream):
    for line in stream:
        check(line.endswith("\n") and line.strip(), "Incomplete record")
        yield line.split()


def take(rows, token, *indices):
    row = next(rows, [])
    prefix = [token, *map(str, indices)]
    check(row[: len(prefix)] == prefix, f"Missing or reordered {token}")
    return row[len(prefix) :]


def _rotation(rows, i, r, request, keys, path, ledger, costs):
    _, seed, bids, cards, *masks = request
    mask = masks[r]
    check(take(rows, "game", i, r) == [str(mask)], "Incorrect rotation")
    trace = []
    work = [Counter() for _ in range(4)]
    paid = 0
    while True:
        row = next(rows, [])
        if row[:1] == ["end"]:
            break
        t = len(trace)
        check(
            len(row) == 11 and row[:4] == ["step", str(i), str(r), str(t)],
            "Missing step",
        )
        phase = row[4]
        p, n, action, visits = map(uint, row[5:9])
        check(p < 4 and 1 <= n <= 40, "Invalid seat or menu size")
        ev, positive = (None if x == "-" else float(x) for x in row[9:])
        trace.append((p, action, n, 0, visits, ev, phase, positive))
        # Only identical prefixes must expose the same actor and ordered menu.
        view = (phase, p, n)
        check(
            "end" not in path and path.setdefault("view", view) == view,
            "Changed public prefix",
        )
        parent, path = path, path.setdefault(action, {})
        expected = POLICIES[0 if mask & (1 << p) else 1]
        if costs is not None:
            group = costs[f"{bids}/{cards} {r} {expected} {phase}"]
            group.update(visits=visits, forced=int(n == 1), calls=int(n > 1))
        if n == 1:
            check(not visits and ev is positive is None, "Paid forced action")
            continue
        ledger.charge(visits)
        policy, raw, obs, ids, chosen, draws, confirm = take(rows, "call", i, r, t)
        key, selected, draws, confirm = map(uint, (raw, chosen, draws, confirm))
        menu = tuple(map(uint, ids.split(",")))
        check(
            policy == expected
            and HEX.fullmatch(obs)
            and parent.setdefault("actor", (obs, menu)) == (obs, menu)
            and len(menu) == n == len(set(menu))
            and max(menu) <= 82
            and selected in menu
            and action in menu
            and (phase == "play" or action == selected),
            "Inconsistent call identity",
        )
        # The tournament stream advances once per nonforced action.
        check(keys.setdefault(paid, key) == key, "Changed search stream")
        paid += 1
        if costs is not None:
            group.update(draws=draws, confirmations=confirm)
        if phase == "exchange":
            check(ev is positive is None and draws + confirm == 0, "Invalid exchange")
            continue
        check(ev is not None and positive is not None, "Missing forecast")
        if phase == "play":
            check(draws == cards and confirm == 0, "Invalid card sweeps")
            work[p].update(plays=1, play_visits=visits, draws=draws, play_slots=n)
        else:
            check(
                phase in ("auction", "alone")
                and draws + confirm == bids
                and (phase == "auction" or not confirm),
                "Invalid bid sweeps",
            )
            if phase == "auction" and bids in (16, 32):
                check(draws == confirm, "Changed confirmation split")
            work[p].update(
                bids=1,
                bid_visits=visits,
                bid_draws=draws,
                bid_confirmations=confirm,
                bid_slots=n * bids,
            )
    check(
        len(row) == 12 and row[:3] == ["end", str(i), str(r)] and trace,
        "Missing settlement",
    )
    contract, scores = row[3], list(map(int, row[4:8]))
    check(valid_scores(contract, scores), "Invalid scores")
    check(
        "view" not in path
        and path.setdefault("end", (contract, scores)) == (contract, scores),
        "Changed outcome on identical path",
    )
    game = dict(
        seed=seed,
        mask=mask,
        contract=contract,
        scores=scores,
        visits=list(map(uint, row[8:])),
        trace=trace,
    )
    # Exhaust the shared trace audit, including phase, forecast and seat totals.
    list(trace_rows(game))
    for p, counters in enumerate(work):
        fields = dict(zip(FIELDS, map(uint, take(rows, "seat", i, r, p)), strict=True))
        live = counters["play_slots"] - fields["grouped_cards"]
        check(
            counters["bid_draws"] + counters["bid_confirmations"]
            <= fields["bid_full"]
            <= counters["bid_slots"]
            and 0 <= fields["eliminated"] <= live - counters["plays"]
            and counters["draws"] <= fields["full"] <= live * cards
            and (fields["eliminated"] or fields["full"] == live * cards),
            "Invalid candidate counts",
        )
        check(
            all(
                fields[k] == counters[k]
                for k in FIELDS
                if k not in ("bid_full", "grouped_cards", "full", "eliminated")
            ),
            "Changed seat work",
        )
    return net(game)


def read_board(rows, i, request, keys, path, ledger, *, costs=None):
    """Reuse the prefix tree and paid stream when tiers arrive in separate files."""
    _, seed, *_ = request
    header = take(rows, "board", i, *request)
    dealer, turned, decl, caller, *policies = header
    check(
        uint(dealer) < 4
        and uint(turned) < 52
        and tuple(policies) == POLICIES
        and (
            (decl, caller) == ("-", "-")
            or (decl in ("Troel", "Troela") and uint(caller) < 4)
        )
        and path.setdefault("header", header) == header,
        "Changed public deal",
    )
    start = ledger.used
    points = sum(
        _rotation(rows, i, r, request, keys, path, ledger, costs) for r in range(4)
    )
    spent = ledger.used - start
    check(
        list(map(uint, take(rows, "total", i))) == [spent, ledger.used],
        "Changed board charge",
    )
    # Zero sum implies the two policy totals are opposites.
    return dict(seed=seed, gap=points / 4, visits=spent)


def completed(requests, stream, log, *, cap, returncode):
    """Only return gaps after every rotation, request and the entire ledger pass."""
    requests = list(requests)
    validate(requests)
    ledger = Ledger(cap)
    rows = records(stream)
    results, keys, paths = {}, defaultdict(dict), defaultdict(dict)
    pending = Counter(req[0] for req in requests)
    for i, request in enumerate(requests):
        board, seed, bids, cards, *_ = request
        results[board, bids, cards] = read_board(
            rows, i, request, keys[board], paths[board], ledger
        )
        pending[board] -= 1
        if not pending[board]:
            check(
                len(set(keys[board].values())) == len(keys[board]), "Repeated paid key"
            )
            del keys[board], paths[board]
    check(next(rows, None) is None, "Extra duplicate records")
    ledger.finish(TEST, log, returncode)
    return results
