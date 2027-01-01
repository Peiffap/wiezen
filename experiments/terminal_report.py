"""Audit matched terminal receipts and measure error against private continuations."""

import collections
import random
import re
import statistics
import sys
from pathlib import Path


def records(path, tag):
    pattern = rf"(?:^|\.\.\. ){tag} (.+)$"
    return [row.split() for row in re.findall(pattern, path.read_text(), re.MULTILINE)]


def frozen(root, opportunities):
    branches = records(root / "freeze.log", "branch")
    ops = records(root / "freeze.log", "op")
    receipt = records(root / "freeze.log", "frozen")
    if len(ops) != opportunities or receipt != [
        [str(opportunities), str(len(branches))]
    ]:
        raise ValueError("Incomplete auction freeze")
    ids = {x[0]: x for x in branches}
    if len(ids) != len(branches) or len({o[2] for o in ops}) != len(ops):
        raise ValueError("Repeated branch or board")
    expected = set()
    for role, index, seed, seat, other in ops:
        if role not in ("0", "1"):
            raise ValueError("Unknown focal role")
        target = 53 + int(role)
        options = [target, 52] + ([int(other)] if other != "52" else [])
        for action in options:
            identity = f"{role}-{index}-{action}"
            expected.add(identity)
            row = ids[identity]
            if row[1:4] != [seed, seat, str(action)] or row[6 + int(row[4])] != str(
                action
            ):
                raise ValueError("Wrong board, player or action")
    if set(ids) != expected:
        raise ValueError("Unexpected branch")
    return ops, branches


def metrics(values):
    rng = random.Random(97165)
    runs = sorted(
        statistics.mean(rng.choices(values, k=len(values))) for _ in range(10000)
    )
    return statistics.mean(values), runs[250], runs[9749]


def report(root, ops, branches):
    private = records(root / "private.log", "private")
    double = records(root / "solver.log", "dd")
    for tag in ("private", "dd"):
        log = root / ("private.log" if tag == "private" else "solver.log")
        if records(log, f"{tag}_complete") != [[str(len(branches))]]:
            raise ValueError(f"{tag} incomplete")
    if len(private) != len(double) or len(private) != len(branches):
        raise ValueError("Mismatched branch counts")
    labelled = {}
    counts = collections.Counter()
    proofs = collections.Counter()
    work = [0] * 5
    for branch, a, b in zip(branches, private, double, strict=True):
        if (
            len(a) != 8
            or len(b) != 7
            or a[0] != b[0]
            or a[0] != branch[0]
            or a[1] != b[1]
        ):
            raise ValueError("Settlement receipt disagreement")
        low, r1, r2 = map(int, a[2:5])
        status, value, proof = b[2:5]
        if status not in {"redeal", "exact", "clock", "nodes", "unsupported"}:
            raise ValueError("Unknown solver status")
        solved = status in {"redeal", "exact"}
        exact = int(value) if solved else low
        if not solved and value != "-":
            raise ValueError("Unresolved score supplied")
        if status == "redeal" and (branch[5] != "redeal" or any([low, r1, r2, exact])):
            raise ValueError("Incorrect redeal settlement")
        labelled[a[0]] = (low, exact, (r1 + r2) / 2, solved, status)
        counts[status] += 1
        proofs[proof] += 1
        for i, val in enumerate(a[5:] + b[5:]):
            work[i] += int(val)

    groups = collections.defaultdict(list)
    for role, index, _, _, alternative in ops:
        offer = 53 + int(role)
        a = labelled[f"{role}-{index}-{offer}"]
        b = labelled[f"{role}-{index}-{alternative}"]
        private_gap, hybrid_gap, deeper_gap = (a[k] - b[k] for k in range(3))
        fully_solved = a[3] and b[3] and ("exact" in (a[4], b[4]))
        row = (private_gap, hybrid_gap, deeper_gap, fully_solved)
        groups[role].append(row)
        groups["all"].append(row)
    text = [
        "# Double-dummy terminal scoring for Vraag and Meegaan",
        "",
        f"{len(ops)} distinct opportunities and {len(branches)} frozen terminal branches.",
        "Bidding used the live-reference policies on private views. Each terminal contract was fixed before either scorer ran.",
        "A capped exact solve replaced the eight-sweep private label only when solved. Two separate 24-sweep private replays supply a comparison target.",
        "",
        "| Role | Fully solved contrasts | Rank changes | Private mean absolute gap error | Hybrid error | Hybrid minus private error, 95% deal interval |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for key, name in (("0", "Vraag"), ("1", "Meegaan"), ("all", "All")):
        rows = groups[key]
        done = sum(solved for _, _, _, solved in rows)
        changed = sum((x > 0) != (y > 0) for x, y, _, _ in rows)
        a = [abs(x - z) for x, _, z, _ in rows]
        b = [abs(y - z) for _, y, z, _ in rows]
        center, low, high = metrics([y - x for x, y in zip(a, b, strict=True)])
        text.append(
            f"| {name} | {done}/{len(rows)} | {changed}/{len(rows)} | {statistics.mean(a):.3f} | "
            f"{statistics.mean(b):.3f} | {center:+.3f} [{low:+.3f}, {high:+.3f}] |"
        )
    text += [
        "",
        f"Terminal results by status: {', '.join(f'{k} {v}' for k, v in sorted(counts.items()))}.",
        f"Certified Vraag thresholds: {proofs['made']} made and {proofs['down']} down.",
        f"Private search visits: {work[0]:,} cheap and {work[1] + work[2]:,} for the two deeper checks.",
        f"Solver wall time summed across branches: {work[4] / 1_000_000:.1f} seconds. "
        f"Known solver nodes: {work[3]:,}. Request timeouts can leave node counts unreported.",
        "",
        "These are training-label comparisons, using deeper private play as a proxy for human play. The comparison uses the preselected best non-offer and includes all unresolved deals through fallback.",
    ]
    advance = all(
        sum(r[3] for r in groups[k]) * 2 >= len(groups[k]) for k in ("0", "1")
    )
    mean, _, hi = metrics([abs(y - z) - abs(x - z) for x, y, z, _ in groups["all"]])
    if len(ops) > 2:
        text += [
            "",
            "**Decision.** "
            + (
                "Test a small joint fit on these labels. Confirm with fresh private-scored deals before any player change."
                if advance and mean <= -0.10 and hi < 0
                else "Keep private terminal labels for the joint fit. The solver did not meet the coverage and error gate for this panel."
            ),
        ]
    (root / "report.md").write_text("\n".join(text) + "\n")
    print(text[-1])


if __name__ == "__main__":
    root = Path(sys.argv[1])
    ops, branches = frozen(root, int(sys.argv[2]))
    if sys.argv[3] == "freeze":
        with (root / "branches.in").open("x") as f:
            for row in branches:
                print(*row, file=f)
    else:
        report(root, ops, branches)
