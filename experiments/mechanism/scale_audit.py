"""Check sealed actor price records for a scale-only contrast, without running Rust."""

import argparse
import json
import math
from itertools import groupby
from pathlib import Path

from experiments.ordered_measure import blocks, check
from experiments.ordered_study.costs import prices
from experiments.ordered_study.files import position, read

from .volunteer import STUDIES, key, proxy
from .volunteer_checks import priced, sealed_info, stage


def menus(root, info, offers, scale, repeat, *, collect=False):
    name = f"prices-{scale}-{repeat}"
    # For reports stage() also requires exact canonical commands. Keep the
    # audit's independent field and seed checks in both entry points.
    commands = (
        [proxy(c, repeat, 4, scale, STUDIES["scale"][0]) for c in offers]
        if collect
        else (root / name / "bank.in").read_text().splitlines()
    )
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
            result = priced(c, block, meter, 4, full=collect)
            for row, charge in zip(block[1:], meter, strict=True):
                check(
                    row[3:] == [charge["points"], charge["probability"]]
                    and math.isfinite(float(row[3])),
                    f"Price tokens disagree in {name} case {i}",
                )
            yield block, meter, result


def compare(two, one):
    """Match raw tokens even when different decimal strings round to the same float."""
    base, charges, result = two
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
    return len(charges), changed, result["visits"]


def audit(root):
    return paired(root, sealed_info(root), read(root / "offers.jsonl"))


def paired(root, info, offers, *, collect=False):
    """Compare one pair at a time. Only verified numeric menus enter the report."""
    actions = changed = visits = 0
    for repeat in range(3 if offers else 0):
        arms = [menus(root, info, offers, s, repeat, collect=collect) for s in (2, 1)]
        for offer, two, one in zip(offers, *arms, strict=True):
            n, delta, cost = compare(two, one)
            if collect:
                offer["two"].append(two[2])
                offer["one"].append(one[2])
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
