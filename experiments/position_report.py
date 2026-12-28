"""Read-only, self-contained dashboard for the private position benchmark."""

import json
import math
from collections import defaultdict
from html import escape
from pathlib import Path
from statistics import fmean

STYLE = """
body{margin:auto;max-width:1160px;padding:32px 22px;background:#f6f5ee;color:#153a34;font:16px/1.5 system-ui;font-variant-numeric:tabular-nums}
header,section{display:flex;gap:12px;flex-wrap:wrap;justify-content:space-between}
header{font-weight:650;font-size:14px;letter-spacing:1px}h1{font-size:clamp(25px,4vw,40px);margin:12px 0}
h2{font-size:22px;margin:26px 0 6px}p,small{color:#49645f;margin:6px 0 14px}
article{flex:1;background:#e1eee7;border-radius:10px;padding:14px;min-width:145px}
strong{font-size:26px;display:block}progress{width:100%;accent-color:#147465;height:12px}
table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{text-align:right;padding:8px 10px;border-bottom:1px solid #d5dfd9}
td:first-child,th:first-child{text-align:left}th{font-size:14px;background:#e6ede7}
div{overflow:auto}summary{cursor:pointer;font-weight:650}details{margin:14px 0}
td:nth-child(n+4):nth-last-child(-n+2){white-space:normal;min-width:110px}
"""

PHASES = {
    "bid": "Bid",
    "alone": "Unjoined Vraag",
    "exchange": "Exchange",
    "play": "Card",
}
SPLITS = {"dev": "Development", "holdout": "Holdout", "diagnostic": "Diagnostics"}
SOURCES = {
    "ordinary": "Ordinary deals",
    "constructed": "Constructed cases",
    "diagnostic": "Diagnostic cases",
}


def _read(path):
    """A final record may still be flushing, including a partial UTF-8 character."""
    data = {}
    if path.exists():
        with path.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                row = json.loads(line)
                if row["id"] in data:
                    raise ValueError(f"Duplicate position {row['id']} in {path}")
                data[row["id"]] = row
    return data


def _table(headers, rows):
    def cells(tag, items):
        return (
            "<tr>"
            + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in items)
            + "</tr>"
        )

    return (
        "<div><table>"
        + cells("th", headers)
        + "".join(cells("td", row) for row in rows)
        + "</table></div>"
    )


def _estimate(observations):
    """Mean over positions with a cluster-robust standard error over deal seeds."""
    if not observations:
        return "—"
    mean = fmean(value for _, value in observations)
    residuals = defaultdict(float)
    for seed, value in observations:
        residuals[seed] += value - mean
    n = len(residuals)
    spread = sum(r * r for r in residuals.values())
    if n < 2 or not spread:
        return f"{mean:+.2f} [—]"
    radius = 1.96 * math.sqrt(spread * n / (n - 1)) / len(observations)
    return f"{mean:+.2f} [{mean - radius:+.2f}, {mean + radius:+.2f}]"


def _ratio(count, total):
    return f"{count}/{total} ({count / total:.0%})" if total else "—"


def compare(cases, reviews, run, baseline=None):
    """Score only the two actual choices on the same review's action values."""
    gaps = []
    matched = available = missing = 0
    for case in cases:
        i = case["id"]
        if i not in run:
            continue
        review = reviews.get(i)
        other = review if baseline is None else baseline.get(i)
        if not other:
            missing += baseline is None
            continue
        available += 1
        chosen, previous = run[i]["choice"], other["choice"]
        matched += chosen == previous
        if not review:
            continue
        values = {a: v for a, v, n in review["actions"] if n and v is not None}
        if chosen in values and previous in values:
            gaps.append((case["seed"], values[chosen] - values[previous]))
    return (
        len(gaps),
        available + missing - len(gaps),
        _estimate(gaps),
        _ratio(sum(v <= -1 for _, v in gaps), len(gaps)),
        _ratio(matched, available),
    )


def _mean(values, fmt="+.2f"):
    return format(fmean(values), fmt) if values else "—"


def _total(rows, field):
    if any(row.get(field) is None for row in rows):
        return None
    return sum(row[field] for row in rows)


def _rate(rows, field):
    count = _total(rows, field)
    elapsed = _total(rows, "elapsed_ms")
    return count * 1000 / elapsed if elapsed and count is not None else None


def _work(rows):
    visits = _total(rows, "visits")
    draws = _total(rows, "draws")
    full = _total(rows, "full")

    def count(value):
        return "—" if value is None else f"{value:,.0f}"

    return (
        len(rows),
        count(visits),
        count(visits / len(rows)) if visits is not None else "—",
        count(draws),
        count(full),
        *(count(_rate(rows, k)) for k in ("visits", "draws", "full")),
    )


def _budget(row):
    return ("fixed", row["fixed"]) if row.get("fixed") else ("clock", row["ms"])


def _timing(rows):
    elapsed = _total(rows, "elapsed_ms")
    wall = _total(rows, "wall_ms")
    timed = [r for r in rows if not r.get("fixed") and r["ms"]]
    budgets = {_budget(r) for r in rows}
    return (
        ", ".join(
            f"{n:,} {'draws' if mode == 'fixed' else 'ms'}"
            for mode, n in sorted(budgets)
        ),
        f"{elapsed / len(rows):,.2f}",
        f"{wall / len(rows):,.2f}" if wall is not None else "—",
        f"{elapsed / 1000:,.2f}",
        f"{wall / 1000:,.2f}" if wall is not None else "—",
        _ratio(sum(r["elapsed_ms"] > r["ms"] for r in timed), len(timed)),
    )


def _relative(ids, run, other):
    a, b = ([data[i] for i in ids] for data in (run, other))

    def ratio(x, y):
        return f"{x / y:.2f}×" if y and x is not None else "—"

    return (
        len(ids),
        ratio(_total(a, "elapsed_ms"), _total(b, "elapsed_ms")),
        ratio(_total(a, "wall_ms"), _total(b, "wall_ms")),
        ratio(_total(a, "visits"), _total(b, "visits")),
        *(ratio(_rate(a, k), _rate(b, k)) for k in ("visits", "draws", "full")),
    )


def _estimates(ids, run, reviews):
    """Compare forecasts on the same action, in original review action order."""
    (
        own,
        deep,
        best,
        positive,
        deep_positive,
        best_positive,
        errors,
        close,
        effective,
    ) = ([] for _ in range(9))

    def aligned(row, key, j):
        values = row.get(key) or []
        return values[j] if j < len(values) else None

    for i in ids:
        r, ref = run[i], reviews[i]
        for j, (action, value, n) in enumerate(ref["actions"]):
            if action != r["choice"] or not n or value is None:
                continue
            if r.get("value") is not None and ref.get("value") is not None:
                own.append(r["value"])
                deep.append(value)
                best.append(ref["value"])
                gap = abs(value - ref["value"])
                close.append(gap <= 0.1)
                se = aligned(ref, "gap_se", j)
                if se is not None:
                    errors.append(gap <= 1.96 * se)
            pos = aligned(ref, "positive_actions", j)
            if pos is not None and r.get("positive") is not None:
                positive.append(r["positive"])
                deep_positive.append(pos)
                if ref.get("positive") is not None:
                    best_positive.append(ref["positive"])
            if ref.get("effective") is not None:
                effective.append(ref["effective"])
            break
    return (
        len(own),
        _mean(own),
        _mean(deep),
        _mean(best),
        _mean([a - b for a, b in zip(own, deep, strict=True)]),
        _mean(positive, ".1%"),
        _mean(deep_positive, ".1%"),
        _mean(best_positive, ".1%"),
        _mean(close, ".0%"),
        _mean(errors, ".0%"),
        _mean(effective, ",.0f"),
    )


def _behavior(phase, rows, offered):
    # Stable action IDs from rust/src/rl/game.rs, 13 ranks per suit from deuce.
    choices = [row["choice"] for row in rows]
    if phase == "Bid":
        bids = {
            "Pass": {52},
            "Vraag": {53},
            "Join": {54},
            "Piccolo": {55},
            **{
                f"Abondance {9 + i}": set(range(56 + i * 4, 60 + i * 4))
                for i in range(4)
            },
            "Miserie": {72},
            "Open": {73},
            "Solo": set(range(74, 79)),
            "Solo slim": {79},
        }
        counts = []
        for name, actions in bids.items():
            # Multiple available suits still represent one opportunity to bid.
            n = sum(not actions.isdisjoint(options) for options in offered)
            if n:
                taken = sum(choice in actions for choice in choices)
                counts.append(f"{name} {_ratio(taken, n)}")
        return " · ".join(counts)
    if phase == "Card":
        return f"Mean rank {fmean(c % 13 + 2 for c in choices):.2f} · ace high (14)"
    if phase == "Unjoined Vraag":
        return f"Accepted {_ratio(choices.count(80), len(rows))}"
    return f"Kept {_ratio(choices.count(82), len(rows))}"


def _matched_choices(phase, cases, run, reviews):
    common = [c for c in cases if c["id"] in run and c["id"] in reviews]
    if not common:
        return None
    offered = [c["legal"] for c in common]

    def choices(data):
        return _behavior(phase, [data[c["id"]] for c in common], offered)

    return len(common), choices(run), choices(reviews)


def _section(cases, reviews, confirmations, runs):
    phases = defaultdict(list)
    for case in cases:
        phase = PHASES[case["phase"]]
        if len(case["legal"]) == 1:
            phase = f"Forced {phase.lower()}"
        phases[phase].append(case)
    status, quality, paired, work, timing, rates, estimates, behavior = (
        [] for _ in range(8)
    )
    matched_behavior, independent = [], []
    for phase, group in sorted(phases.items()):
        ids = {c["id"] for c in group}
        status.append(
            (
                phase,
                len(ids),
                len(ids & reviews.keys()),
                len(ids & confirmations.keys()),
            )
        )
        forced = phase.startswith("Forced")
        for label, data in [
            ("Deep review", reviews),
            ("Confirmation", confirmations),
            *runs,
        ]:
            rows = [data[i] for i in ids if i in data]
            if rows:
                if phase != "Exchange":
                    work.append((label, phase, *_work(rows)))
                timing.append((label, phase, *_timing(rows)))
                if not forced:
                    options = [c["legal"] for c in group if c["id"] in data]
                    behavior.append(
                        (label, phase, len(rows), _behavior(phase, rows, options))
                    )
        if forced or phase == "Exchange":
            continue
        confirmed = [case for case in group if case["id"] in confirmations]
        if confirmed:
            quality.append(
                (
                    "Review vs confirmation",
                    phase,
                    *compare(confirmed, confirmations, reviews),
                )
            )
        for index, (label, run) in enumerate(runs):
            answered = ids & run.keys()
            if not answered:
                continue
            quality.append((label, phase, *compare(group, reviews, run)))
            # Freeze both choices before looking at the confirmation draws.
            # Otherwise taking the maximum over many noisy estimates gives
            # the reviewer an artificial advantage.
            if confirmed and answered & confirmations.keys():
                independent.append(
                    (label, phase, *compare(confirmed, confirmations, run, reviews))
                )
            reviewed = answered & reviews.keys()
            if patterns := _matched_choices(phase, group, run, reviews):
                matched_behavior.append((label, phase, *patterns))
            if reviewed:
                estimates.append((label, phase, *_estimates(reviewed, run, reviews)))
            # The reviewer gets a deeper clock. Candidate-to-candidate comparisons
            # require identical clocks or identical fixed draw counts.
            common = [
                i for i in reviewed if _budget(run[i])[0] == _budget(reviews[i])[0]
            ]
            if common:
                rates.append(
                    (label, "Deep review", phase, *_relative(common, run, reviews))
                )
            for name, base in runs[:index]:
                common = {
                    i
                    for i in answered & base.keys()
                    if _budget(run[i]) == _budget(base[i])
                }
                if common:
                    matched = [c for c in group if c["id"] in common]
                    paired.append(
                        (label, name, phase, *compare(matched, reviews, run, base))
                    )
                    rates.append((label, name, phase, *_relative(common, run, base)))
                    break

    page = []

    def add(title, columns, rows):
        if rows:
            page.extend([f"<h3>{title}</h3>", _table(columns.split("|"), rows)])

    add(
        "Search work and timing",
        "Player|Decision|Done|Visits|Visits/turn|Draws|Evaluations|Visits/s|Draws/s|Evaluations/s",
        work,
    )
    add(
        "Decision time",
        "Player|Decision|Budget|Search ms|Wall ms|Search total s|Wall total s|Over clock",
        timing,
    )
    add(
        "Matched work · player ÷ comparison",
        "Player|Comparison|Decision|Cases|Search time|Wall time|Visits/turn|Visits/s|Draws/s|Evaluations/s",
        rates,
    )
    columns = "Decision|Scored|Unresolved|Mean gap [95%]|Loss ≥ 1|Same choice"
    add("Against deeper review", "Player|" + columns, quality)
    add("Original choices rescored on fresh deals", "Player|" + columns, independent)
    add("Change from first matching run", "Player|Baseline|" + columns, paired)
    add(
        "Forecasts for the chosen action",
        "Player|Decision|Pairs|Own EV|Review EV|Review pick|Optimism|Own P+|Review P+|Pick P+|Within 0.1|Within noise|Effective draws",
        estimates,
    )
    add(
        "Choices on the same positions",
        "Player|Decision|Cases|Player choices|Deep review choices",
        matched_behavior,
    )
    add(
        "Choice patterns",
        "Player|Decision|Cases|Observed choices · bids taken / offered",
        behavior,
    )
    add("Coverage", "Decision|Cases|Reviewed|Confirmed", status)
    return "".join(page)


def render(directory: Path) -> str:
    cases = _read(directory / "cases.jsonl")
    reviews = _read(directory / "reviews.jsonl")
    confirmations = _read(directory / "confirmations.jsonl")
    runs = []
    progress = []
    for label, rows in [("Reviews", reviews), ("Confirmations", confirmations)]:
        path = directory / f"{label.lower()}.json"
        spec = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        progress.append((label, rows, spec.get("total", len(cases))))
    for settings in sorted(
        (directory / "runs").glob("*/settings.json"),
        key=lambda p: (p.stat().st_mtime_ns, p),
    ):
        spec = json.loads(settings.read_text(encoding="utf-8"))
        name = spec["name"]
        if "engine" in spec:
            name += f" · {settings.parent.name}"
        data = _read(settings.parent / "results.jsonl")
        split = spec.get("split", "all")
        total = sum(split == "all" or c["split"] == split for c in cases.values())
        if spec.get("limit") is not None:
            total = min(total, spec["limit"])
        if spec.get("fixed"):
            name += " · fixed"
            for row in data.values():
                row.setdefault("fixed", spec["fixed"])
        progress.append((name, data, spec.get("total", total)))
        runs.append((name, data))

    page = [
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="15">
<title>Wiezen position review</title><style>{STYLE}</style>
<header>WIEZEN / POSITION BENCHMARK <span>{len(cases):,} cases · refreshes every 15 s</span></header>
<h1>Search performance</h1><section>"""
    ]
    for label, data, total in progress:
        done = len(cases.keys() & data.keys())
        visits = _total(list(data.values()), "visits")
        draws = _total(list(data.values()), "draws")
        counts = f"{visits:,} visits" if visits is not None else ""
        if draws is not None:
            counts += f" · {draws:,} draws"
        page.append(
            f'<article>{escape(label)}<strong>{done:,} / {total:,}</strong><progress value="{done}" max="{max(1, total)}"></progress><small>{counts}</small></article>'
        )
    page.append("""</section><p>Rates use search time. Wall time includes replay. Draws count completed deals shared across actions. Evaluations count completed action searches. Matched ratios above 1 mean more work, longer time or higher throughput on the same cases.</p>
<details><summary>How to read the comparisons</summary>
<p>Gap is the reviewer’s estimated seat points for the player’s choice minus those for the comparison choice. Higher is better. A loss is a gap of −1 or worse. These are estimates from deeper search, without proof of optimality or actual game results.</p>
<p>The baseline is the earliest run with the same clock or fixed draw count. Confirmations repeat the review independently. Fresh-deal scoring freezes both original choices and values them using only confirmation draws. This subset includes extra close calls. Missing review values are unresolved. Exact agreement counts matching choices. Forced moves and exchanges are timing diagnostics. Compare choices on the same positions while runs finish at different rates.</p>
<p>Own and review EV estimate points for the same action. Optimism is own minus review. Review pick is the reviewer’s estimate of its own choice. P+ estimates the chance of gaining points. Practical ties are within 0.1 point of the review pick. Within noise means the gap is within 1.96 paired standard errors, which does not establish equivalence.</p>
<p>Approximate 95% ranges cluster by deal seed. Small samples and repeated checks limit precision. A dash indicates missing data or insufficient variation.</p></details>""")
    groups = defaultdict(list)
    for row in cases.values():
        groups[row["split"], row["source"]].append(row)
    for split in SPLITS:
        for source in SOURCES:
            if (split, source) in groups:
                page.append(f"<h2>{SPLITS[split]} · {SOURCES[source]}</h2>")
                page.append(
                    _section(groups[split, source], reviews, confirmations, runs)
                )
    page.append("</html>")
    return "".join(page)
