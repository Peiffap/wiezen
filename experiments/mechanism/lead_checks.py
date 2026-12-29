"""Reconcile work and matched native outputs without inspecting any true holdings."""

import math
import re

from experiments.ordered_measure import ARMS, bank, blocks, check
from experiments.ordered_study.files import position

from .lead_streams import (
    CALLS,
    DRAWS,
    MASK,
    TEACHER_DRAWS,
    WORLDS,
    bank_keys,
    key,
    pricing_key,
)
from .scoring import count_distribution

BRANCHES = ("teacher", "uniform")
HEX = re.compile("[0-9a-f]{16}")


def digest_keys(keys):
    h = 0
    for value in keys:
        h = (h ^ value) * 0x100000001B3 & MASK
    return h


def pair_request(game):
    i = game["cluster"]
    prefix = ",".join(map(str, game["actions"]))
    return f"{key(0, i)} {prefix} {key(2, i)} {key(3, i)}"


def pairs(games, lines):
    result = []
    for i, (game, row) in enumerate(zip(games, lines, strict=True)):
        (
            tag,
            index,
            pre,
            leader,
            contract,
            forced,
            legal,
            a,
            fa,
            u,
            fu,
            observer,
            draws,
            visits,
            private,
        ) = row.split()
        check(
            tag == "pair"
            and int(index) == i
            and game["end"] == "Play"
            and all(HEX.fullmatch(x) for x in (pre, fa, fu))
            and int(leader) in range(4)
            and int(observer) in range(4)
            and leader != observer
            and forced in ("0", "1")
            and 1 <= int(legal) <= 13
            and (forced == "1") == (legal == "1")
            and 0 <= int(a) < 52
            and 0 <= int(u) < 52
            and (a == u) == (fa == fu)
            and min(int(visits), int(private)) >= 0
            and (
                int(draws) == TEACHER_DRAWS
                if forced == "0"
                else a == u and int(draws) == int(visits) == int(private) == 0
            ),
            "Wrong opening pair",
        )
        result.append(
            dict(
                cluster=game["cluster"],
                seed=key(0, game["cluster"]),
                prefix=game["actions"],
                leader=int(leader),
                actor=int(observer),
                forced=int(forced),
                legal=int(legal),
                contract=contract,
                pre=pre,
                draws=int(draws),
                visits=int(visits),
                private=int(private),
                teacher=(int(a), fa),
                uniform=(int(u), fu),
            )
        )
    return result


def jobs(pairs):
    for pair in pairs:
        i = pair["cluster"]
        for repeat in range(2):
            keys = bank_keys(i, repeat)
            for branch in BRANCHES:
                card, obs = pair[branch]
                view = dict(
                    pair, phase="play", prefix=[*pair["prefix"], card], observation=obs
                )
                request = f"{position(view)} {' '.join(map(str, keys))}"
                yield f"deal-{i:02}-{repeat}-{branch}", view, keys, request


def votes(rows, view, first):
    check(len(rows) == WORLDS, "Missing vote")
    keys = []
    total = zeros = 0
    factors = {"S": [], "R": []}
    by_group = {}
    for i, row in enumerate(rows):
        tag, j, pre, legal, size, groups, h, calls, draws, visits, s, r = row
        legal, size, groups, calls, draws, visits = map(
            int, (legal, size, groups, calls, draws, visits)
        )
        smooth, raw = float(s), float(r)
        check(
            tag == "vote"
            and int(j) == i
            and HEX.fullmatch(pre)
            and legal == view["legal"]
            and 1 <= groups <= legal
            and 1 <= size <= legal - groups + 1
            and (groups == 1) == (size == legal)
            and calls == (0 if view["forced"] or groups == 1 else CALLS)
            and draws == calls * DRAWS
            and visits >= 0
            and (calls or visits == 0)
            and 0 < smooth <= 1
            and 0 <= raw <= 1,
            "Invalid vote work or support",
        )
        if view["forced"]:
            check(h == "-" and smooth == raw == 1, "Forced lead had evidence")
        else:
            check(
                int(h) in range(CALLS + 1) and (int(h) == 0) == (raw == 0),
                "Invalid hit count",
            )
            uniform = 1 / legal
            check(
                math.isclose(raw * size, int(h), rel_tol=1e-14),
                "Inconsistent physical support",
            )
            check(
                math.isclose(2 * smooth - raw, uniform, rel_tol=1e-14),
                "Inconsistent lead mixture",
            )
            check(
                by_group.setdefault((legal, size, h), (smooth, raw)) == (smooth, raw),
                "Inconsistent repeated factors",
            )
            if groups == 1:
                check(int(h) == CALLS and smooth == raw == 1 / legal, "Wrong singleton")
        factors["S"].append(smooth)
        factors["R"].append(raw)
        zeros += int(raw == 0)
        keys.extend(first + i * CALLS + k for k in range(calls))
        total += visits
    return total, zeros, keys, factors


def moments(base, values, mass):
    """Audit the emitted factors against the verified native B weights."""
    products = [w * f for w, f in zip(base["weights"]["B"], values, strict=True)]
    peak = max(products)
    check(peak > 0, "Missing positive support")
    shift, total = base["mass"]["B"][:2]
    normalized = [x / peak for x in products]
    first = math.fsum(normalized)
    second = math.fsum(x * x for x in normalized)
    expected = (
        shift + math.log(peak * total),
        first,
        second,
        1 / first,
        first**2 / second,
        WORLDS,
        products.count(0),
    )
    check(
        all(
            math.isclose(x, float(y), rel_tol=1e-11, abs_tol=1e-11)
            for x, y in zip(expected, mass, strict=True)
        ),
        "Unreconciled lead moments",
    )


def forecasts(rows, view, base, factors):
    """Check all arm supports and the identity controls. Rust owns the factors."""
    arms = (*ARMS, "S", "R")
    zeros = factors["R"].count(0)
    owners = {a: {} for a in arms}
    counts = {a: {} for a in arms}
    mass = {}
    for tag, a, *values in rows:
        check(a in arms, "Unknown arm")
        if tag == "mass":
            shift, total, sq, largest, ess, finite, zero = map(float, values)
            check(
                a not in mass
                and math.isfinite(shift)
                and finite == WORLDS
                and zero == (zeros if a == "R" and zeros < WORLDS else 0)
                and 1 <= sq <= total <= WORLDS
                and math.isclose(largest, 1 / total)
                and math.isclose(ess, total**2 / sq)
                and 1 <= ess <= WORLDS + 1e-8,
                "Invalid weight summary",
            )
            mass[a] = values
        elif tag == "owner":
            card = int(values[0])
            p = list(map(float, values[1:]))
            check(
                card in range(52)
                and card not in owners[a]
                and len(p) == 4
                and all(0 <= x <= 1 + 1e-10 for x in p)
                and math.isclose(sum(p), 1)
                and p[view["actor"]] == 0,
                "Invalid owner row",
            )
            owners[a][card] = p
        else:
            seat, kind, *bins = values
            k = int(seat), kind
            check(
                tag == "forecast"
                and int(seat) in range(4)
                and int(seat) != view["actor"]
                and kind in ("T", "H")
                and k not in counts[a],
                "Invalid strength row",
            )
            counts[a][k] = count_distribution(bins, 13 if kind == "T" else 37)
    for a in arms:
        check(
            a in mass
            and len(counts[a]) == 6
            and owners[a].keys() == base["owners"]["B"].keys(),
            "Incomplete arm",
        )
    for a, b in (("A", "U"), ("S", "B"), ("R", "B")):
        if a == "A" or len(set(factors[a])) == 1:
            check(
                mass[a] == mass[b]
                and owners[a] == owners[b]
                and counts[a] == counts[b],
                "Identity changed",
            )
        else:
            moments(base, factors[a], mass[a])
    return owners, {a: list(map(float, mass[a])) for a in arms}


def check_bank(view, keys, lines):
    return parse_bank(view, keys, lines)[0]


def parse_bank(view, keys, lines):
    (rows,) = blocks(lines)
    check(
        rows[-1][0] == "cost" and rows[0][:3] == ["case", "0", "Play"],
        "Missing bank boundary",
    )
    allowed = {
        "case",
        "event",
        "world",
        "support",
        "mass",
        "owner",
        "forecast",
        "vote",
        "lead",
        "cost",
    }
    check(all(r[0] in allowed - {"cost"} for r in rows[:-1]), "Unexpected bank record")
    base = bank(
        view,
        [
            r
            for r in rows
            if r[0] in ("case", "event", "world", "support")
            or (r[0] in ("mass", "owner") and r[1] in ARMS)
        ],
        WORLDS,
    )
    events = [r for r in rows if r[0] == "event"]
    price_keys = [pricing_key(keys[1], int(r[2])) for r in events if r[5] == "include"]
    total, zeros, called, factors = votes(
        [r for r in rows if r[0] == "vote"], view, keys[2]
    )
    (lead,) = [r for r in rows if r[0] == "lead"]
    fallback = zeros == WORLDS
    check(
        list(map(int, lead[1:]))
        == [view["leader"], view["prefix"][-1], view["forced"], int(fallback)],
        "Changed lead",
    )
    owners, mass = forecasts(
        [r for r in rows if r[0] in ("mass", "owner", "forecast")],
        view,
        base,
        factors,
    )
    (
        _,
        cost,
        bid,
        play,
        control,
        worlds,
        calls,
        draws,
        private,
        tickets,
        pricing,
        call_hash,
        zero,
    ) = rows[-1]
    check(
        all(HEX.fullmatch(x) for x in (tickets, pricing, call_hash))
        and int(pricing, 16) == digest_keys(price_keys)
        and int(call_hash, 16) == digest_keys(called)
        and int(zero) == zeros
        and int(private) >= 0
        and (called or int(private) == 0)
        and int(calls) == len(called)
        and int(draws) == DRAWS * len(called)
        and int(control) == 0
        and int(cost) == int(bid) + total
        and int(play) == total
        and base["work"] == [0, 0, int(worlds), int(bid)]
        and sum(int(r[8]) for r in events) == int(worlds)
        and sum(int(r[9]) for r in events) == int(bid)
        and all(int(r[8]) >= 0 and int(r[9]) >= 0 for r in events),
        "Bank digest or work mismatch",
    )
    work = dict(
        visits=int(cost),
        bid=int(bid),
        lead=total,
        controls=int(control),
        worlds=int(worlds),
        calls=len(called),
        draws=int(draws),
        private=int(private),
        zeros=zeros,
        fallback=fallback,
        proposals=WORLDS,
        events=len(price_keys),
        root=tickets,
        pricing=pricing,
        lead_keys=call_hash,
    )
    proposal_rows = [r for r in rows if r[0] == "vote"]
    return work, dict(base, owners=owners, mass=mass, proposals=proposal_rows)
