"""Render reconciled historical pricing charges for one exact proof."""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean

import numpy as np

from .costs import HIGH, MODES, NAMES


def paired(rows, stat):
    grouped = {}
    for c in rows:
        a, b = stat(c["measures"])
        g = grouped.setdefault(c["seed"], np.zeros(2))
        g += [a, b]
    a = np.array(list(grouped.values()))
    s = a.sum(0)
    rng = np.random.default_rng(20270103)
    samples = a[rng.integers(len(a), size=(10000, len(a)))].sum(1)
    lo, hi = np.quantile(samples[:, 0] / samples[:, 1], [0.025, 0.975])
    return f"{s[0] / s[1]:.2%} [{lo:.2%}, {hi:.2%}]"


def report(root, proof):
    data = {}
    text = """# How much work goes into rare alternatives?

These are measured **tree visits** in a test-only v2 build. A pricing call evaluates every legal action available to an earlier bidder, under that bidder's hypothetical hand. This is separate from costing the current choice. The high group includes all suit alternatives for Abondance 11, 12, Solo with or without trump, and Solo slim. The invitation and acceptance visits are nested under the bid being priced. Direct plus both nested columns equals total historical work. The exact shortcut retains the menu and the mixture. Preserving the probabilities matters even for alternatives near the uniform floor.

The following fixed 96-sweep cost pilots compare the same voluntary decisions and stream at each depth. The equal-budget experiment is separate. All shares are ratios of sums. Intervals resample whole synthetic deals 10,000 times including repeated views. These deliberately stage-balanced roots cannot estimate how often a decision occurs in play. Savings apply to the diagnostic proof under this workload, with no speed claim.

"""
    text += f"Proof setting **{proof}**. Cut uses the missing-trump bound. Share uses the same-suit all-loss proof. Both enables the two together.\n\n"
    for panel in ("natural", "deeper", "stress", "actor"):
        folder = root / (panel + "-" + proof)
        if not folder.exists():
            continue
        d = json.loads((folder / "summary.json").read_text())
        data[panel] = d
        for e in (4, 16):
            by = d["cost"][str(e)]
            denom = by["All"]["visits"]
            text += f"## {panel} · {e} worlds\n\n"
            if panel in ("natural", "deeper"):
                rows = [r for r in d["cases"] if r["effort"] == e]
                total = d["totals"][str(e)]["visits"]
                ratio = paired(
                    rows, lambda m: (m["All"]["visits"], m["All"]["total_visits"])
                )
                prop = paired(
                    rows,
                    lambda m: (
                        m.get("High", {}).get("visits", 0),
                        m["All"]["total_visits"],
                    ),
                )
                saved = paired(
                    rows, lambda m: (m["All"]["saved"], m["All"]["total_visits"])
                )
                text += f"Across {len(rows)} positions on {len(set(c['seed'] for c in rows))} deals, pricing cost {denom:,} of {total:,} visits, {ratio}. High contracts alone cost {prop} of the entire search. The proof saved {saved} of total visits.\n\n"
            else:
                total = None
            text += "| Family | Prices | Observed | Direct visits | Invitations | Acceptances | Share of pricing | Share of search | Saved visits |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|\n"
            for name in ("All", "High", *dict.fromkeys(NAMES.values())):
                if name not in by:
                    continue
                k = by[name]
                share = f"{k['visits'] / total:.2%}" if total else "—"
                text += f"| {name} | {k['count']:,} | {k['observed']:,} | {k['direct']:,} | {k['iv']:,} | {k['av']:,} | {k['visits'] / denom:.2%} | {share} | {k['saved']:,} |\n"
            text += "\n"
            if panel == "actor":
                text += "Own-hand opening prices, four seeds. Six deliberately enriched historic synthetic hands, then four ordinary controls. No observed choice is supplied here. The weights describe the model.\n\n| Seed | Proxy leaders | High family mass | Minimum | Maximum |\n|---|---|---:|---:|---:|\n"
                for seed in dict.fromkeys(r["seed"] for r in d["actors"]):
                    menus = [
                        r["menu"]
                        for r in d["actors"]
                        if r["seed"] == seed and r["depth"] == e
                    ]
                    leaders = Counter(
                        NAMES[max(menu, key=lambda r: r[1])[0]] for menu in menus
                    )
                    mass = [
                        sum(p for i, _, p in menu if NAMES[i] in HIGH) for menu in menus
                    ]
                    text += f"| {seed} | {', '.join(k + ' × ' + str(v) for k, v in leaders.items())} | {mean(mass):.2%} | {min(mass):.2%} | {max(mass):.2%} |\n"
                text += "\n"
    if not data:
        raise ValueError("No complete cost panels")
    path = root / (proof + ".md")
    temp = path.with_suffix(".new")
    temp.write_text(text + "[Build identity](probe.json)\n")
    temp.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("proof", choices=sorted(MODES.keys() - {"full"}))
    args = parser.parse_args()
    report(args.study, args.proof)
