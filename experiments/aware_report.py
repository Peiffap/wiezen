"""Read-only cross-policy scoring of the native frozen auction pilot."""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

from experiments.ordered_measure import check, estimate
from rl.measurement import digest

ARMS = ("A", "V2", "G0", "G1", "G2", "V16", "G16")
WORK = (
    "visits outer inner outer_worlds inner_worlds invitations invitation_visits "
    "optouts optout_visits outer_calls outer_missing inner_calls inner_missing standalone remaining"
).split()


def sources(path):
    rows = []
    for line in path.read_text().splitlines():
        deal, prefix, seed, proxy, draws, effort = line.split()
        check(
            all(str(int(x)) == x and 0 <= int(x) < 2**64 for x in (deal, seed, proxy)),
            "Ambiguous source",
        )
        check(1 <= int(draws) <= 4096 and 1 <= int(effort) <= 32, "Invalid budget")
        rows.append(((deal, seed, proxy), prefix, int(draws), int(effort)))
    check(bool(rows), "Empty pilot")
    return rows


def probability(words):
    x = list(map(float, words))
    check(
        all(0 < p <= 1 for p in x) and math.isclose(sum(x), 1, abs_tol=1e-10),
        "Invalid probability",
    )
    return x


def parse(path, arm, requests, parents):
    records = iter(line.split() for line in path.read_text().splitlines())

    def take(name):
        row = next(records, [])
        check(row and row[0] == name, f"Expected {name}")
        return row[1:]

    check(take("arm") == [arm], "Mismatched policy")
    for p in parents:
        check(tuple(take("source")) == p, "Missing ancestor")
    used = {v for p in parents for v in p[1:]}
    inherited = {p[0] for p in parents}
    result = []
    left = None
    for i, (source, prefix, draws, effort) in enumerate(requests):
        deal, seed, probe = source
        check(
            tuple(take("source")) == source
            and deal not in inherited
            and seed != probe
            and not used.intersection((seed, probe)),
            "Contaminated or changed source",
        )
        used.update((seed, probe))
        index, view, actor, history, chosen, n, width, ess = take("case")
        check(
            (int(index), history, int(n), int(width)) == (i, prefix, draws, effort)
            and 0 <= int(actor) < 4
            and 0 < float(ess) <= draws + 1e-8,
            "Bad case or effort",
        )
        prices = {}
        for tag, *row in records:
            if tag == "vraag":
                break
            check(tag == "price", "Missing price")
            action, value, count, positive, se, gap, paired = row
            check(
                action not in prices
                and int(count) == draws
                and 0 <= float(positive) <= 1
                and math.isfinite(float(value))
                and 0 <= int(paired) <= draws
                and (se == "-" or math.isfinite(float(se)) and float(se) >= 0)
                and (gap == "-" or math.isfinite(float(gap))),
                "Invalid price",
            )
            prices[action] = float(value)
        else:
            raise ValueError("Missing Vraag outcomes")
        vraag = list(map(int, row))
        check(
            len(vraag) == 4
            and min(vraag) >= 0
            and sum(vraag) in (0, draws)
            and chosen in prices,
            "Invalid branches",
        )
        proxies = {}
        for worlds in (16 if arm in ("G16", "V16") else 4, 1):
            effort_id, label, *fit = take("fit")
            n, top, count, mass, *entries = take("proxy")
            menu, values, raw, adjusted = zip(
                *(entry.split(":") for entry in entries), strict=True
            )
            probs = probability(adjusted)
            base = probability(raw)
            check(
                int(effort_id) == int(n) == worlds
                and label == chosen
                # Review rows are ranked by EV. Only the proxy and fit use legal order.
                and len(menu) == len(prices)
                and set(menu) == prices.keys()
                and (not proxies or menu == tuple(next(iter(proxies.values()))["p"]))
                and top in menu
                and all(math.isfinite(float(v)) for v in values),
                "Changed legal menu or fit label",
            )
            check(
                [s.split(":") for s in fit]
                == [[a, p] for a, p in zip(menu, raw, strict=True)],
                "Fit and forecast differ",
            )
            check(
                0 <= float(mass) <= int(count) + 1e-10
                and (int(count) > 0 or base == probs),
                "Unsupported transfer",
            )
            proxies[worlds] = dict(
                p=dict(zip(menu, probs, strict=True)),
                raw=base,
                support=int(count),
                mass=float(mass),
                top=top,
                values=list(map(float, values)),
            )
        work = dict(zip(WORK, map(int, take("work")), strict=True))
        check(
            min(work.values()) >= 0
            and work["inner_missing"] <= work["inner_calls"]
            and work["outer_missing"] <= work["outer_calls"]
            and work["outer"] + work["inner"] <= work["visits"]
            and work["invitation_visits"] + work["optout_visits"] <= work["inner"],
            "Excess work",
        )
        check(
            left is None
            or left - work["visits"] - work["standalone"] == work["remaining"],
            "Incorrect visit accounting",
        )
        left = work["remaining"]
        result.append(
            dict(
                deal=deal,
                prefix=prefix,
                actor=actor,
                view=view,
                choice=chosen,
                prices=prices,
                ess=float(ess),
                work=work,
                vraag=vraag,
                proxies=proxies,
            )
        )
    check(
        take("done") == [str(len(requests)), str(left)] and next(records, None) is None,
        "Incomplete pilot",
    )
    return result


def distance(x, y):
    check(x.keys() == y.keys(), "Different menus")
    return 0.5 * sum(abs(x[k] - y[k]) for k in x)


def forecast(p, chosen):
    return [math.log(p[chosen]), sum((v - (a == chosen)) ** 2 for a, v in p.items())]


def aggregate(rows):
    return estimate((r["deal"], x) for r, x in rows)


def separation(views, worlds):
    """Report separation between scripted low and high holdings, controlling raw top."""
    groups = defaultdict(list)
    for r in views:
        groups[r["prefix"], r["deal"]].append(r["proxies"][worlds])
    result = []
    for prefix in sorted({k[0] for k in groups}):
        rows = [v for (k, _), v in groups.items() if k == prefix]
        if len(rows) != 2:
            continue
        for a, b in zip(*rows, strict=True):
            if a["top"] != b["top"] or list(a["p"]) != list(b["p"]):
                continue

            def margin(r):
                first, second, *_ = sorted(r["values"], reverse=True)
                return first - second

            result.append(
                dict(
                    prefix=prefix,
                    top=a["top"],
                    margin_difference=abs(margin(a) - margin(b)),
                    tv=distance(a["p"], b["p"]),
                )
            )
    return result


def compare(arms, worlds):
    """Price independent choice labels using recorded probabilities only."""
    summary = {}
    for arm, views in arms.items():
        if worlds not in views[0]["proxies"]:
            continue
        repeats = defaultdict(list)
        for r in views:
            repeats[r["deal"], r["prefix"]].append(r)
        check(
            all(
                len(v) == 2
                and v[0]["view"] == v[1]["view"]
                and v[0]["actor"] == v[1]["actor"]
                for v in repeats.values()
            ),
            "Expected two independent repeats",
        )

        def p(row):
            return row["proxies"][worlds]["p"]

        cross = {}
        for target, labels in arms.items():
            samples = []
            baseline = arms["V16" if worlds == 16 else "V2"]
            for r, t, base_row in zip(views, labels, baseline, strict=True):
                x = forecast(p(r), t["choice"])
                base = forecast(p(base_row), t["choice"])
                samples.append((r, x + [a - b for a, b in zip(x, base, strict=True)]))
            cross[target] = aggregate(samples)
        summary[arm] = dict(
            cross=cross,
            prefixes={
                prefix: aggregate(
                    (r, [p(r).get("54", 0.0), int(r["choice"] == "54")])
                    for r in views
                    if r["prefix"] == prefix and "54" in p(r)
                )
                for prefix in sorted({r["prefix"] for r in views if "54" in p(r)})
            },
            discrimination=separation(views, worlds),
            support=aggregate(
                (
                    r,
                    [
                        r["proxies"][worlds]["support"],
                        r["proxies"][worlds]["mass"],
                        int(r["proxies"][worlds]["support"] == 0),
                    ],
                )
                for r in views
            ),
            repeat=aggregate(
                (a, [int(a["choice"] != b["choice"]), distance(p(a), p(b))])
                for a, b in repeats.values()
            ),
        )
    return summary


def report(folder):
    lineage = []
    inputs = {}

    def load(name, arm, requests, ancestors):
        path = folder / name
        inputs[name] = digest(path)
        return parse(path, arm, requests, ancestors)

    for i in range(3):
        path = folder / f"cases{i}.in"
        inputs[path.name] = digest(path)
        req = sources(path)
        if i < 2:
            load(f"fit{i}.out", f"G{i}", req, lineage)
            lineage.extend(r[0] for r in req)
            if i == 0:
                parent = lineage.copy()
    arms = {
        arm: load(
            arm + ".out",
            arm,
            req,
            parent if arm == "G1" else lineage if arm == "G2" else [],
        )
        for arm in ARMS
    }
    for group in zip(*arms.values(), strict=True):
        check(
            len({(v["view"], v["actor"], tuple(v["proxies"][1]["p"])) for v in group})
            == 1,
            "Mismatched actor views",
        )
    for i in range(len(req)):
        for worlds in (1, 4, 16):
            raw = [
                rows[i]["proxies"][worlds]
                for rows in arms.values()
                if worlds in rows[i]["proxies"]
            ]
            check(
                all(
                    r["values"] == raw[0]["values"]
                    and r["top"] == raw[0]["top"]
                    and r["raw"] == raw[0]["raw"]
                    for r in raw
                ),
                "Changed standalone probe",
            )
    transitions = {}
    for a, b in (
        ("A", "V2"),
        ("V2", "G0"),
        ("G0", "G1"),
        ("G1", "G2"),
        ("G0", "G2"),
        ("V16", "G16"),
    ):
        worlds = 16 if a == "V16" else 4
        transitions[f"{a}/{b}"] = aggregate(
            (
                x,
                [
                    int(x["choice"] != y["choice"]),
                    distance(x["proxies"][worlds]["p"], y["proxies"][worlds]["p"]),
                ],
            )
            for x, y in zip(arms[a], arms[b], strict=True)
        )
    returns = aggregate(
        (a, int(a["choice"] == c["choice"] != b["choice"]))
        for a, b, c in zip(arms["G0"], arms["G1"], arms["G2"], strict=True)
    )
    work = {}
    for arm, rows in arms.items():
        totals = {k: sum(r["work"][k] for r in rows) for k in WORK[:-1]}
        work[arm] = dict(
            totals=totals,
            ess=aggregate((r, r["ess"]) for r in rows),
            vraag=[sum(x) for x in zip(*(r["vraag"] for r in rows), strict=True)],
        )
    return dict(
        inputs=inputs,
        requests=len(req),
        deals=len({r[0][0] for r in req}),
        work=work,
        transitions=transitions,
        returns=returns,
        forecasts={n: compare(arms, n) for n in (1, 4, 16)},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(report(parser.parse_args().folder), indent=2, allow_nan=False))
