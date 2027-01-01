"""Read-only, self-contained dashboard for the private position benchmark."""

import json
import math
import time
from collections import defaultdict
from html import escape
from pathlib import Path
from statistics import fmean

from experiments.position_data import PLAYER_MS, REVIEW_MS, load

METHODS = {
    "rust_a": (
        "Reference player",
        "A full rollout plays one possible deal until the points are settled. "
        "Card search can drop clear losers after the initial comparisons. "
        "In bidding it narrows the field to Pass and up to three leading bids.",
    ),
    "fixed_shortlist": (
        "Original allocation",
        "Confirms Pass and up to three leading non-Pass bids after screening the full menu. "
        "Card pruning uses separate errors for each move.",
    ),
    "contract_ranks": (
        "Speed experiment",
        "Uses the same full rollouts. With ♥5, ♥6 and ♥7 held privately, "
        "it searches one card for the whole run. A public card breaks the group. "
        "This saves repeated work in both bidding and play.",
    ),
    "uniform": (
        "Inference control",
        "Samples all compatible deals uniformly. Knows the auction and past plays, "
        "including proven voids and public cards. Voluntary actions carry no extra weight.",
    ),
    "inference": (
        "Opponent model",
        "Weights compatible hands by earlier bids, passes and card choices. "
        "Keeps overcalled bids as evidence. Uses the same full rollout search as the control.",
    ),
    "ordered": (
        "Experimental auction evidence",
        "Uses the reference allocation. Weights possible deals in bidding and play by "
        "how likely each earlier choice was for its bidder. Skips the acting seat's own bids. "
        "Simulated replies use the reference policy.",
    ),
    "ordered_outer_v2": (
        "Experimental auction evidence v2",
        "Uses the reference allocation with ordered evidence. Each historical bidder "
        "prices its legal options as seat zero, independent of the table seat labels. "
        "The acting seat's own bids supply no weight.",
    ),
    "follow_count": (
        "Opponent model",
        "Uses the same bid evidence as inference. Seeing a particular card when following "
        "suit favors hands with fewer cards of that suit. Updates this evidence after "
        "each simulated play, including in bid continuations.",
    ),
    "stratified": (
        "Sampling experiment",
        "Counts legal deals and spreads draws across equally likely groups. "
        "Common hand patterns occupy more space. It uses full rollouts.",
    ),
    "stratified_ranks": (
        "Combined experiment",
        "Spreads samples across legal deals in both bidding and play. "
        "It groups only consecutive private ranks, just like the strict grouping control.",
    ),
    "incumbent_v1": (
        "Retired card search experiment",
        "Bids like the reference. During play it compares each card with the "
        "current leader on the same deals and stops testing cards that fall "
        "clearly behind. It spends the remaining time on closer choices.",
    ),
    "incumbent_v2": (
        "Retired bid and card search experiment",
        "Uses early card pruning and also drops weak bids before the usual "
        "shortlist. It can skip trailing card options inside simulated games "
        "while evaluating a bid.",
    ),
    "review": (
        "Reviewer",
        "The same Rust engine gets more time and tests every legal option "
        "on the same possible deals. It estimates the points for each choice. "
        "It sees no extra cards and can still be wrong.",
    ),
    "confirm": (
        "Independent recheck",
        "The reviewer repeats selected cases with fresh possible deals. "
        "It scores both original choices again to see whether the gap holds up. "
        "The sample includes extra close calls.",
    ),
}


def method(engine, build):
    role, description = METHODS.get(
        engine, ("Recorded player", "This run has no saved search description.")
    )
    policy = build.get("rust_a_auction")
    selective = policy in (
        "selective_vraag_v1",
        "selective_vraag_v2",
        "selective_vraag_v2_meegaan_v1",
    )
    signal = policy == "vraag_signal_v1" or selective
    if engine == "rust_a" and (policy == "paired_screen_v2" or signal):
        description = (
            "Full rollouts estimate the acting seat's final points. "
            "Bidding compares bids on shared deals, drops clear losers and "
            "rechecks Pass and up to three survivors on fresh deals. "
            "Card pruning uses paired differences on shared deals."
        )
    if policy == "vraag_signal_v1" and engine in ("rust_a", "review", "confirm"):
        description += (
            " Vraag suggests a stronger hand even after passes. The asker expects"
            " responders to take that signal into account."
        )
    if selective and engine == "rust_a":
        description = (
            "While Vraag is legal, the trained asker compares it with the best "
            "alternative on shared deals using hand strength, earlier passes and "
            "the points gap. Later bids use paired screening and private replies. "
            "Card play uses private rollouts."
        )
        if policy == "selective_vraag_v2_meegaan_v1":
            description += (
                " The trained joiner weighs its hand strength and the estimated"
                " points gap between Meegaan and the best alternative."
            )
        if policy in ("selective_vraag_v2", "selective_vraag_v2_meegaan_v1"):
            description += (
                " The longer fit gives the points gap twice its earlier weight."
                " Passes inform the sampled hands without a separate penalty."
            )
    if policy in ("joint_partnership_ev_v2", "joint_auction_play_v3") and engine in (
        "rust_a",
        "review",
        "confirm",
    ):
        description = (
            "The player estimates seat points using the trained asking and joining "
            "models to weigh earlier bids and simulate replies. It selects the "
            "leading search result. Cards use private rollouts."
        )
        if policy == "joint_auction_play_v3":
            description += (
                " Card search also weighs each legal deal using the earlier auction."
            )
    if build.get("rank_grouping") in (
        "completed_tricks_v1",
        "winning_signals_v2",
    ) and engine in (
        "rust_a",
        "fixed_shortlist",
        "review",
        "confirm",
        "uniform",
        "inference",
        "follow_count",
        "ordered",
        "ordered_outer_v2",
        "stratified",
    ):
        description += (
            " Search groups equivalent private cards across gaps left by completed tricks. "
            "The lowest card represents each group."
        )
        if build.get("rank_grouping") == "winning_signals_v2":
            description += " Winning replies in the top live run are evaluated separately before fourth hand."
    return role, description


def _card(name, engine, rows, total, file, spec):
    role, description = method(engine, spec.get("build", {}))
    native, fixed = spec.get("native"), spec.get("fixed", 0)
    if fixed:
        clock = f"Up to {fixed:,} draws per decision"
        role = "Fixed work test"
    else:
        bid, play = REVIEW_MS if engine in ("review", "confirm") else PLAYER_MS
        clock = f"{bid / 1000:g} s per bid · {play / 1000:g} s per card"
    visits, draws = (_total(rows, field) for field in ("visits", "draws"))
    counts = f"{visits:,} visits" if visits is not None else ""
    if draws is not None:
        counts += f" · {draws:,} draws"
    if total is None:
        status = "Waiting for deep review"
    elif len(rows) >= total:
        status = "Complete"
    elif not file.exists():
        status = "Waiting"
    elif time.time() - file.stat().st_mtime < 120:
        status = "Running"
    else:
        status = "No recent results"
    if native:
        counts += f" · build {escape(native[:12])}"
    progress = "Sample pending" if total is None else f"{len(rows):,} / {total:,}"
    return f"""<article><div class="role">{role}</div>
<div class="bar"><h3>{escape(name)}</h3><small>{clock}</small></div>
<p>{description}</p>
<footer><b>{status} · {progress}</b><span>{counts}</span></footer>
<progress aria-label="{escape(name)}" value="{len(rows)}" max="{max(1, total or 0)}"></progress></article>"""


PHASES = {
    "bid": "Bid",
    "alone": "Unjoined Vraag",
    "exchange": "Exchange",
    "play": "Card",
}
SPLITS = {
    "dev": "Development",
    "validation": "Validation",
    "holdout": "Holdout",
    "diagnostic": "Diagnostics",
}
SOURCES = {
    "ordinary": "Ordinary deals",
    "constructed": "Constructed cases",
    "diagnostic": "Diagnostic cases",
}


def _table(headers, rows):
    def cells(tag, items):
        return (
            "<tr>"
            + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in items)
            + "</tr>"
        )

    return (
        '<div class="scroll"><table><thead>'
        + cells("th", headers)
        + "</thead><tbody>"
        + "".join(cells("td", row) for row in rows)
        + "</tbody></table></div>"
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
        count(_total(rows, "grouped")),
        count(_total(rows, "eliminated")),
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


# Action IDs from rust/src/table/game.rs, in auction order.
BIDS = {
    "Pass": {52},
    "Vraag": {53},
    "Join": {54},
    "Abondance 9": set(range(56, 60)),
    "Piccolo": {55},
    "Abondance 10": set(range(60, 64)),
    "Miserie": {72},
    "Abondance 11": set(range(64, 68)),
    "Abondance 12": set(range(68, 72)),
    "Open": {73},
    "Solo": set(range(74, 79)),
    "Solo slim": {79},
}
BID_LABELS = {"Join": "Meegaan", "Open": "Miserie op tafel"}


def _bid_counts(choices, offered):
    for name, actions in BIDS.items():
        # Several legal suits at one level count as one opportunity.
        yield (
            name,
            sum(c in actions for c in choices),
            sum(not actions.isdisjoint(options) for options in offered),
        )


def action_name(action, phase):
    suits = "♥♣♦♠"
    if action < 52:
        rank = (*range(2, 11), "J", "Q", "K", "A")[action % 13]
        return (
            "Request " if phase == "Exchange" else ""
        ) + f"{suits[action // 13]}{rank}"
    if action >= 80:
        return {80: "Play alone", 81: "Decline", 82: "Keep"}[action]
    name = next(name for name, ids in BIDS.items() if action in ids)
    if 56 <= action < 72:
        return f"{name} {suits[(action - 56) % 4]}"
    if 74 <= action <= 78:
        return "Solo " + (suits[action - 74] if action < 78 else "without trump")
    return BID_LABELS.get(name, name)


def _review_board(case, row, phase):
    # Attach probabilities in native action order before ranking by EV.
    probabilities = row.get("positive_actions") or []
    scores = {
        action: (ev, probabilities[i] if i < len(probabilities) else None, draws)
        for i, (action, ev, draws) in enumerate(row.get("actions", []))
    }
    options = [
        (action_name(action, phase), *scores.get(action, (None, None, None)))
        for action in case["legal"]
    ]
    options.sort(key=lambda item: (item[1] is None, -(item[1] or 0)))
    context = case.get("contract", "")
    if phase == "Bid":
        context = case.get("scenario", "Auction").replace("_", " ").capitalize()
    elif "card" in phase.lower() and "played" in case:
        context += f" · trick {case['played'] // 4 + 1}"
    return dict(
        id=case["id"],
        context=context,
        choice=action_name(row["choice"], phase),
        options=options,
        aliases={
            action_name(a, phase): action_name(rep, phase)
            for a, rep in zip(
                case["legal"], row.get("representatives", []), strict=False
            )
            if a != rep
        },
        errors={
            action_name(a, phase): se
            for (a, _, _), se in zip(
                row.get("actions", []), row.get("gap_se", []), strict=False
            )
        },
    )


def _review_panel(phases, reviews, runs):
    bids = [c for c in phases.get("Bid", []) if c["id"] in reviews]
    summary = ""
    if bids:
        counts = _bid_counts(
            [reviews[c["id"]]["choice"] for c in bids], [c["legal"] for c in bids]
        )
        summary = (
            f"<p>Across {len(bids):,} reviewed bidding decisions in this set. "
            "These are actions during the auction. The final contract can change. "
            "Unjoined Vraag is a separate decision. Troel and Troela are compulsory.</p>"
            "<h3>Deep review · bidding choices</h3>"
            + _table(
                ["Bid", "Chosen", "Share of bids", "Offered", "Chosen when legal"],
                [
                    (
                        BID_LABELS.get(name, name),
                        n,
                        f"{n / len(bids):.1%}",
                        offered,
                        f"{n / offered:.1%}" if offered else "—",
                    )
                    for name, n, offered in counts
                ],
            )
        )
    elif "Bid" in phases:
        summary = "<p>No bids reviewed yet for this position set.</p>"
    boards = {
        phase: [
            dict(
                _review_board(c, reviews[c["id"]], phase),
                players={
                    name: action_name(run[c["id"]]["choice"], phase)
                    for name, run in runs
                    if c["id"] in run
                },
            )
            for c in sorted(group, key=lambda c: c["id"])
            if c["id"] in reviews
        ]
        for phase, group in phases.items()
    }
    # Keep the report offline. Only public context and review estimates belong here.
    data = json.dumps(
        boards, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return (
        '<section data-topic="Deep review" hidden>'
        + summary
        + '<script type="application/json">'
        + data.replace("<", r"\u003c")
        + "</script>"
        + "</section>"
    )


def _behavior(phase, rows, offered):
    choices = [row["choice"] for row in rows]
    if phase == "Bid":
        return " · ".join(
            f"{name} {_ratio(taken, n)}"
            for name, taken, n in _bid_counts(choices, offered)
            if n
        )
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


def _section(cases, reviews, confirmations, runs, specs):
    engines = {key: spec.get("engine") for key, spec in specs.items()}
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
            # Hold contraction constant when testing the sampler.
            controls = {
                "inference": "uniform",
                "follow_count": "inference",
                "ordered": "rust_a",
                "ordered_outer_v2": "rust_a",
                "stratified": "rust_a",
                "stratified_ranks": "contract_ranks",
            }
            target = controls.get(engines[label])
            for name, base in runs if target else runs[:index]:
                if specs[name].get("workers") != specs[label].get("workers"):
                    continue
                if engines[name] != engines[label] and specs[name].get(
                    "native"
                ) != specs[label].get("native"):
                    continue
                if target and engines[name] != target:
                    continue
                common = {
                    i
                    for i in answered & base.keys()
                    if _budget(run[i]) == _budget(base[i])
                    and run[i].get("search_seed") == base[i].get("search_seed")
                }
                if common:
                    matched = [c for c in group if c["id"] in common]
                    paired.append(
                        (label, name, phase, *compare(matched, reviews, run, base))
                    )
                    rates.append((label, name, phase, *_relative(common, run, base)))
                    break

    page = []

    def panel(topic, note, tables):
        if not any(rows for _, _, rows in tables):
            return
        page.append(f'<section data-topic="{topic}"><p>{note}</p>')
        for title, columns, rows in tables:
            if rows:
                page.extend([f"<h3>{title}</h3>", _table(columns.split("|"), rows)])
        page.append("</section>")

    columns = "Decision|Scored|Unresolved|Mean gap [95%]|Loss ≥ 1|Same choice"
    panel(
        "Decision quality",
        "The gap is the estimated points for the player’s choice minus those for the comparison choice. "
        "Higher is better. A different move can be just as good. Unresolved cases still need a score.",
        [
            ("Against deeper review", "Player|" + columns, quality),
            ("Change from matched baseline", "Player|Baseline|" + columns, paired),
            (
                "Original choices rescored on fresh deals",
                "Player|" + columns,
                independent,
            ),
            (
                "Forecasts for the chosen action",
                "Player|Decision|Pairs|Own EV|Review EV|Review pick|Optimism|Own P+|Review P+|Pick P+|Within 0.1|Within noise|Effective draws",
                estimates,
            ),
        ],
    )
    panel(
        "Search speed",
        "Compare visits per second for speed and total visits for work. "
        "Matched ratios divide the player’s result by the comparison on the same positions. "
        "A ratio of 1.20× means 20% more work, time or throughput in that column.",
        [
            (
                "Search work and timing",
                "Player|Decision|Done|Visits|Visits/turn|Draws|Evaluations|Grouped|Eliminated|Visits/s|Draws/s|Evaluations/s",
                work,
            ),
            (
                "Matched work · player ÷ comparison",
                "Player|Comparison|Decision|Cases|Search time|Wall time|Visits/turn|Visits/s|Draws/s|Evaluations/s",
                rates,
            ),
            (
                "Decision time",
                "Player|Decision|Budget|Search ms|Wall ms|Search total s|Wall total s|Over clock",
                timing,
            ),
        ],
    )
    panel(
        "Choices",
        "Compare bids taken with opportunities to bid. Several legal suits at one level count as one opportunity. "
        "Use the same positions to compare players while their runs are still in progress.",
        [
            (
                "Choices on the same positions",
                "Player|Decision|Cases|Player choices|Deep review choices",
                matched_behavior,
            ),
            (
                "Choice patterns",
                "Player|Decision|Cases|Observed choices · bids taken / offered",
                behavior,
            ),
        ],
    )
    panel(
        "Coverage",
        "Each position comes from a different deal. Cases count the available decisions in this set. "
        "Only selected positions receive a second review.",
        [("Coverage", "Decision|Cases|Reviewed|Confirmed", status)],
    )
    page.append(_review_panel(phases, reviews, runs))
    return "".join(page)


def render(directory: Path, snapshot=None) -> str:
    manifest, cases, jobs = snapshot or load(directory)
    reviews, confirmations = jobs[0][3], jobs[1][3]
    runs, players, scoring = [], [], []
    specs = {}
    for kind, spec, path, rows, _ in jobs[:2]:
        engine = kind
        label = "Deep review" if kind == "review" else "Confirmation"
        total = spec.get("total", len(cases) if engine == "review" else None)
        scoring.append(
            _card(
                label,
                engine,
                list(rows.values()),
                total,
                path,
                spec,
            )
        )
    names = [s["name"].removeprefix("Rust · ") for _, s, _, _, _ in jobs[2:]]
    for (_, spec, path, data, selected), label in zip(jobs[2:], names, strict=True):
        name = label[:1].upper() + label[1:]
        if names.count(label) > 1:
            name += f" · {path.parent.name}"
        fixed = spec.get("fixed", 0)
        if fixed:
            for row in data.values():
                row.setdefault("fixed", fixed)
        players.append(
            _card(
                name,
                spec.get("engine"),
                list(data.values()),
                spec.get("total", len(selected)),
                path,
                spec,
            )
        )
        runs.append((name, data))
        specs[name] = spec
    if len({s.get("native") for s in specs.values()}) > 1:
        players.append(
            "<p>Different native builds. Cross-policy comparisons require the same binary and worker count. Scores against the reviewer remain separate.</p>"
        )

    groups = defaultdict(list)
    for row in cases.values():
        groups[row["split"], row["source"]].append(row)
    results = []
    for split in SPLITS:
        for source in SOURCES:
            if (split, source) in groups:
                group = groups[split, source]
                title = f"{SPLITS[split]} · {SOURCES[source]}"
                results.append(
                    f'<section class="cohort" data-set="{split}-{source}"><h2>{title} ({len(group):,})</h2>'
                )
                results.append(_section(group, reviews, confirmations, runs, specs))
                results.append("</section>")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return (
        template.replace("<!--count-->", f"{len(cases):,}")
        .replace("<!--library-->", manifest["library"] if manifest else "unverified")
        .replace("<!--review-->", "".join(scoring))
        .replace(
            "<!--players-->",
            "".join(players) or "<p>Waiting for the first player run.</p>",
        )
        .replace("<!--results-->", "".join(results) or "<p>No positions yet.</p>")
    )
