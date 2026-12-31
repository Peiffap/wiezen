"""Markdown and JSON downloads for the selected SQLite review."""

import json
import re

import streamlit as st

import rules
import strategy

GUIDE = """Seat 0 is you. Seats increase clockwise. H, C, D and S mean hearts,
clubs, diamonds and spades. Each trick lists plays in order.

The estimates come from bounded Monte Carlo search. Points are your expected
change on the leaderboard. Positive is the chance you gain points. The gap
is the estimated difference between the top option and your choice. Small
differences can be sampling noise. Gaps across decisions cannot be added
to predict a different final score.

For bids, stands measures how often your bid survives the auction. Success
and points if standing are conditional on that outcome. Search draws show
the initial and recheck counts. A played bid can receive extra comparisons
even outside the shortlist. Trials count the deals behind the displayed
estimate. For card play, contract success refers to the declaring side.
Effective samples account for unequal weights. Each option has its own
sample count. The search can stop spending time on less promising choices.
A paired gap is the engine choice minus the alternative on shared deals.
It can differ from the difference between the two displayed averages.
An unresolved comparison does not establish a clear winner.
Private cards in one suit share an estimate if every intervening rank
is also private in your hand or was played in a completed trick. A public
card in hand breaks the run. Shared trial counts describe the same work.
Hindsight repeats the search on the actual deal when all four hands can be
reconstructed. SE estimates sampling error in points. It does not account
for model bias or prove that a choice is better. Zero samples
for a card means its payout was determined without simulation. Elapsed time
and tree visits describe the search, so do not sum them across options.
Earlier logs can show contract units instead of seat points.
A dash means the estimate was unavailable or inapplicable."""

TABLE_RULES = """Deal 13 cards each, aces high. Follow suit if possible. Otherwise
any card is legal. The highest trump wins, or the highest card of the led
suit if no trump was played. The winner leads next. Stop recording after
the first completed trick that fixes every payout. A failed co-declarer
continues playing while another result is unresolved.

The dealer's last card is public before declarations. Three aces force Troel,
four Troela. Only if the contract stands does the partner reveal themselves.
They must lead the fourth ace for Troel or the highest heart outside the
caller's hand for Troela. That lead establishes trump.

Bids start left of the dealer. Vraag invites the three others clockwise
until someone joins or raises. A pass applies only to the current bid.
Each new bid or turned-suit upgrade reopens all three other seats. A join
or match uses a turn without reopening bidding. Solo slim closes bidding.
After three consecutive refusals of Vraag, the asker can
accept Vraag alone or redeal. A passed-out deal scores zero. Abondance can
match the current level only by switching to the turned suit. Up to three
players may share Piccolo, closed Miserie or open Miserie of the same kind.
Open Miserie supersedes closed bids and exposes hands before play. Only
a dealer playing closed Miserie may exchange the turned card. A co-declarer
may refuse, revealing ownership. The dealer may ask again, keep or withdraw.

Low to high — Vraag / Meegaan, Abondance 9, Piccolo, Abondance 10, Miserie,
Abondance 11, Abondance 12, Troel / Troela, Miserie op tafel, Solo, Solo slim."""

PROMPT = """Review this Wiezen deal from seat 0. Start with the bids and plays
where a different choice looks most valuable. Reconstruct what was public
at each turn, keeping any Troel partner anonymous during bidding. Explain
which cards, voids, contract risks and scoring incentives matter. Discuss
uncertainty and suggest a practical rule of thumb for each close decision.
When a record ends early, keep unobserved cards unknown. Use a complete
deal only in a separate hindsight section."""


def _text(value):
    if value is None:
        return "—"
    return re.sub(r"([\\|`*_<>\[\]])", r"\\\1", " ".join(str(value).split()))


def _table(headers, rows):
    def line(values):
        return "| " + " | ".join(map(_text, values)) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *map(line, rows)])


def engine_issue():
    """Recorded fields are still usable while the local engine is unavailable."""
    try:
        strategy.require_native()
    except RuntimeError as exc:
        return str(exc)
    return None


def scoring_guide(game):
    """Derive payouts from the same table as the engine, including zero and sweeps."""
    if engine_issue():
        return "Rebuild the Rust extension to calculate the scoring guide."
    try:
        info = rules.contract_info(game)
    except (ValueError, OverflowError):
        return "No scoring guide is available for this recorded contract."
    contract, target = info["contract"], info["target"]
    if info["independent"]:
        stake = strategy.contract_utility(contract, target, target, target)
        return (
            f"Each {contract} declarer must take exactly {target} trick{'s' if target != 1 else ''}. "
            f"Success earns {stake} points from each other seat. Failure pays {stake} to each. "
            "Add all declarers' settlements, including transfers between declarers."
        )
    partnership = info["partnership"]
    subject = "The partners together" if partnership else "The declarer"
    goal = f"{subject} must take at least {target} tricks."
    if partnership:
        scale = (
            "Each partner scores the amount shown. Each defender scores the opposite."
        )
    else:
        scale = "The amounts are the declarer's total. Each defender scores the opposite divided by three."
    payouts = [
        _points(
            strategy.contract_utility(contract, target, t, t)
            * (1 if partnership else 3),
            0,
        )
        for t in range(14)
    ]
    if len(set(payouts)) == 2:
        return f"{goal} Success scores {payouts[-1]} and failure scores {payouts[0]}. {scale}"
    return f"{goal} {scale}\n\n" + _table(
        ["Tricks", *range(14)], [["Points", *payouts]]
    )


def _points(value, digits=2):
    return f"{value:+.{digits}f}" if value is not None else None


def export_json(game):
    return json.dumps(
        {
            **game,
            "review_guide": GUIDE,
            "follow_up_prompt": PROMPT,
            "table_rules": TABLE_RULES,
            "contract_scoring": scoring_guide(game),
        },
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )


def archive_report(payload):
    names = payload["names"]
    events = payload["events"]
    lines = [
        f"# Wiezen · {_text(payload['contract'])}",
        f"Session {payload['session_id']}"
        if payload.get("session_id")
        else "Unassigned",
        f"Dealer seat {payload['dealer']} · Turned card {payload['turned']} · Trump {payload['trump'] or 'none'}",
        "Declaring seats · " + (", ".join(map(str, payload["side"])) or "none"),
        _table(
            ["Seat", "Player", "Tricks", "Points"],
            [
                [p, name, events[-1]["won"][p], _points(payload["scores"][p], 0)]
                for p, name in enumerate(names)
            ],
        ),
        scoring_guide(payload),
        "## Table rules",
        TABLE_RULES,
        "## Deal, auction and play",
        "Your hand after any exchange · " + " ".join(payload["hands"][0]),
        _table(
            ["Turn", "Seat", "Action", "Winner"],
            [
                [event["label"], event["seat"], event["action"], event.get("winner")]
                for event in events[:-1]
            ],
        ),
        "## Reading the estimates",
        GUIDE,
        "## Suggested follow-up prompt",
        PROMPT,
    ]
    return "\n\n".join(lines) + "\n"


def _reported_gap(result):
    if result.get("paired") is False:
        return "Unpaired"
    gap = _points(result.get("gap"))
    if not result.get("paired") or not result.get("paired_samples"):
        return gap
    status = " · unresolved" if result.get("unresolved") else ""
    se = result.get("paired_se")
    error = f"{se:.3f}" if se is not None else "—"
    stage = {"screen": " initial", "confirm": " recheck"}.get(
        result.get("paired_stage"), ""
    )
    return f"{gap} · {result['paired_samples']} shared{stage} · SE {error}{status}"


def automatic_report(events, run=None):
    sections = [
        "## Selected review" if run else "## Saved analysis",
        "Expected points belong to the acting seat. Only completed estimates are included. Revisit flags use player view alone.",
    ]
    if run:
        sections[1] += (
            f" {run.get('model') or 'Model unavailable'} · {run.get('scope', 'personal')} · {run['completed_utc']} with "
            f"{run['bid_seconds']} seconds per bid and {run['move_seconds']} seconds per play. "
        )
    if any("position" in event for event in events):
        sections[1] += (
            " Play estimates may include individual requests or earlier reviews."
        )
    for field, heading in (
        ("analysis", "Player view"),
        ("fixed", "Actual deal · hindsight"),
    ):
        rows = []
        for event in events:
            estimate = event.get(field)
            if estimate and estimate.get("actual") is not None:
                rows.append(
                    [
                        event["label"],
                        event["seat"],
                        event["action"],
                        _points(estimate.get("actual")),
                        estimate.get("best"),
                        _points(estimate.get("preferred")),
                        "Top"
                        if estimate.get("paired")
                        and estimate.get("best") == event["action"]
                        else _reported_gap(estimate),
                        event.get("coaching", "") if field == "analysis" else "",
                    ]
                )
        if rows:
            sections.extend(
                [
                    f"### {heading}",
                    _table(
                        [
                            "Turn",
                            "Seat",
                            "Choice",
                            "Expected points",
                            "Top",
                            "Top points",
                            "Gap",
                            "Flag",
                        ],
                        rows,
                    ),
                ]
            )
    return "\n\n".join(sections) if len(sections) > 2 else ""


def personal_report(game, run, raw, index):
    """Export saved personal search rows for either table without rerunning the engine."""
    auction, plays, exchanges = [], [], []
    moves = [(phase, i) for phase, i, (seat, _) in index.slots() if seat == 0]
    # Before API 17 no exchange rows were stored. Their appended slots
    # must never shift an older bid or play in a download.
    if len(raw) < len(moves) and all(
        phase == "exchange" for phase, _ in moves[len(raw) :]
    ):
        moves = moves[: len(raw)]
    for (phase, i), saved in zip(moves, raw, strict=True):
        fixed = saved.get("fixed") or []
        if phase == "play":
            row = strategy._review_decision(
                i, game["records"][i][1], saved["rows"], fixed
            )
            plays.append(row)
        elif phase == "exchange":
            row = dict(exchange_index=i, advice=saved["rows"])
            if fixed:
                row["hindsight_ranking"] = fixed
            exchanges.append(row)
        else:
            row = dict(bid_index=i, phase=phase, advice=saved["rows"])
            if fixed:
                row["hindsight_ranking"] = fixed
            auction.append(row)
        row["seed"] = saved["seed"]
        if fixed:
            row["fixed_seed"] = saved["fixed_seed"]
    return dict(
        posthoc_analysis=plays,
        posthoc_perspective="actor",
        posthoc_auction=auction,
        **({"posthoc_exchanges": exchanges} if exchanges else {}),
        review_settings=run,
    )


def downloads(stem, game, results, payload, *, index, run=None, raw=()):
    """Build both downloads from the same selected deal and saved results."""

    def markdown():
        text = archive_report(payload) + "\n" + automatic_report(payload["events"], run)
        if positions := game.get("individual_reviews"):
            text += "\n\n## Individual reviews\n" + _table(
                [
                    "Seat",
                    "Seat decision",
                    "Views",
                    "Model",
                    "Bid seconds",
                    "Play seconds",
                    "Build",
                ],
                [
                    [
                        p["seat"],
                        p["turn"] + 1,
                        ", ".join(p["views"]),
                        p["model"],
                        p["bid_seconds"],
                        p["move_seconds"],
                        p["build"],
                    ]
                    for p in positions
                ],
            )
        return text

    def data():
        snapshot = dict(game, results=results)
        if run:
            snapshot.update(personal_report(game, run, raw, index))
        return export_json(snapshot)

    st.caption(
        "Exports include names, cards and saved estimates. Check before sharing."
    )
    left, right = st.columns(2)
    left.download_button(
        "Download Markdown report",
        markdown,
        file_name=stem + ".md",
        mime="text/markdown",
        on_click="ignore",
    )
    right.download_button(
        "Download game JSON",
        data,
        file_name=stem + ".json",
        mime="application/json",
        on_click="ignore",
    )
