"""Read the pinned synthetic opening-lead controls without launching a native test."""

import json
from argparse import ArgumentParser
from pathlib import Path

from experiments.ordered_measure import check
from rl.measurement import digest

from . import lead_checks as checks
from .lead_cost import charge, failure
from .volunteer import panel

CONTROL_CAP = 4_000_000_000
REQUESTS = {
    "teacher": "0 810 192 0 256",
    "pair": "15 79 700 701",
    "bank": "15 79,30 800 900 1000",
}


def outputs(root, name):
    def path(suffix):
        return root / f"{name}.{suffix}"

    check(
        path("in").read_text().splitlines() == [REQUESTS[name]],
        "Unexpected control input",
    )
    check(digest(path("capped")) == digest(path("plain")), "Capped result drift")
    short = path("short.log").read_text()
    plain = path("plain.log").read_text()
    check("1 passed;" in plain and "charged " not in plain, "Uncapped control failed")
    check("1 failed;" in short and "charged " not in short, "Invalid short-cap result")
    over = failure(short, 1)
    check(over is not None and over > 0, "Missing overrun")
    return path("capped").read_text().splitlines(), dict(
        visits=charge(path("capped.log").read_text(), CONTROL_CAP), overshoot=over
    )


def verify(root):
    rows, teacher = outputs(root, "teacher")
    (game,), _ = panel(rows, [REQUESTS["teacher"]])
    rows, pair = outputs(root, "pair")
    (opening,) = checks.pairs([dict(cluster=0, end="Play", actions=[79])], rows)
    # The independent bank control plays a third legal card at the same prefix.
    rows, bank = outputs(root, "bank")
    view = dict(opening, phase="play", prefix=[79, 30], observation="78f36a4087a4bae7")
    detail = checks.check_bank(view, (800, 900, 1000), rows)
    for actual, expected in ((teacher, game), (pair, opening), (bank, detail)):
        check(actual["visits"] == expected["visits"] > 0, "Wrong synthetic debit")
    check(
        detail["calls"] == detail["draws"] == detail["zeros"] == 64
        and detail["fallback"],
        "Expected all 64 synthetic misses and fallback",
    )
    return dict(teacher=teacher, pair=pair, bank=bank, detail=detail)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    print(json.dumps(verify(p.parse_args().root), sort_keys=True))
