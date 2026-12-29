"""Audit matched, completed seat settlements. No game or policy runs here."""

import argparse
import json
from itertools import permutations
from pathlib import Path

import numpy as np

CELLS = ("00", "10", "01", "11")
KEYS = {"deal", "repeat", "asker", "responder", *CELLS}
ASSIGNMENTS = {(r, a, b) for r in range(2) for a, b in permutations(range(4), 2)}
CONTRASTS = (
    "asker_vs_ordinary",
    "responder_vs_ordinary",
    "asker_vs_alternative",
    "responder_vs_alternative",
    "asker_both_vs_neither",
    "responder_both_vs_neither",
    "responder_interaction",
)
SEED = 20261229
RESAMPLES = 100_000


def _panel(deals, rows):
    """Match by declared ID, including deals on which nobody asked."""
    if not isinstance(deals, list) or any(
        type(d) is not str or not d.strip() for d in deals
    ):
        raise ValueError("Expected a list of nonempty deal IDs")
    panel = {d: {} for d in deals}
    if len(panel) != len(deals) or len(panel) < 2:
        raise ValueError("Need at least two distinct deals and no duplicates")
    for row in rows:
        if not isinstance(row, dict) or row.keys() != KEYS:
            raise ValueError("Wrong settlement fields")
        deal = row["deal"]
        key = row["repeat"], row["asker"], row["responder"]
        if type(deal) is not str or deal not in panel:
            raise ValueError("Undeclared deal")
        if any(type(x) is not int for x in key) or key not in ASSIGNMENTS:
            raise ValueError("Invalid repeat or assigned seats")
        if key in panel[deal]:
            raise ValueError("Duplicate settlement")
        for cell in CELLS:
            scores = row[cell]
            if (
                not isinstance(scores, list)
                or len(scores) != 4
                or any(type(x) is not int for x in scores)
                or sum(scores) != 0
            ):
                raise ValueError(f"Invalid zero-sum settlement for {deal} {key} {cell}")
        panel[deal][key] = row
    return panel


def _means(group):
    if group.keys() != ASSIGNMENTS:
        raise ValueError("Incomplete assignments or missing deal")
    totals = [[0, 0] for _ in CELLS]
    baseline, sender = {}, {}
    for (repeat, a, b), row in group.items():
        if baseline.setdefault(repeat, row["00"]) != row["00"]:
            raise ValueError("00 changed across assignments")
        if sender.setdefault((repeat, a), row["10"]) != row["10"]:
            raise ValueError("10 changed with the assigned responder")
        for total, cell in zip(totals, CELLS, strict=True):
            total[0] += row[cell][a]
            total[1] += row[cell][b]
    # Rotation identities must hold in integers, before taking averages.
    if totals[0] != [0, 0] or totals[1][0] + 3 * totals[1][1]:
        raise ValueError("Role totals disagree with seat rotations")
    return totals


def _bootstrap(values):
    rng = np.random.default_rng(SEED)
    draws = np.empty((RESAMPLES, len(CONTRASTS)))
    n = len(values)
    batch = max(1, 200_000 // n)
    for start in range(0, RESAMPLES, batch):
        block = draws[start : start + batch]
        indices = rng.integers(n, size=(len(block), n))
        block[:] = values[indices].mean(axis=1)
    return draws


def _pattern(low, high):
    if min(low[4:6]) > 0 and max(high[:2]) < 0:
        if max(high[2:4]) < 0:
            return "prisoners_dilemma"
        if min(low[2:4]) > 0:
            return "coordination"
    return "neither_established"


def summarize(deals, rows):
    """Report the six predeclared effects and a separate interaction."""
    panel = _panel(deals, rows)
    # (physical deal, profile, assigned role). Keep differences paired.
    totals = np.array([_means(group) for group in panel.values()], dtype=float)
    a, r = totals.transpose(2, 1, 0)
    effects = np.column_stack(
        (
            a[1] - a[0],
            r[2] - r[0],
            a[3] - a[2],
            r[3] - r[1],
            a[3] - a[0],
            r[3] - r[0],
            (r[3] - r[1]) - (r[2] - r[0]),
        )
    ) / len(ASSIGNMENTS)
    draws = _bootstrap(effects)
    low, high = np.quantile(draws, [0.05 / 12, 1 - 0.05 / 12], axis=0)
    low[-1], high[-1] = np.quantile(draws[:, -1], [0.025, 0.975])
    loo = (effects.sum(axis=0) - effects) / (len(panel) - 1)
    cells = {}
    for name, (asker, responder) in zip(
        CELLS, totals.mean(axis=0) / len(ASSIGNMENTS), strict=True
    ):
        cells[name] = dict(
            asker=asker, responder=responder, other_two=-asker - responder
        )
    stats = {}
    for i, name in enumerate(CONTRASTS):
        x = effects[:, i]
        stats[name] = dict(
            mean=x.mean(),
            interval=[low[i], high[i]],
            leave_one_out=[loo[:, i].min(), loo[:, i].max()],
            worst=x.min(),
            p05=np.quantile(x, 0.05),
            losses=int((x < 0).sum()),
            ties=int((x == 0).sum()),
            gains=int((x > 0).sum()),
        )
    return dict(
        deals=len(panel),
        games=len(panel) * len(ASSIGNMENTS) * 4,
        seed=SEED,
        resamples=RESAMPLES,
        cells=cells,
        effects=stats,
        interval_pattern=_pattern(low, high),
        scope="Six simultaneous nominal 95% intervals. Interaction separately at 95%. "
        "Conditional on the tested policies. Verify support, precision and replication separately.",
    )


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON field")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "deals", type=Path, help="Preassigned ordered JSON array of deal IDs"
    )
    parser.add_argument(
        "settlements", type=Path, help="Verified flat terminal rows in JSONL"
    )
    args = parser.parse_args()
    deals = json.loads(args.deals.read_text())
    with args.settlements.open() as stream:
        result = summarize(
            deals, (json.loads(line, object_pairs_hook=_unique) for line in stream)
        )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
