"""Check sealed actor price records for a scale-only contrast, without running Rust."""

import argparse
import json
import math
from itertools import groupby
from pathlib import Path

from experiments.ordered_measure import blocks, check
from experiments.ordered_study.costs import prices
from experiments.ordered_study.files import position, read
from rl.measurement import digest

from .volunteer import SHA, SOURCE, key
from .volunteer_checks import priced, stage


def menus(root, info, offers, scale, repeat):
    name = f"prices-{scale}-{repeat}"
    commands = (root / name / "bank.in").read_text().splitlines()
    for c, line in zip(offers, commands, strict=True):
        fields = line.split()
        check(
            fields[:4] == [*position(c).split(), "actor", "1"]
            and fields[4:6]
            == [
                str(key(domain + repeat, c["cluster"], c["turn"]))
                for domain in (0xDCA5, 0xDCA8)
            ]
            and fields[6:] == ["4", "2", str(scale), "0.05", "0.5"],
            f"Wrong actor request in {name}",
        )
    path = stage(root, info, name, commands, meter=0)
    groups = groupby(prices(path.parent / "prices"), lambda row: int(row["case"]))
    with path.open() as f:
        for i, (c, block, (j, rows)) in enumerate(
            zip(offers, blocks(f), groups, strict=True)
        ):
            check(i == j, f"Misordered meter in {name}")
            meter = list(rows)
            visits = priced(c, block, meter, 4)["visits"]
            for row, charge in zip(block[1:], meter, strict=True):
                check(
                    row[3:] == [charge["points"], charge["probability"]]
                    and math.isfinite(float(row[3])),
                    f"Price tokens disagree in {name} case {i}",
                )
            yield block, meter, visits


def compare(two, one):
    """Match raw tokens even when different decimal strings round to the same float."""
    base, charges, visits = two
    sharp, other, _ = one
    check(base[0] == sharp[0], "Case changed")
    best = max(float(row[3]) for row in base[1:])
    changed = 0
    for a, b, x, y in zip(base[1:], sharp[1:], charges, other, strict=True):
        check(a[:4] == b[:4], "Price changed")
        check(
            all(x[k] == y[k] for k in x if k != "probability"),
            f"Work or ticket changed at case {x['case']} action {a[2]}",
        )
        if float(a[3]) == best:
            check(float(b[4]) + 1e-14 >= float(a[4]), "Top price lost mass")
        changed += float(a[4]) != float(b[4])
    if any(float(row[3]) != best for row in base[1:]):
        check(changed, "Unequal prices but identical probabilities")
    else:
        check(not changed, "Equal prices but changed probabilities")
    return len(charges), changed, visits


def audit(root):
    (info,) = read(root / "probe.json")
    check(
        info["sha"] == SHA == digest(root / "probe") and info["revision"] == SOURCE,
        "Wrong probe",
    )
    (sealed,) = read(root / "sealed.json")
    check(
        sealed == {f: digest(root / f) for f in ("games.jsonl", "offers.jsonl")},
        "Unsealed panel",
    )
    offers = read(root / "offers.jsonl")
    actions = changed = visits = 0
    for repeat in range(3 if offers else 0):
        arms = [menus(root, info, offers, s, repeat) for s in (2, 1)]
        for two, one in zip(*arms, strict=True):
            n, delta, cost = compare(two, one)
            actions += n
            changed += delta
            visits += cost
    return dict(
        offers=len(offers),
        menus=3 * len(offers),
        actions=actions,
        changed_probabilities=changed,
        visits_per_scale=visits,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(audit(parser.parse_args().root), sort_keys=True))
