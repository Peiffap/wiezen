"""Offline registration and blinded cost checks. No RNG, launcher or clock access."""

import json
import re
from collections import Counter, defaultdict
from dataclasses import astuple, dataclass
from hashlib import sha256
from statistics import fmean
from typing import Iterable

from experiments import duplicate_wire as wire
from experiments.duplicate_precision import pilot
from experiments.duplicate_progress import Progress
from experiments.ordered_measure import check
from experiments.quiet_pair import quiet
from experiments.visit_cap import Ledger, uint
from rl.rotations import rotations

LOW, HIGH = (16, 4), (32, 8)
FIRST_LOW = ((0, 1), (2, 3), (0, 2), (1, 3), (0, 3), (1, 2))
VISITS = 8_000_000_000
SECOND = 1_000_000_000
HOST = 40 * 60 * SECOND
EXPORT = "table::tournament::fixed::wire::duplicate_keys"


@dataclass(frozen=True)
class Plan:
    requests: tuple
    keys: tuple
    slots_sha256: str
    inventory_sha256: str

    def pin(self):
        payload = json.dumps((VISITS, HOST, astuple(self)), separators=(",", ":"))
        return sha256(payload.encode()).hexdigest()


def schedule(deals):
    """Expand supplied (absolute ID, seed) pairs without choosing any deals."""
    check(len(deals) == 24, "Expected 24 boards")
    requests = []
    for i, (board, seed) in enumerate(deals):
        check(board == deals[0][0] + i, "Nonconsecutive board ID")
        masks = [sum(1 << p for p in seats[:2]) for seats in rotations(board)]
        tiers = (LOW, HIGH) if i // 6 in FIRST_LOW[board % 6] else (HIGH, LOW)
        requests.extend((board, seed, *tier, *masks) for tier in tiers)
    wire.validate(requests)
    return tuple(requests)


def register(deals, stream, log, *, returncode, prior, inventory_sha256):
    """Check a native key export against the independently audited prior set."""
    requests = schedule(deals)
    check(
        type(returncode) is int
        and returncode == 0
        and log.splitlines().count(f"test {EXPORT} ... ok") == 1
        and log.count("test result: ok. 1 passed; 0 failed;") == 1
        and not any(x in log for x in ("FAILED", "charged", "stopped")),
        "Unverified key export",
    )
    check(
        isinstance(prior, (set, frozenset))
        and prior
        and re.fullmatch("[0-9a-f]{64}", inventory_sha256),
        "Missing historical inventory",
    )
    rows = wire.records(stream)
    seen = set()
    digest = sha256()

    def reserve(key):
        check(key not in seen and key not in prior, "Stream collision")
        seen.add(key)
        digest.update(key.to_bytes(8, "big"))

    def column(csv, count, *, first=None):
        words = csv.split(",")
        check(len(words) == count, "Missing reserved slots")
        if first is not None:
            check(uint(words.pop(0)) == first, "Deal zero differs from paid key")
        for word in words:
            reserve(uint(word))

    direct = []
    for board, seed in deals:
        (root,) = wire.take(rows, "root", board, seed)
        reserve(seed)
        reserve(uint(root))
        keys = []
        for j in range(128):
            key, alias = map(uint, wire.take(rows, "key", board, j))
            keys.append(key)
            reserve(key)
            reserve(alias)
            deals_csv, rollouts, parents = wire.take(rows, "sweeps", board, j)
            price, events = wire.take(rows, "events", board, j)
            column(deals_csv, 32, first=key)
            column(rollouts, 32)
            column(parents, 32)
            reserve(uint(price))
            column(events, 128)
        direct.append(tuple(keys))
    check(
        next(rows, None) is None and len(seen) == 694320,
        "Incomplete or extra inventory",
    )
    return Plan(requests, tuple(direct), digest.hexdigest(), inventory_sha256)


@dataclass(frozen=True)
class Receipt:
    request: tuple
    cap: int
    stream: Iterable[str]
    log: str
    returncode: int
    # Relative monotonic nanoseconds, from before any setup.
    prepare: int
    launch: int
    exit: int
    verified: int


def _guard(readings, end):
    """Consecutive samples including preflight and final verification."""
    last = None
    for ns, reading in readings:
        check(
            type(ns) is int
            and quiet(reading)
            and reading.get("healthy") is True
            and (ns == 0 if last is None else 0 < ns - last <= 3 * SECOND),
            "Missing or contested quiet window",
        )
        last = ns
    check(last is not None and last == end, "Incomplete guard coverage")


def _project(x, y, overhead=0):
    base = 1008 * fmean(x) + 252 * fmean(y)
    return dict(
        mean=base + overhead,
        stress=1.25 * (base + overhead),
        largest=1008 * max(x) + 252 * max(y) + overhead,
        direct_boards=int(base / (6 * fmean(y))) * 6 if sum(y) else None,
    )


def failed(rows, used, cap):
    """Preserve the failing debit without granting any completed sample."""
    subtotal = 0
    for row in rows:
        if row[0] == "step":
            subtotal += uint(row[8])
        if row[0] == "stopped":
            call, total, excess = map(uint, row[6:9])
            check(
                total == subtotal + call and excess == max(total - cap, 0),
                "Failed-call accounting mismatch",
            )
            raise ValueError(
                f"Stopped with {used + total} visits including {call} on failed call, excess {excess}"
            )
    raise ValueError(
        f"Interrupted after at least {used + subtotal} visits, final debit unknown"
    )


def accept(stream, keys, path, request, cap, log, returncode, *, costs=None):
    ledger = Ledger(cap)
    rows = wire.records(stream)
    if returncode:
        failed(rows, VISITS - cap, cap)
    result = wire.read_board(rows, 0, request, keys, path, ledger, costs=costs)
    check(
        len(keys) == 128 and next(rows, None) is None,
        "Unreserved ordinal or extra board",
    )
    ledger.finish(wire.TEST, log, returncode)
    return result


def audit(plan, receipts, *, approved, end, readings):
    """One native file per tier, one campaign balance. Return no signed gaps."""
    check(
        plan.pin() == approved
        and len(plan.keys) == 24
        and all(len(k) == 128 for k in plan.keys)
        and plan.requests == schedule([row[:2] for row in plan.requests[::2]]),
        "Changed plan",
    )
    used = last = idle = 0
    work = defaultdict(Counter)
    pairs = {}
    costs = {LOW: [], HIGH: []}
    visits = {LOW: [], HIGH: []}
    components = dict(setup=0, worker=0, verification=0)
    for i, (request, receipt) in enumerate(zip(plan.requests, receipts, strict=True)):
        if i % 2 == 0:
            path = {}
            keys = dict(enumerate(plan.keys[i // 2]))
        a, b, c, d = receipt.prepare, receipt.launch, receipt.exit, receipt.verified
        check(
            all(type(x) is int for x in (a, b, c, d)) and last <= a <= b < c <= d,
            "Overlapping or invalid host intervals",
        )
        idle += a - last
        last = d
        components["setup"] += b - a
        components["worker"] += c - b
        components["verification"] += d - c
        check(
            receipt.request == request
            and receipt.cap == VISITS - used
            and type(receipt.returncode) is int,
            "Changed request or remaining cap",
        )
        result = accept(
            receipt.stream,
            keys,
            path,
            request,
            receipt.cap,
            receipt.log,
            receipt.returncode,
            costs=work,
        )
        used += result["visits"]
        tier = request[2:4]
        visits[tier].append(result["visits"])
        costs[tier].append((d - a) / SECOND)
        pairs.setdefault(request[0], {})[tier] = result["gap"]
    stats = pilot(
        {
            board: (g[LOW], g[HIGH], lo / 3600, hi / 3600)
            for (board, g), lo, hi in zip(
                pairs.items(), costs[LOW], costs[HIGH], strict=True
            )
        },
        hours=1,
    )
    # Live verification takes its final health sample only after the full
    # readback. Offline replay uses the stored endpoint and never polls.
    if callable(end):
        end = end()
    check(type(end) is int and last <= end <= HOST, "Host ceiling exceeded")
    _guard(readings, end)
    components["idle"] = idle + end - last
    return dict(
        visits=used,
        work=dict(work),
        host_ns=components,
        precision=stats,
        tier_visits=[sum(visits[LOW]), sum(visits[HIGH])],
        projected_visits=_project(visits[LOW], visits[HIGH]),
        projected_seconds=_project(
            costs[LOW], costs[HIGH], components["idle"] / SECOND
        ),
    )


def progress(directory, plan, *, complete, used, elapsed_ns, current=None, stop=None):
    """Provisional parent page. The active child already polled its own file."""
    check(0 <= complete <= len(plan.requests), "Invalid progress count")
    page = Progress(directory / "pilot", plan.requests, VISITS)
    page.games = 4 * complete
    page.used = used
    page.done.update(req[2:4] for req in plan.requests[:complete])
    page.stopped = stop
    if current is not None:
        check(
            complete < len(plan.requests)
            and current.requests == [plan.requests[complete]]
            and current.cap == VISITS - used,
            "Unexpected active request",
        )
        page.games += current.games
        page.used += current.used
        page.done.update(current.done)
        page.stopped = stop or current.stopped
    state = "Pending audit" if page.done == page.targets else "Collecting"
    page.publish(
        "Stopped" if page.stopped else state,
        f"{complete // 2} / 24 pairs checked · {elapsed_ns / SECOND:.1f} / {HOST // SECOND} host seconds",
    )
