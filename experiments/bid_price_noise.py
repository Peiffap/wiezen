"""One offline readback of #201, using the retired reader only in an isolated CLI."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

READER = "8840d9591b1fa5a0d9cb0417e13debb07ed30e33a8f1178f42e26a131c144c53"
COMPLETE = "4f0f853510b2c36dba3a546525c22ce30770fed65dcd9f4a2f8a75fa0c8d9ac9"
LABELS = "c30e7234fa93bd998e021f57edd0932023515f476b9e17ba9d526005f5dc7efe"
REPORT = "17c15fd2e72ef053f6945f0376bc3e943b84413b7e7c6692fbe18a65cc6972ae"
REPS = (0, 2, 3, 4)
HANDS = tuple(i for i in range(96) if i // 4 % 4 == 0)
ARMS = ("A", "v2")
METRICS = ["U"] + [f"{arm}.{k}" for arm in (*ARMS, "A-v2") for k in "DVR"]
PAIRS = list(combinations(range(4), 2))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def same(x, y):
    require(np.allclose(x, y, rtol=0, atol=1e-12), "Brier identity failed")


def components(errors):
    """Four streams × (A, v2, U) × cards × absolute seats, with one-hot truth subtracted."""
    require(errors.shape[:2] == (4, 3) and np.isfinite(errors).all(), "Bad streams")
    require((errors[:, 2] == errors[0, 2]).all(), "Unit control changed")
    u = errors[0, 2] ** 2
    e = errors[:, :2]
    d = (e**2).mean(axis=0) - u
    variation = np.stack([(e[i] - e[j]) ** 2 / 2 for i, j in PAIRS])
    cross = np.stack([e[i] * e[j] - u for i, j in PAIRS])
    v = variation.mean(axis=0)
    # Carry the independently computed residual into the aggregation checks.
    residual = cross.mean(axis=0)
    same(d - v, residual)
    same((d - v).sum(axis=-1), residual.sum(axis=-1))
    metrics = np.stack([d, v, residual], axis=1)
    terms = np.stack([u, *metrics[0], *metrics[1], *(metrics[0] - metrics[1])])
    return terms, variation, cross


def view_values(case, label, streams):
    require(set(streams) == set(REPS), "Missing bank-zero repeat")
    actor = case["actor"]
    cards = sorted(c for c, mask in label["feasible"].items() if mask.bit_count() > 1)
    row = {
        k: case[k] for k in ("id", "cluster", "world", "generator", "actor", "prefix")
    }
    m = sum(s != actor for s, _ in case["events"])
    row.update(
        position=case["cluster"] % 4 + 1,
        cards=len(cards),
        m=m,
        fingerprint=case["observation"],
    )
    prices = [streams[r][0] for r in REPS]
    require(len(set(prices)) == 4, "Duplicate price key")
    row["prices"] = prices
    if not cards:
        return row
    owner = np.eye(4)[[label["truth"][c] for c in cards]]
    errors = (
        np.array(
            [
                [[streams[r][1][a][c] for c in cards] for a in ("A", "B", "U")]
                for r in REPS
            ]
        )
        - owner
    )
    archive = np.array(
        [[streams[r][2][a]["brier"] for a in (*ARMS, "U")] for r in REPS]
    )
    same((errors**2).sum(axis=-1).mean(axis=-1), archive)
    if m == 0:
        same(errors[:, :2], errors[:, 2:3])
    terms, variation, cross = components(errors)
    seats = terms.mean(axis=1).T
    same(seats[actor], 0)
    offsets = {str(k): seats[(actor + k) % 4].tolist() for k in range(1, 4)}
    total = seats.sum(axis=0)
    check_terms(total)
    same(total, np.sum(list(offsets.values()), axis=0))
    same(total[[1, 4]], (archive[:, :2] - archive[:, 2:]).mean(axis=0))
    roles = defaultdict(list)
    for seat in range(4):
        if seat != actor:
            for tag in ("primary", "partner"):
                if label[tag] == str(seat):
                    roles[tag].append(seats[seat])
    row.update(
        full=total.tolist(),
        offsets=offsets,
        roles={
            tag: dict(n=len(v), values=np.mean(v, axis=0).tolist())
            for tag, v in roles.items()
        },
    )
    # Keep all six per-card contributions, ordered by the named streams.
    row["card_ids"] = cards
    row["pairs"] = [
        dict(
            repeats=[REPS[i], REPS[j]],
            V=v.sum(axis=-1).tolist(),
            cross=x.sum(axis=-1).tolist(),
        )
        for (i, j), v, x in zip(PAIRS, variation, cross, strict=True)
    ]
    return row


def selected(root, views, truth, saved, checks, panel, measure):
    """Consume both siblings in archive order. Only the half-power call contributes."""
    by_view = defaultdict(dict)
    first = {}
    event_views = {}
    for rep in REPS:
        with (root / f"banks-{rep}/bank.out").open() as f:
            blocks = measure.blocks(f)
            for c in views:
                if rep not in panel.repetitions(c["cluster"]):
                    continue
                left, right = next(blocks, None), next(blocks, None)
                require(right is not None, "Missing sibling")
                price = panel.seeds(panel.slot(c), rep)[1]
                m, _ = checks.pair(c, left, right, price, panel.N)
                checks.check_repeat(first, c, rep, left)
                if c["cluster"] not in HANDS or "later" not in c["stages"]:
                    continue
                # Pricing changes may affect costs and factors, never the bidder's view.
                events = [r[1:7] for r in left if r[0] == "event"]
                require(
                    event_views.setdefault(c["id"], events) == events,
                    "Changed event view across pricing seeds",
                )
                old = saved[c["id"], rep]
                require(
                    all(
                        old[k] == c[k]
                        for k in (
                            "actor",
                            "world",
                            "cluster",
                            "generator",
                            "prefix",
                            "turn",
                            "stages",
                        )
                    )
                    and old["fingerprint"] == c["observation"]
                    and old["m"] == m
                    and old["position"] == c["cluster"] % 4 + 1,
                    "Changed bank identity",
                )
                forecast = checks.totals(c, left, price, 0.5, panel.N)
                label, _ = truth[c["id"]]
                # Archived support and feasibility checks include singleton cards.
                score = measure.score(c, forecast, label)
                require(score["cards"] == old["cards"], "Card support changed")
                records = by_view[c["id"]]
                require(rep not in records, "Duplicate stream")
                records[rep] = (price, forecast["owners"], old["values"])
            require(next(blocks, None) is None, "Extra paired records")
    for c in views:
        if c["cluster"] in HANDS and "later" in c["stages"]:
            yield view_values(c, truth[c["id"]][0], by_view.pop(c["id"]))
    require(not by_view, "Extra view")


def check_terms(x):
    same(x[..., 1::3] - x[..., 2::3], x[..., 3::3])
    same(x[..., 1:4] - x[..., 4:7], x[..., 7:])


def estimate(hands, bootstrap):
    if not hands:
        return None
    ids = sorted(hands)
    x = np.array([np.mean(hands[i], axis=0) for i in ids])
    check_terms(x)
    avg = x.mean(axis=0)
    check_terms(avg)
    means = bootstrap(ids) @ x / len(ids)
    check_terms(means)
    lo, hi = np.quantile(means, [0.025, 0.975], axis=0)
    loo = None
    if len(ids) > 1:
        leave = (x.sum(axis=0) - x) / (len(ids) - 1)
        check_terms(leave)
        loo = [leave.min(axis=0).tolist(), leave.max(axis=0).tolist()]
    positions = [x[[i % 4 == j for i in ids]] for j in range(4)]
    return dict(
        hands=len(ids),
        views=sum(map(len, hands.values())),
        mean=avg.tolist(),
        interval=[lo.tolist(), hi.tolist()],
        loo=loo,
        tied=(x == 0).sum(axis=0).tolist(),
        negative=(x < 0).sum(axis=0).tolist(),
        positive=(x > 0).sum(axis=0).tolist(),
        even=np.mean([p.mean(axis=0) for p in positions], axis=0).tolist()
        if all(map(len, positions))
        else None,
    )


def group(rows, assigned, bootstrap):
    cells = defaultdict(lambda: defaultdict(list))
    counts = defaultdict(int)
    role_seats = {"primary": 0, "partner": 0}
    for r in rows:
        i = r["cluster"]
        counts[i] += 1
        if not r["cards"]:
            continue
        cells["full"][i].append(r["full"])
        for k, x in r["offsets"].items():
            cells[k][i].append(x)
        for tag, d in r["roles"].items():
            role_seats[tag] += d["n"]
            cells[tag][i].append(d["values"])

    def support(table):
        return [sum(table.get(i, 0) == k for i in assigned) for k in range(3)]

    result = dict(
        assigned=len(assigned),
        views=len(rows),
        empty=sum(not r["cards"] for r in rows),
        eligible=support(counts),
        scored=support({i: len(v) for i, v in cells["full"].items()}),
        role_seats=role_seats,
    )
    for tag in ("full", "1", "2", "3", *role_seats):
        result[tag] = estimate(cells[tag], bootstrap)
    if result["full"]:
        same(result["full"]["mean"], np.sum([result[k]["mean"] for k in "123"], axis=0))
    return result


def groups(rows, generators, bootstrap):
    frames = {
        g: {(r["cluster"], r["world"]) for r in rows if r["generator"] == g}
        for g in generators
    }
    require(sum(map(len, frames.values())) == len(rows), "Duplicate later view")
    require(
        all(
            i in HANDS and w in (0, 1) for cohort in frames.values() for i, w in cohort
        ),
        "Outside assigned cohort",
    )
    common = set.intersection(*frames.values())
    for g in generators:
        for scope in ("all", "common", "0", "1", "2+"):
            subset = [
                r
                for r in rows
                if r["generator"] == g
                and (
                    scope == "all"
                    or (scope == "common" and (r["cluster"], r["world"]) in common)
                    or scope == ("2+" if r["m"] >= 2 else str(r["m"]))
                )
            ]
            for p in (None, 1, 2, 3, 4):
                assigned = [i for i in HANDS if not p or i % 4 + 1 == p]
                yield dict(
                    generator=g,
                    scope=scope,
                    position=p,
                    **group(
                        [r for r in subset if r["cluster"] in assigned],
                        assigned,
                        bootstrap,
                    ),
                )


def markdown(cells, rows):
    yield "# Pricing variation at later bids"
    yield ""
    yield "**Post hoc diagnostic on 24 assigned hands.** A positive excess (D) means higher owner Brier loss than the unit control U. V measures variation across pricing seeds with the same proposed deals. The residual R = D − V can have either sign."
    yield ""
    yield "Intervals use 10,000 paired whole-hand resamples within opening position. Each hand contributes equally after averaging cards within a view and eligible redraws within a hand."
    yield ""
    yield "| Bidding | Hands | Views | U loss | Arm | D [95% interval] | V [95% interval] | R [95% interval] |"
    yield "|---|---:|---:|---:|---|---:|---:|---:|"
    for g in cells:
        if g["position"] or g["scope"] != "all":
            continue
        s = g["full"]
        if not s:
            yield f"| {g['generator']} | 0 | 0 | — | unavailable | — | — | — |"
            continue
        for arm in (*ARMS, "A-v2"):
            cols = []
            for metric in "DVR":
                j = METRICS.index(f"{arm}.{metric}")
                lo, hi = s["interval"]
                cols.append(f"{s['mean'][j]:+.6f} [{lo[j]:+.6f}, {hi[j]:+.6f}]")
            yield (
                f"| {g['generator']} | {s['hands']} | {s['views']} | {s['mean'][0]:.6f} | {arm} | "
                + " | ".join(cols)
                + " |"
            )
    yield ""
    yield "The six seed pairs share observations. Interpreting V as the conditional variance contribution assumes independent, identically distributed repricings. The residual still includes finite proposal support and selection. These data cannot establish the value of more search or a change in playing strength."
    yield ""
    yield "## Largest increases over U"
    for arm in ARMS:
        j = METRICS.index(arm + ".D")
        adverse = [r for r in rows if r["cards"] and r["full"][j] > 0]
        for r in sorted(adverse, key=lambda r: -r["full"][j])[:3]:
            yield f"- {arm} · {r['id']} · D {r['full'][j]:+.6f} · R {r['full'][j + 2]:+.6f}"
    yield ""
    yield "See [groups](groups.jsonl) for common support, event counts, positions and offsets, [views](views.jsonl) for all adverse cases and pair contributions and [the seal](seal.json) for column order and input hashes."


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def clean(path):
    def git(*args):
        return subprocess.check_output(["git", "-C", path, *args], text=True).strip()

    require((path / ".git").exists(), "Expected a clean checkout root")
    require(
        Path(git("rev-parse", "--show-toplevel")).resolve() == path
        and not git("status", "--porcelain"),
        "Expected a clean checkout root",
    )
    return git("rev-parse", "HEAD")


def verify(base):
    for name, pin in (
        ("study/complete.json", COMPLETE),
        ("truth/seal.json", LABELS),
        ("report/seal.json", REPORT),
    ):
        require(digest(base / name) == pin, "Wrong archive seal")
    folder = base / "report"
    info = json.loads((folder / "seal.json").read_text())
    require(
        (info["source"], info["complete"], info["labels"]) == (READER, COMPLETE, LABELS)
        and len(info["hashes"]) == 6
        and all(digest(folder / f) == h for f, h in info["hashes"].items()),
        "Report drift",
    )


def run(archive, base, out):
    repo = Path(__file__).resolve().parents[1]
    require(
        sys.flags.isolated
        and "experiments" not in sys.modules
        and clean(archive) == READER,
        "Expected isolated archived reader",
    )
    source = clean(repo)
    require(
        not out.exists()
        and not any(out.is_relative_to(p) for p in (archive, repo, base)),
        "Choose a fresh external output",
    )
    verify(base)
    sys.path.insert(0, str(archive))
    from experiments import ordered_measure
    from experiments.mechanism import (
        length_checks,
        length_panel,
        length_seal,
        length_summary,
    )
    from experiments.ordered_study.files import lines, put, read

    def opened():
        return length_seal.opened(
            base / "study", COMPLETE, base / "truth", LABELS, READER
        )

    _, cases, truth = opened()
    saved = read(base / "report/banks.jsonl")
    lookup = {(r["id"], r["repeat"]): r for r in saved}
    require(
        len(lookup) == len(saved)
        and set(lookup)
        == {
            (c["id"], rep)
            for c in cases
            for rep in length_panel.repetitions(c["cluster"])
        },
        "Report coverage changed",
    )
    rows = list(
        selected(
            base / "study",
            cases,
            truth,
            lookup,
            length_checks,
            length_panel,
            ordered_measure,
        )
    )
    cells = list(groups(rows, length_summary.GENERATORS, length_summary.bootstrap))
    text = "\n".join(markdown(cells, rows)) + "\n"
    opened()
    verify(base)
    require(clean(repo) == source and clean(archive) == READER, "Source changed")
    out.mkdir()
    lines(out / "views.jsonl", rows)
    lines(out / "groups.jsonl", cells)
    (out / "report.md").write_text(text)
    put(
        out / "seal.json",
        dict(
            source=source,
            archive=READER,
            complete=COMPLETE,
            labels=LABELS,
            report=REPORT,
            columns=METRICS,
            arms=ARMS,
            repeats=REPS,
            assigned=HANDS,
            hashes={f.name: digest(f) for f in sorted(out.iterdir())},
        ),
    )
    print(out / "seal.json", digest(out / "seal.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("archive", "base", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    # Discard the active experiments package loaded by -m before importing retired code.
    if not sys.flags.isolated:
        os.execv(sys.executable, [sys.executable, "-I", "-B", __file__, *sys.argv[1:]])
    run(args.archive.resolve(), args.base.resolve(), args.out.resolve())
