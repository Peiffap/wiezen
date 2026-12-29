"""Report only independently sealed parity, allocation or paired clock results."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

from experiments.quiet_pair import check_load
from experiments.sampling import audit, build, run
from experiments.sampling.audit import require


def summary(ns, deals):
    """Eight time blocks × two orders × two versions × view rows."""
    require(
        ns.shape == (run.BLOCKS, 2, 2, len(deals)) and (ns > 0).all(),
        "Missing or invalid times",
    )
    versions = ns.sum(axis=(0, 1))
    by_order = ns.sum(axis=(0, 3))
    _, clusters = np.unique(deals, return_inverse=True)
    by_deal = np.array([np.bincount(clusters, weights=times) for times in versions]).T
    by_block = ns.sum(axis=(1, 3))
    rng = np.random.default_rng(0xDC43 << 48)

    def gain(x):
        return 100 * (x[..., 0] / x[..., 1] - 1)

    def interval(x):
        if len(x) < 2:
            return None
        weights = rng.multinomial(len(x), np.full(len(x), 1 / len(x)), 10000)
        return np.quantile(gain(weights @ x), [0.025, 0.975]).tolist()

    orders = gain(by_order)
    deal_ci, block_ci = interval(by_deal), interval(by_block)
    estimates = [*orders, *(deal_ci or [0]), *block_ci]
    return dict(
        deals=len(by_deal),
        throughput_pct=float(gain(by_deal.sum(axis=0))),
        order_ab_ba_pct=orders.tolist(),
        block_ci_pct=block_ci,
        deal_ci_pct=deal_ci,
        block_pct=gain(by_block).tolist(),
        unresolved=min(estimates) <= 0 <= max(estimates),
        worst_view_pct=float(gain(versions.T).min()),
        slower_views=int((versions[1] > versions[0]).sum()),
    )


def read_block(path, sha, ref, reference_pin, pair, suite):
    job = run.sealed(path, sha)
    require(
        (job["reference"], job["pair"], job["stage"], job["suite"])
        == (reference_pin, pair, "plain", suite),
        "Wrong clock block",
    )
    check_load(path)
    views, expected = ref
    ordered = {}
    for label, order in run.orders(job["block"]):
        rows = [
            audit.read(path / (label + "." + side), views, pair, "plain", suite)
            for side in build.SIDES
        ]
        audit.compare(*rows, expected)
        if label != "warmup":
            ordered[order] = [[r["data"]["ns"] for r in side] for side in rows]
    return job, np.asarray(
        [ordered[build.SIDES], ordered[build.SIDES[::-1]]], dtype=float
    )


def describe(records):
    keys = set(records[0]["data"]) - {"ticket_hash", "deal_hash", "path_hash"}
    return {
        k: dict(total=sum(vals), median=median(vals), maximum=max(vals))
        for k in sorted(keys)
        if (vals := [row["data"][k] for row in records])
    }


def groups(rows):
    by = defaultdict(list)
    for i, r in enumerate(rows):
        v = r["view"]
        key = (v["phase"], r["mode"], r["draws"])
        by[(v["group"], v["part"], *key)].append(i)
        if r["mode"] == "search":
            used = r["data"]["draws"] > 0
            by[("active" if used else "no_draws", 0, *key)].append(i)
    return by


def parity(pair, kind, before, after):
    """Cross-check quantities independent of either adapter's plan implementation."""
    for a, b in zip(before, after, strict=True):
        if pair == "private":
            if kind == "counted":
                require(
                    "capacity" not in a["data"] and "capacity" in b["data"],
                    "Unknown private capacity",
                )
                require(
                    a["data"]["deals"] == a["data"]["draws"], "Incomplete private deals"
                )
                if a["mode"] == "private":
                    require(
                        int(a["result"][3]) == a["data"]["deal_hash"],
                        "Mismatched emitted hands",
                    )
                    require(
                        a["data"]["plans"] == a["n"] * a["draws"]
                        and b["data"]["plans"] == b["n"],
                        "Wrong plan counts",
                    )
            elif kind == "heap" and a["mode"] == "private":
                require(
                    a["data"]["marks"] == 0 and b["data"]["marks"] == b["n"],
                    "Wrong live plan marks",
                )
        if pair == "outer" and a["mode"] != "search":
            if kind == "counted":
                require(
                    a["data"]["deals"] == a["data"]["draws"]
                    and a["data"]["plans"] == b["data"]["plans"] == a["n"],
                    "Wrong outer draw or plan counts",
                )
            elif kind == "heap":
                require(
                    a["data"]["marks"] == b["data"]["marks"] == a["n"],
                    "Missing outer live marks",
                )


def load_pair(folder, meta, views, suite, kind, ref=None):
    rows = [
        audit.read(folder / (side + "." + suite), views, meta["pair"], kind, suite)
        for side in build.SIDES
    ]
    audit.compare(*rows, ref)
    if meta["pair"] == "buffer":
        audit.buffer_parity(kind, *rows)
    elif meta["pair"] == "compact":
        audit.compact_parity(kind, *rows)
    else:
        parity(meta["pair"], kind, *rows)
    return rows


def allocation_effects(rows, memory, *, compact=False):
    """Report each decision once, distinct from overlapping diagnostic strata."""
    effects = []
    for x, y, a, b in zip(*rows, *memory, strict=True):
        view = x["view"]
        detail = (
            dict(mode=x["mode"], counted_batches=x["n"], heap_batches=a["n"])
            if compact
            else {}
        )
        effects.append(
            dict(
                **detail,
                id=view["id"],
                phase=view["phase"],
                group=view["group"],
                draws=x["draws"],
                capacity=[x["data"]["capacity"], y["data"]["capacity"]],
                **{k: [a["data"][k], b["data"][k]] for k in audit.HEAP},
            )
        )

    def totals(selected):
        metrics = {}
        for k in ("allocations", "requested", "peak", "net"):
            pairs = [row[k] for row in selected]
            metrics[k] = dict(
                lower=sum(x > y for x, y in pairs),
                higher=sum(x < y for x, y in pairs),
                unchanged=sum(x == y for x, y in pairs),
                maximum=list(map(max, zip(*pairs, strict=True))),
            )
            if k in ("allocations", "requested"):
                metrics[k]["total"] = list(map(sum, zip(*pairs, strict=True)))
        return dict(n=len(selected), **metrics)

    phases = sorted({row["phase"] for row in effects})
    return dict(
        per_view=effects,
        overall=totals(effects),
        phases={
            phase: totals([r for r in effects if r["phase"] == phase])
            for phase in phases
        },
    )


def report(counted, seal, suite, heap=None, blocks=None):
    meta = run.sealed(counted, seal)
    pair = meta["pair"]
    require(meta["stage"] == "counted", "Smoke or partial input")
    if pair in build.REPLAY:
        require(not blocks, "No replay timing")
        run.check_views(counted, "counted")
    views, support = audit.panel(counted / "before.views", pair)
    require(
        support == meta["support"]
        and (counted / "before.views").read_bytes()
        == (counted / "after.views").read_bytes(),
        "Panel drift",
    )
    rows = load_pair(counted, meta, views, suite, "counted")
    result = dict(
        pair=pair,
        suite=suite,
        counts=seal,
        builds=meta["pins"],
        support=support,
        rows=len(rows[0]),
        strata=[],
    )
    if pair == "compact":
        micro = (
            rows
            if suite == "micro"
            else load_pair(counted, meta, views, "micro", "counted")
        )
        roots = audit.root_splits(micro[0])
        if suite == "search":
            result["split_work"] = audit.split_work(roots, rows[0])
        else:
            result["root_splits"] = roots
    if heap:
        path, pin = heap
        stage = run.sealed(path, pin)
        require(
            stage["stage"] == "heap"
            and stage["reference"] == seal
            and stage["pair"] == pair
            and stage["harness"] == meta["harness"],
            "Wrong heap inputs",
        )
        memory = load_pair(path, stage, views, suite, "heap", rows[0])
        result["memory"] = pin
        if pair in build.REPLAY:
            result["allocation_effects"] = allocation_effects(
                rows, memory, compact=pair == "compact"
            )
            result["memory_builds"] = stage["pins"]
    if blocks:
        require(len(blocks) == run.BLOCKS, "Need all eight blocks")
        clocks = []
        pins = None
        for i, (path, pin) in enumerate(blocks):
            job, t = read_block(path, pin, (views, rows[0]), seal, pair, suite)
            require(
                job["block"] == i
                and job["harness"] == meta["harness"]
                and (pins is None or job["pins"] == pins),
                "Wrong block order or builds",
            )
            pins = job["pins"]
            clocks.append(t)
        times = np.asarray(clocks)
        result["blocks"] = [pin for _, pin in blocks]
        result["timed_builds"] = pins
    for (group, part, phase, mode, draws), idx in groups(rows[0]).items():
        sample = [rows[0][i] for i in idx]
        deals = [r["view"]["deal"] for r in sample]
        cell = dict(
            group=group,
            part=part,
            phase=phase,
            mode=mode,
            draws=draws,
            views=len(idx),
            deals=len(set(deals)),
            ids=[r["view"]["id"] for r in sample],
            counted=[describe([arm[i] for i in idx]) for arm in rows],
        )
        if heap:
            cell["heap"] = [describe([arm[i] for i in idx]) for arm in memory]
        if blocks:
            ns = times[:, :, :, idx]
            cell["timing"] = summary(ns, deals)
            cell["timing"]["ns_per_iteration"] = (
                ns.mean(axis=(0, 1, 3)) / sample[0]["n"]
            ).tolist()
            cell["timing"]["per_view_ns"] = (
                ns.mean(axis=(0, 1)) / sample[0]["n"]
            ).tolist()
        result["strata"].append(cell)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("counted", type=Path)
    p.add_argument("seal")
    p.add_argument("suite", choices=["micro", "search"])
    p.add_argument("--heap", nargs=2, metavar=("DIR", "SEAL"))
    p.add_argument("--block", action="append", nargs=2, metavar=("DIR", "SEAL"))
    a = p.parse_args()
    print(
        json.dumps(
            report(
                a.counted,
                a.seal,
                a.suite,
                (Path(a.heap[0]), a.heap[1]) if a.heap else None,
                [(Path(d), s) for d, s in a.block or []],
            ),
            indent=2,
            allow_nan=False,
        )
    )
