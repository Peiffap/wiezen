"""Small tables for the synthetic asker study, with explicit denominators."""

from experiments.ordered_study.downside import display


def tables(data):
    parts = [
        "# What can the asker learn from a volunteer?",
        f"{data['qualified']} of {data['screened']} independently screened openings chose Vraag. The study retained the first {data['hands']} such hands and six compatible redraws per hand. All {data['games']} synthetic games are included. Rust A used 192 bidding sweeps and 12 card sweeps. Intervals resample original opening hands 10,000 times and average within hand first.",
        " · ".join(
            f"{name.replace('_', ' ')} {n}" for name, n in sorted(data["exits"].items())
        ),
        "## When did other players join?",
        f"{data['opportunities']} eligible choices, {data['joins']} selected joins, {data['standing']} standing partnerships from {data['askers']} distinct opening hands. A join can be displaced. An opportunity can end in a pass or another contract.",
        "The historical bidder model priced each legal menu from the responder’s private hand before their choice. Forecasts average three independent four-world estimates. Opportunity numbers count turns after the opening Vraag. Margin is the estimated gain from joining over the best other bid. Rank scores give the chance that the actual join receives a higher estimate than a nonjoin from a different opener with the same menu and prior bids. Ties count half. Intervals here are conditional on the observed distribution of synthetic hands.",
    ]
    header = "Opportunity | Views | Hands | Actual rate | Forecast | Probability rank | Margin rank\n---|---:|---:|---:|---:|---:|---:"

    def rank(r, i):
        if not r or r["ci"] is None:
            return "—"
        return f"{r['probability_margin'][i]:.3f} [{r['ci'][0][i]:.3f}, {r['ci'][1][i]:.3f}]"

    all_offers = data["calibration"]
    for k, entry in {"All": all_offers, **data["by_turn"]}.items():
        if entry:
            header += f"\n{k} | {entry['n']} | {entry['joined']['n']} | {display(entry['joined'])} | {display(entry['p'])} | {rank(entry['rank'], 0)} | {rank(entry['rank'], 1)}"
    parts.append(header)
    if all_offers:
        s = all_offers
        if s["rank"]:
            rank_stats = s["rank"]
            parts.append(
                f"Rank comparisons cover {rank_stats['clusters']} opening hands, {rank_stats['pairs']} ordered hand pairs and {rank_stats['comparisons']} pairs of choices. Average within ordered hand pair first. {rank_stats['valid']} bootstrap samples supported a comparison. The typical within-opportunity standard deviation was {s['p_sd']['mean']:.3f} for the join probability and {s['margin_sd']['mean']:.2f} points for the margin."
            )
        parts.extend(
            [
                f"Compare with the smoothed frequency from other hands in the same stratum. {s['unsupported']} opportunities had no other donor. Log score is better when higher and Brier loss is better when lower.",
                f"Model | Log score | Brier loss\n---|---:|---:\nSingle estimate | {display(s['single_log'])} | {display(s['single_brier'])}\nThree averaged | {display(s['p_log'])} | {display(s['p_brier'])}\nOther hands | {display(s['base_log'])} | {display(s['base_brier'])}\nAveraged minus other hands | {display(s['log_delta'])} | {display(s['brier_delta'])}",
            ]
        )
    parts.extend(
        [
            "## What the asker could predict",
            "Rust A uses public card constraints. Ordered v2 also weights hands by how likely earlier bids were from each bidder’s own information. Each forecast uses the same recorded card, with two independent 96-sweep full-menu searches for each policy. All standing partnerships include losses. Bias is predicted minus actual tricks. Lower ranked probability loss indicates a better distribution. Effective sample size describes weight concentration per search. A forced first turn may precede a later voluntary choice.",
        ]
    )
    for key, label in (
        ("turn", "First turn"),
        ("forced", "Forced first turn"),
        ("first", "First voluntary decision"),
    ):
        s = data[key]
        if key == "first" and s and not data["forced"] and s == data["turn"]:
            parts.append(
                "All first turns were voluntary. The same observations supply both estimates."
            )
            continue
        if not s:
            parts.append(f"**{label}** had no eligible games.")
            continue
        parts.append(
            f"**{label}** covered {s['n']} games from {s['made']['n']} original hands. Realized tricks averaged {display(s['asker'])} for askers and {display(s['volunteer'])} for volunteers. The make rate was {display(s['made'])}."
        )
        body = "Measure | A | Ordered v2 | Paired change\n---|---:|---:|---:"
        for metric in (
            "asker",
            "volunteer",
            "asker_bias",
            "asker_mae",
            "asker_rps",
            "volunteer_bias",
            "volunteer_mae",
            "volunteer_rps",
            "p",
            "brier",
            "ess",
        ):
            name = {
                "p": "Make forecast",
                "brier": "Make Brier loss",
                "ess": "Effective samples",
            }.get(
                metric,
                metric.replace("_", " ")
                .replace("mae", "absolute error")
                .replace("rps", "ranked loss")
                .capitalize(),
            )
            body += (
                "\n"
                + name
                + " | "
                + " | ".join(display(s[arm][metric]) for arm in ("A", "B", "delta"))
            )
        parts.append(body)
    parts.extend(
        [
            "## Did the card choice improve?",
            "Use first voluntary plays only. A gets 96 sweeps. Ordered v2 pays for prior bids and gets an independently piloted number of sweeps. Score both choices on two common, independent 32-sweep continuations of the synthetic deal. Positive seat points favor v2. These single decisions do not measure full-game strength or elapsed performance.",
        ]
    )
    for name, s in data["decisions"].items():
        if s:
            w = s["work"]
            parts.append(
                f"**{name.capitalize()}** covered {s['n']} views on {s['points']['n']} hands. Mean change {display(s['points'])} points. Selection changes {display(s['change'])}. Within 5% work ({s['matched']} views) the change was {display(s['matched_points'])}. {s['no_ratio']} views lacked a valid work ratio. A used {w['va']:,} visits and v2 used {w['vb']:,}, including {w['pricing']:,} for bid evidence. Worst single repeat {s['worst'][0]:+.3f} on `{s['worst'][1]}`. Best {s['best'][0]:+.3f} on `{s['best'][1]}`."
            )
    parts.append(
        "[Full statistics, build identities and sensitivity](summary.json) · [Offers](offers.jsonl) · [Roles](roles.jsonl) · [Decisions](choices.jsonl)"
    )
    return "\n\n".join(parts) + "\n"
