"""Read the synthetic control pack only. No native calls."""

import re
from pathlib import Path

from experiments.ordered_measure import check
from rl.measurement import digest

from . import vraag_checks as checks

MANIFEST = "43640628d247f762c110029389ee4fa9ebddccd3b6746342bf16cfa8bdcb0348"
TEACHER = "0@6@171 1000 1 4 UniformLegal 1 128 2000\n0@7@171 3000 2 4 A 1 1 4000\n"
CASES = ((6, [53], 2), (4, [53, 52], 16), (5, [52, 53, 52, 52], 2))


def inputs(*, pilot=False):
    yield "teacher", TEACHER
    for r in range(4):
        rows = []
        for i, (seat, prefix, n) in enumerate(CASES):
            if pilot and n == 2:
                n = 1
            offset = 1000 * r + i * 10
            rows.append(
                f"0@{seat}@171 {','.join(map(str, prefix))} {n} {501 + i} {601 + i + 1000 * r} {701 + offset} {801 + offset}\n"
            )
        yield f"bank{r}", "".join(rows)


def charge(log, remaining):
    records = [s.split() for s in log.splitlines() if s.split()[:1] == ["charged"]]
    check(
        log.count("charged ") == 1
        and log.count("test result:") == 1
        and len(records) == 1
        and len(records[0]) == 3
        and re.search(r"(?m)^test result: ok\. 1 passed; 0 failed;", log),
        "Wrong charge marker",
    )
    used, left = map(int, records[0][1:])
    check(min(used, left) >= 0 and used + left == remaining, "Visit balance mismatch")
    return used


def bank_cost(text, r, bases):
    lines = iter(text.splitlines())
    total = 0
    for i, (_, prefix, n) in enumerate(CASES):
        # The synthetic actions start at seat zero and have no matching teacher.
        v = dict(
            actor=len(prefix) % 4,
            declared=False,
            events=[(j, a, None) for j, a in enumerate(prefix)],
        )
        data = checks.bank(lines, i, v, 601 + i + 1000 * r, n, bases[i])
        check(data["eligible"] == (i != 0), "Wrong synthetic target")
        total += data["visits"]
    check(next(lines, None) is None, "Extra control output")
    return total


def teacher_cost(text):
    rows = text.splitlines()
    check(
        [s for s in rows if s.startswith("observer ")]
        == ["observer 0 1 3 38 - -", "observer 1 3 3 38 - -"],
        "Changed matched teacher observers",
    )
    total = 0
    for i in range(2):
        steps = [s.split() for s in rows if s.startswith(f"step {i} ")]
        check(
            steps
            and [int(s[2]) for s in steps] == list(range(len(steps)))
            and rows.count(("end 0 Done Solo_slim", "end 1 Auction Auction")[i]) == 1,
            "Incomplete teacher control",
        )
        for step in steps:
            visits = int(step[9])
            check(
                visits >= 0
                and (not visits or int(step[6]) > 1)
                and (i or step[3] not in ("Auction", "Alone") or visits == 0),
                "Teacher skip charged",
            )
            total += visits
    return total


def preflight(smoke: Path):
    manifest = smoke.parent / "files.sha256"
    files = {p.name: digest(p) for p in smoke.iterdir()}
    checksums = [s.split() for s in manifest.read_text().splitlines()]
    check(
        digest(manifest) == MANIFEST
        and len(files) == len(checksums) == 37
        and files == {name: h for h, name in checksums},
        "Changed controls manifest",
    )
    for name, n in (("controls", 7), ("fallback", 1)):
        check(
            f"test result: ok. {n} passed; 0 failed;"
            in (smoke / f"{name}.log").read_text(),
            "Missing native control",
        )
    bases = [{} for _ in CASES]
    totals = {}
    for name, expected in inputs():
        check((smoke / f"{name}.in").read_text() == expected, "Changed control inputs")
        text = (smoke / f"{name}.plain").read_text()
        total = (
            teacher_cost(text)
            if name == "teacher"
            else bank_cost(text, int(name[-1]), bases)
        )
        plain = (smoke / f"{name}.plain.log").read_text()
        short = (smoke / f"{name}.short.log").read_text()
        check(
            total > 1
            and files[f"{name}.plain"] == files[f"{name}.capped"]
            and charge((smoke / f"{name}.capped.log").read_text(), total) == total
            and "test result: ok. 1 passed; 0 failed;" in plain
            and "charged " not in plain
            and "test result: FAILED." in short
            and "charged " not in short
            and re.search(r"visit cap exceeded by 1\b", short),
            "Control debit mismatch",
        )
        totals[name] = total
    return dict(
        manifest=digest(manifest),
        visits=totals,
        inputs=[files[f"{s}.in"] for s in totals],
    )
