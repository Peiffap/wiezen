"""Validate complete native sampling logs. All game decisions stay in Rust."""

import math
import re
import struct
from pathlib import Path

GROUPS = Path(__file__).with_name("groups.txt").read_text().splitlines()
MODES = {
    "outer": {"regular": (0, 1, 32), "stratified": (0, 1, 32)},
    "picker": {"validate": (0,)},
    "private": {"private": (1, 32)},
}
MODES["buffer"] = MODES["private"]
MODES["compact"] = MODES["outer"]
COUNT = "plans draws attempts splits tickets ticket_hash deals deal_hash steps path_hash capacity".split()
HEAP = "peak net requested allocations reallocations held marks".split()
METRICS = {
    "counted": ("count", COUNT),
    "heap": ("heap", HEAP),
    "plain": ("clock", ["ns"]),
}
MUTABLE = {"plans", "splits", "capacity"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def csv(token):
    return [] if token == "-" else list(map(int, token.split(",")))


def panel(path, pair, smoke=False):
    """Read the exact Rust view sequence, including zero support."""
    rows = iter(path.read_text().splitlines())
    views = []
    support = {}
    target = 1 if smoke else 12
    for i, group in enumerate(GROUPS):
        base = 0xDC40_8000_0000_0000 + (i << 16)
        twin = group in ("troel_lead", "troela_lead", "new_void")
        start = len(views)
        for line in rows:
            v = line.split()
            if v[:2] == ["support", group]:
                _, _, n, tried = v
                n, tried = int(n), int(tried)
                break
            require(
                len(v) == 20 and v[0] == "view" and v[2] == group,
                "Invalid or missing group",
            )
            j, part = divmod(len(views) - start, 2 if twin else 1)
            deal = int(v[3])
            legal = csv(v[10])
            require(
                int(v[1]) == 32 * i + 2 * j + part
                and base <= deal < base + 16384
                and 0 <= int(v[5]) <= 3
                and len(v[7]) == len(v[19]) == 16
                and (pair == "picker" or v[7] == v[19])
                and 0 <= int(v[8]) < 52
                and len(set(legal)) == len(legal)
                and 1 <= int(v[9]) <= len(legal)
                and len(csv(v[11])) == len(csv(v[12])) == 4,
                "Invalid view identity, facts or menu",
            )
            if part:
                require(
                    deal == views[-1]["deal"] and csv(v[4])[:-1] == views[-1]["prefix"],
                    "Broken transition",
                )
            elif j:
                require(deal > views[-1]["deal"], "Unordered deals")
            views.append(
                dict(
                    id=int(v[1]),
                    group=group,
                    deal=deal,
                    prefix=csv(v[4]),
                    actor=int(v[5]),
                    phase=v[6],
                    fingerprint=v[7],
                    observer=v[19],
                    played=int(v[8]),
                    groups=int(v[9]),
                    legal=legal,
                    part=part,
                )
            )
        else:
            raise ValueError("Incomplete panel")
        skipped = (
            group == "exchange"
            if pair != "picker"
            else (
                group in ("opening", "alone", "ordinary_bid")
                or group.endswith(("_holder", "_other"))
            )
        )
        require(
            0 <= n <= target
            and len(views) - start == n * (2 if twin else 1)
            and (
                (n == tried == 0)
                if skipped
                else (
                    n <= tried <= 16384
                    and (
                        tried == 16384
                        if n < target
                        else views[-1]["deal"] == base + tried - 1
                    )
                )
            ),
            "Invalid support or selection cutoff",
        )
        support[group] = dict(deals=n, tried=tried)
    require(
        list(rows) == ["verified discovery"] and views, "Missing seal or empty panel"
    )
    return views, support


def requests(views, pair, kind, suite):
    if suite == "search":
        require(pair != "picker", "No search for validation")
        for view in views:
            if view["groups"] >= 2:
                yield view, "search", 96, 1, (0xDC42 << 48) + view["id"]
    else:
        require(suite == "micro", "Invalid suite")
        for view in views:
            for mode, sizes in MODES[pair].items():
                for draws in sizes:
                    n = (
                        1
                        if kind == "heap"
                        else 16
                        if pair == "picker"
                        else 32
                        if draws == 32
                        else 256
                    )
                    yield view, mode, draws, n, (0xDC41 << 48) + view["id"]


def number(token):
    x = struct.unpack(">d", int(token).to_bytes(8, "big"))[0]
    require(math.isfinite(x), "Invalid value")
    return x


def check_search(view, result, counted):
    legal = view["legal"]
    require(
        len(result) == 9 + (1 + len(legal) if counted else 0),
        "Missing search estimates",
    )
    choice, ev, p, initial, confirm, full, cut, grouped, visits = map(int, result[:9])
    number(ev)
    require(
        choice in legal
        and 0 <= number(p) <= 1
        and initial + confirm == 96
        and min(initial, confirm, cut, grouped, visits) >= 0
        and full >= 96,
        "Incomplete search",
    )
    if counted:
        require(number(result[9]) > 0, "Invalid ESS")
        for expected, record in zip(legal, result[10:], strict=True):
            action, value, n, positive, gap, se, paired, stage, contender = (
                record.split(":")
            )
            number(value)
            require(
                int(action) == expected
                and 0 < int(n) <= 96
                and 0 <= number(positive) <= 1
                and int(paired) >= 0
                and contender in ("true", "false")
                and stage,
                "Invalid estimate or order",
            )


def read(path, views, pair, kind, suite):
    lines = iter(path.read_text().splitlines())
    token, fields = METRICS[kind]
    supported = set(fields)
    if kind == "counted":
        name, keys = next(lines, "- -").split()
        supported = set(keys.split(","))
        required = (
            set(COUNT) - {"capacity"} if pair != "picker" else {"plans", "splits"}
        )
        require(
            name == "counters" and required <= supported <= set(COUNT),
            "Counter coverage mismatch",
        )
    rows = []
    for view, mode, draws, n, seed in requests(views, pair, kind, suite):
        words = next(lines, "").split()
        require(
            words[:7]
            == ["row", str(view["id"]), mode, str(draws), str(n), str(seed), token],
            "Missing or reordered request",
        )
        data = dict(zip(fields, map(int, words[7 : 7 + len(fields)]), strict=True))
        result = words[7 + len(fields) :]
        require(
            all(
                (k == "net" or v >= 0) and (k in supported or v == 0)
                for k, v in data.items()
            ),
            "Invalid counters",
        )
        data = {k: v for k, v in data.items() if k in supported}
        if kind == "heap":
            require(
                data["peak"] >= max(data["held"], data["net"])
                and data["requested"] >= data["peak"]
                and data["allocations"] >= data["reallocations"],
                "Bad heap balance",
            )
        if kind == "plain":
            require(data["ns"] > 0, "Missing clock")
        if mode == "search":
            check_search(view, result, kind == "counted")
        else:
            emitted, last, rng, sequence, masks = result
            require(
                int(emitted) == n * (1 if pair == "picker" else draws)
                and all(0 <= int(x) < 2**64 for x in (last, rng, sequence)),
                "Bad stream",
            )
            if pair == "picker":
                require(
                    len(csv(masks)) == 4 and all(0 <= x < 2**52 for x in csv(masks)),
                    "Missing picker masks",
                )
            else:
                require(masks == "-", "Unexpected cards")
                if kind == "counted":
                    require(data["draws"] == n * draws, "Draw count mismatch")
        rows.append(
            dict(view=view, mode=mode, draws=draws, n=n, data=data, result=result)
        )
    require(
        rows and list(lines) == [f"verified {len(rows)}"], "Incomplete or extra results"
    )
    return rows


def compare(before, after, reference=None):
    """Allow changes to plan construction, split materialization and storage only."""
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        for field in ("view", "mode", "draws", "n", "result"):
            require(a[field] == b[field], f"{field} mismatch at row {i}")
        for key in set(COUNT) - MUTABLE:
            require(
                a["data"].get(key) == b["data"].get(key), f"{key} mismatch at row {i}"
            )
        if reference is not None:
            ref = reference[i]
            require(
                (a["view"], a["mode"], a["draws"])
                == (ref["view"], ref["mode"], ref["draws"]),
                "Wrong reference",
            )
            if a["mode"] == "search":
                require(
                    a["result"] == ref["result"][:9], "Changed search vs counted run"
                )
            elif "ns" in a["data"]:
                require(
                    a["result"][:3] == ref["result"][:3]
                    and a["result"][4] == ref["result"][4],
                    "Stream drift",
                )
            elif a["mode"] == "validate":
                require(a["result"][4] == ref["result"][4], "Picker drift")
    if reference is not None:
        require(len(before) == len(reference), "Wrong reference size")


def replay_heap(a, b):
    # The first search may retain one thread-local tree spare.
    x, y = a["data"], b["data"]
    search = a["mode"] == "search"
    allowed = (0, 19456) if search and a["view"]["id"] == 0 else (0,)
    require(x["net"] == y["net"] and x["net"] in allowed, "Residual allocation")
    if search:
        require(
            x["marks"] == y["marks"] == x["held"] == y["held"] == 0,
            "Unexpected search marks",
        )
    else:
        require(x["marks"] == y["marks"] == a["n"], "Missing root marks")


def buffer_parity(kind, before, after):
    """Reuse can change final capacity on a reply, never its partition or stream."""
    for a, b in zip(before, after, strict=True):
        x, y = a["data"], b["data"]
        standalone = a["mode"] == "private"
        if kind == "counted":
            require(set(x) == set(y) == set(COUNT), "Missing storage counters")
            require(
                all(x[k] == y[k] for k in COUNT if k != "capacity"),
                "Changed buffer work",
            )
            require(x["draws"] == x["deals"], "Missing private draws")
            if standalone:
                require(
                    x == y
                    and x["plans"] == a["n"]
                    and x["deal_hash"] == int(a["result"][3]),
                    "Changed standalone plan",
                )
        elif kind == "heap":
            replay_heap(a, b)
            if standalone:
                require(x == y, "Changed standalone heap")
        else:
            raise ValueError("Unexpected buffer mode")


def profile(text):
    """Compare all native dc30 profile records except the changed storage counters."""
    rows = [
        r
        for r in text.splitlines()
        if r.startswith(
            (
                "case ",
                "plan ",
                "digest ",
                "decision ",
                "work ",
                "cost ",
                "vraag ",
                "paired ",
                "action ",
                "gap_se ",
            )
        )
    ]
    scenarios = (
        "opening",
        "declaration",
        "troel",
        "troela",
        "alone",
        "swapped",
        "refused",
        "open",
        "void",
        "ordinary_play",
    )
    labels = [f"{s}_{a}" for s in scenarios for a in "AB"]
    require(
        [r.split()[1] for r in rows if r.startswith("case ")] == labels,
        "Incomplete profile cases",
    )
    digests = [r.split() for r in rows if r.startswith("digest ")]
    expected = [
        (label, name) for label in labels for name in ("tickets", "deals", "path")
    ]
    require(
        [(r[1], r[2]) for r in digests] == expected
        and all(
            len(r) == 5 and int(r[3]) >= 0 and re.fullmatch("[0-9a-f]{16}", r[4])
            for r in digests
        ),
        "Missing profile digests",
    )
    starts = [i for i, line in enumerate(rows) if line.startswith("case ")]
    for start, end in zip(starts, [*starts[1:], len(rows)], strict=True):
        case = rows[start:end]
        actions = [r.split() for r in case if r.startswith("action ")]
        menu = [r.split()[1] for r in case if r.startswith("paired ")]
        require(
            menu
            and list(dict.fromkeys(r[1] for r in actions)) == menu
            and all(len(r) == 15 for r in actions),
            "Incomplete private profile actions",
        )
    for tag in ("decision ", "work "):
        require(
            sum(r.startswith(tag) for r in rows) == len(labels),
            "Missing profile decisions",
        )
    return rows


def compact_parity(kind, before, after):
    """Only bytes per positive split may change on the matched search path."""
    for a, b in zip(before, after, strict=True):
        x, y = a["data"], b["data"]
        if kind == "heap":
            replay_heap(a, b)
            continue
        require(
            kind == "counted" and set(x) == set(y) == set(COUNT),
            "Incomplete compact counters",
        )
        require(
            all(x[k] == y[k] for k in COUNT if k != "capacity"),
            "Changed split workload",
        )
        require(
            x["capacity"] == 32 * x["splits"] and y["capacity"] == 24 * x["splits"],
            "Wrong split payload",
        )
        require(x["deals"] == x["draws"], "Incomplete exact draw")
        if a["mode"] == "search":
            require(
                x["plans"] >= 1 and x["draws"] == 96 + x["plans"] - 1,
                "Wrong exact fallback count",
            )
        else:
            require(
                x["plans"] == a["n"] and x["splits"] % a["n"] == 0,
                "Wrong component plans",
            )


def root_splits(micro):
    roots = {
        r["view"]["id"]: r["data"]["splits"] // r["n"]
        for r in micro
        if r["mode"] == "regular" and r["draws"] == 0
    }
    for r in micro:
        require(
            r["data"]["splits"] == r["n"] * roots.get(r["view"]["id"], -1),
            "Inconsistent per-plan splits",
        )
    return roots


def split_work(roots, searches):
    """Separate one root from the cumulative private fallback plans."""
    work = []
    for row in searches:
        view, data = row["view"], row["data"]
        require(view["id"] in roots, "Missing regular construction")
        root = roots[view["id"]]
        fallback = data["plans"] - 1
        extra = data["splits"] - root
        require(
            extra >= 0 and (fallback > 0 or extra == 0), "Unexplained fallback splits"
        )
        work.append(
            dict(
                id=view["id"],
                root_splits=root,
                fallback_plans=fallback,
                fallback_splits=extra,
                root_bytes=[32 * root, 24 * root],
                fallback_bytes=[32 * extra, 24 * extra],
            )
        )
    return work
