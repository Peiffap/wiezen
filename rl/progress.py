"""Rebuild a local learning dashboard from a training directory and its match logs."""

import argparse
import json
import time
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from statistics import fmean

from evaluate import challenge_status, elo_delta, estimate, rotations
from measurement import valid_scores
from player_names import LABELS, player_name


def rows(path):
    with path.open("rb") as stream:
        for line in stream:
            if line.endswith(b"\n"):  # A writer may still be flushing the last game.
                yield json.loads(line)


def matches(directory):
    groups = defaultdict(lambda: defaultdict(dict))
    identities = {}
    runs = {}
    for path in sorted(directory.glob("*.jsonl")):
        if path.name == "training.jsonl":
            continue
        for r in rows(path):
            key = (
                r["reference"],
                r["reference_mode"],
                r["candidate_mode"],
                r["simulations"],
                r["card_ms"],
                r["bid_ms"],
                r["reference_card_ms"],
                r["reference_bid_ms"],
            )
            identity = tuple(
                r.get(k)
                for k in (
                    "auction_rules",
                    "candidate_hash",
                    "reference_hash",
                    "workers",
                    "build",
                )
            )
            if identities.setdefault((key, r["candidate"]), identity) != identity:
                raise ValueError(f"Incompatible batches in {path}")
            board = groups[key, r["candidate"]][r["seed"]]
            i = r["rotation"]
            if i not in range(4) or len(r["scores"]) != 4:
                raise ValueError(f"Invalid rotation or seat count in {path}")
            if i in board:
                raise ValueError(f"Duplicate rotation for deal {r['seed']} in {path}")
            # A file is the only run identifier for legacy archives. Pool
            # complete boards across batches, never complementary fragments.
            run = (
                path,
                r.get("started"),
                r.get("first_seed"),
                r.get("planned_boards"),
                r["board"],
                r.get("bid_simulations"),
            )
            if (
                runs.setdefault((key, r["candidate"], r["seed"]), run) != run
                or r["board"] < 0
                or ("first_seed" in r and r["seed"] != r["first_seed"] + r["board"])
                or ("planned_boards" in r and r["board"] >= r["planned_boards"])
                or r.get("bid_simulations", 4 * r["simulations"])
                != 4 * r["simulations"]
            ):
                raise ValueError(f"Inconsistent run for deal {r['seed']} in {path}")
            seats = list(rotations(r["board"]))[i][:2]
            if r["mask"] != sum(1 << p for p in seats) or not valid_scores(
                r["contract"], r["scores"]
            ):
                raise ValueError(f"Invalid rotation or settlement in {path}")
            board[i] = (
                sum(r["scores"][p] for p in seats),
                r["contract"],
                r["board"] % 6,
            )
    for (key, candidate), boards in sorted(groups.items()):
        gaps, contracts, orders = [], Counter(), Counter()
        for _, board in sorted(boards.items()):
            if len(board) != 4:
                continue
            if len({v[2] for v in board.values()}) != 1:
                raise ValueError("Seat order changed within a board")
            orders[board[0][2]] += 1
            gaps.append(sum(v[0] for v in board.values()) / 4)
            contracts.update(v[1] for v in board.values())
        if gaps:
            balanced = len(orders) == 6 and len(set(orders.values())) == 1
            yield key, candidate, gaps, contracts, balanced


def label(path):
    name = Path(path).stem
    if not name.isdecimal():
        return escape(name)
    return f"{int(name):,} run deals"


def comparison(key):
    ref, mode, player, n, card, bid, other_card, other_bid = key
    name = player_name(mode, ref)
    if n:
        budgets = f"{n} trials per card · {4 * n} per bid"
    else:
        budgets = f"{other_card} ms per card · {other_bid} ms per bid"
    if player == "policy_only":
        budgets += " · candidate uses one policy pass"
    elif (card, bid) != (other_card, other_bid):
        budgets += f" · candidate gets {card} / {bid} ms"
    else:
        budgets += " · equal budgets"
    return f'<h2 title="{escape(ref)}">Against {name}</h2><p>{budgets} · {escape(LABELS.get(player, player))} vs {escape(LABELS.get(mode, mode))}</p>'


def chart(training):
    bars = [
        '<svg viewBox="0 0 1000 100" width="100%" aria-label="Contract mix per training batch">'
    ]
    for i, record in enumerate(training):
        counts = record["contracts"]
        games = sum(counts.values())
        redeals = counts.get("Redeal", 0)
        forced = counts.get("Troel", 0) + counts.get("Troela", 0)
        other = games - redeals - forced
        bars.append(
            f"<g><title>{record['games']:,} deals · {other} voluntary · {forced} compulsory · {redeals} redeals</title>"
        )
        y = 0
        for n, color in [(redeals, "#dce1dc"), (forced, "#d4a348"), (other, "#137663")]:
            h = 100 * n / games
            w = 1000 / len(training)
            bars.append(
                f'<rect x="{i * w:.3f}" y="{y:.2f}" width="{w + 0.1:.3f}" height="{h:.2f}" fill="{color}"/>'
            )
            y += h
        bars.append("</g>")
    bars.append(
        "</svg><small>From first to latest batch · Grey for redeals, gold for Troel or Troela, teal for voluntary contracts</small>"
    )
    return "".join(bars)


def redeal_trend(training):
    """Compare equal numbers of batches, excluding overlap."""
    width = min(len(training) // 2, 128)
    if not width:
        return ""
    parts = [
        """<h2>Redeals and Vraag payouts</h2>
    <p>These are self-play outcomes with exploration. A lower redeal rate can
    cost points if players accept weak hands. Compare it with the average
    payout of each declaring player.</p>
    <div class="scroll"><table><tr><th>Training window</th><th>Redealt</th>
    <th>All passed</th><th>Declined alone</th><th>Played alone</th>
    <th>Points alone</th><th>Joined</th><th>Points each</th></tr>"""
    ]
    for label, window in (("First", training[:width]), ("Latest", training[-width:])):
        bids, games = Counter(), Counter()
        for row in window:
            games.update(row["contracts"])
            bids.update(row["auction"])
        n = games.total()
        passed = games["Redeal"] - bids["declined"]
        parts.append(
            f"<tr><td>{label} {n:,}</td><td>{games['Redeal'] / n:.1%}</td>"
            f"<td>{passed / n:.1%}</td><td>{bids['declined'] / n:.1%}</td>"
        )
        for name, contract in [
            ("Vraag alleen", "Vraag alleen"),
            ("Meegaan", "Vraag + meegaan"),
        ]:
            played = games[contract]
            avg = f"{bids[name + '_points'] / played:+.2f}" if played else "—"
            parts.append(f"<td>{played:,}</td><td>{avg}</td>")
        parts.append("</tr>")
    parts.append(
        "</table></div><small>Windows use different deals. Points only cover contracts actually played.</small>"
    )
    return "".join(parts)


def request_rates(training):
    """Use requests as denominator for joining and actual choices for declining."""
    n = min(len(training), 128)
    section = [
        """<h2>Do requests get a partner?</h2>
    <p>Joined counts a partner saying Meegaan even if a later bid wins.
    Decline rate only counts hands where the original asker actually got
    the play-alone or pass choice. All four players passing is separate.</p>
    <div class="scroll"><table><tr><th>Window</th><th>Joined / asked</th>
    <th>Joined / return turns</th><th>Points per returning partner</th>
    <th>Declined / unjoined choices</th><th>Played together</th><th>Troel</th>
    <th>Played alone</th></tr>"""
    ]
    for label, window in [("This run", training), ("Latest", training[-n:])]:
        a, c = Counter(), Counter()
        for row in window:
            a.update(row["auction"])
            c.update(row["contracts"])

        def fraction(number, total):
            return f"{number:,} / {total:,} ({number / total:.1%})" if total else "—"

        joined = a["return_joined"]
        points = f"{a['return_points'] / joined:+.2f}" if joined else "—"
        section.append(f"""<tr><td>{label} {c.total():,}</td><td>{fraction(a["joined"], a["asked"])}</td>
        <td>{fraction(joined, a["return_offers"])}</td><td>{points}</td>
        <td>{fraction(a["declined"], a["declined"] + c["Vraag alleen"])}</td>
        <td>{c["Vraag + meegaan"]:,}</td><td>{c["Troel"]:,}</td><td>{c["Vraag alleen"]:,}</td></tr>""")
    section.append("</table></div>")
    return "".join(section)


ABONDANCES = tuple(f"Abondance {level}" for level in range(9, 13))


def voluntary_bids(split=True):
    levels = ABONDANCES if split else ("Abondance",)
    return (
        "Meegaan",
        "Vraag alleen",
        "Piccolo",
        *levels,
        "Miserie",
        "Miserie op tafel",
        "Solo",
        "Solo slim",
    )


def practice_report(training, trials):
    counts = Counter()
    for row in training:
        counts.update(row["practice"])
    pairs = counts["trump_pairs"]
    extra = (
        f"<p>Alternate trump on the same deal · {counts['alternate_wins']:,} wins in {pairs:,} extra starts. Tracked separately from the table.</p>"
        if pairs
        else ""
    )
    parts = [
        f"""<h2>Rare contract practice</h2>
    <p><b>{counts["starts"]:,} contract starts · {counts["revisits"]:,} auction revisits ·
    {counts["examples"]:,} extra training examples</b></p>{extra}
    <p>The practice table is separate from the random deals. Starts use selected hands and a preset contract.
    Only the opener’s real choices and settlement enter training. Practice win rates describe these selected hands.</p>
    <div class="scroll"><table><tr><th>Contract</th><th>Starts</th><th>Wins</th>
    <th>Mean points</th><th>Revisits</th><th>Mean visits on return</th></tr>"""
    ]
    for name in (
        *ABONDANCES,
        "Solo",
        "Solo slim",
        "Piccolo",
        "Miserie",
        "Miserie op tafel",
    ):
        n = counts[name + "_played"]
        r = counts[name + "_revisits"]
        wins = (
            f"{counts[name + '_won']:,} ({counts[name + '_won'] / n:.1%})" if n else "—"
        )
        points = f"{counts[name + '_points'] / n:+.2f}" if n else "—"
        visits = f"{counts[name + '_visits'] / r:.1f}" if r else "—"
        parts.append(
            f"<tr><td>{name}</td><td>{n:,}</td><td>{wins}</td><td>{points}</td><td>{r:,}</td><td>{visits}</td></tr>"
        )
    parts.append(f"""</table></div><small>Revisits start before bidding with fresh opposing hands.
    The final column shows how many of {trials} opening search trials went to that contract, summed across suits.
    Every legal bid remains available. All other tables cover ordinary deals only.</small>""")
    return "".join(parts)


def abondance_report(visits, counts):
    parts = [
        """<h2>Abondance by level</h2>
    <p>Each level has four separate trump choices. A legal opportunity counts once per decision.
    Mean visits add all legal suits. First choice counts every search that ranked a suit at this level first,
    even if training picked a different bid.</p>
    <div class="scroll"><table><tr><th>Level</th><th>Legal</th><th>Mean visits</th>
    <th>First choice</th><th>Predicted bid count</th><th>Picked</th><th>Played</th></tr>"""
    ]
    for name in ABONDANCES:
        n = visits[name]
        mean = f"{visits[name + '_visits'] / n:.2f}" if n else "—"
        parts.append(f"""<tr><td>{name}</td><td>{n:,}</td><td>{mean}</td>
        <td>{counts[name + "_favored"]:,}</td><td>{visits[name + "_expected"]:,.2f}</td>
        <td>{counts[name]:,}</td><td>{counts[name + "_played"]:,}</td></tr>""")
    parts.append("""</table></div><small>Predicted bid count adds up each suit’s chance of being selected on the observed turns.
    This measures how often training would bid each level. It says nothing about winning the contract or its payout. Raises can displace earlier picks. Small counts can fluctuate.</small>""")
    return "".join(parts)


def preference_report(counts):
    parts = [
        """<h2>How did the search favorites perform?</h2>
    <p>Only bids that stood count here. A favorite was the exact first choice of that bidder’s search,
    including trump. Other picks came from exploration. Both groups used noisy search during training.</p>
    <div class="scroll"><table><tr><th rowspan="2">Final contract</th>
    <th colspan="3" style="text-align:center">Search favorite</th>
    <th colspan="3" style="text-align:center">Exploratory pick</th></tr>
    <tr><th>Played</th><th>Win rate</th><th>Mean points</th>
    <th>Played</th><th>Win rate</th><th>Mean points</th></tr>"""
    ]
    for name in voluntary_bids():
        label = "Vraag + meegaan" if name == "Meegaan" else name
        parts.append(f"<tr><td>{label}</td>")
        for group in ("preferred", "exploratory"):
            prefix = f"{name}_{group}"
            n = counts[prefix + "_played"]
            wins = f"{counts[prefix + '_won'] / n:.1%}" if n else "—"
            points = f"{counts[prefix + '_points'] / n:+.2f}" if n else "—"
            parts.append(f"<td>{n:,}</td><td>{wins}</td><td>{points}</td>")
        parts.append("</tr>")
    parts.append("""</table></div><small>Vraag uses the choice to join or accept alone.
    Independent declarers count separately. Compulsory Troel and Troela have no bid choice.
    A dash means no observations.</small>""")
    return "".join(parts)


def auction_report(training, trials, verified=None, bid_temperature=1.0):
    counts, games = Counter(), Counter()
    for row in training:
        counts.update(row["auction"])
        games.update(row["contracts"])
    asked, joined = counts["asked"], counts["joined"]
    offers = sum(r["join_available"] for r in training)
    parts = [
        request_rates(training),
        f"""<h2>Where Vraag ends up</h2>
    <p>Players asked <b>{asked:,}</b> times. Meegaan was legal at {offers:,} decisions
    and chosen {joined:,} times. Several seats can consider the same request.</p>
    <section class="funnel">""",
    ]
    for title, n in (
        ("Played alone", games["Vraag alleen"]),
        ("Played together", games["Vraag + meegaan"]),
        ("Declined alone", counts["declined"]),
        ("Outbid before joining", counts["overbid"]),
        ("Outbid after joining", counts["joined_overbid"]),
    ):
        rate = f"{n / asked:.1%}" if asked else "—"
        parts.append(f"<div>{title}<strong>{n:,}</strong>{rate}</div>")
    parts.append("</section>")
    if "return_offers" in counts:
        parts.append("""<p>After an opening pass, a player can join, pass or raise on a new Vraag.
        Return turns count each such decision. A single request can give up to
        three earlier passers a choice. Points cover those who joined.</p>""")
    elif "join_possible" in counts or verified:
        if "join_possible" in counts:
            label = "This run"
            possible = counts["join_possible"]
            opportunities = asked
            matches = joined
        else:
            label = "Verified checkpoint sample"
            possible = sum(r.get("join_possible", 0) for r in verified.values())
            opportunities = sum(r.get("asked", 0) for r in verified.values())
            matches = sum(r.get("joined", 0) for r in verified.values())
        if possible:
            parts.append(f"""<p>{label} · {opportunities - possible:,} of {opportunities:,} requests
            had no opportunity for a partner to respond. When at least one player could respond,
            {matches:,} of {possible:,} requests ({matches / possible:.1%}) got a partner.</p>""")
    visits = Counter()
    for row in training:
        visits.update(row.get("bid_visits", {}))
    split = "Pass_expected" in visits
    if visits:
        means = [
            f"{name} {visits[name + '_visits'] / visits[name]:.1f} ({visits[name]:,} opportunities)"
            for name in ("Pass", "Vraag", "Meegaan")
            if visits[name]
        ]
        parts.append(f"<p>Mean visits when legal · {' · '.join(means)}</p>")
    if split:
        parts.append(abondance_report(visits, counts))
    sampling = (
        "Bids are sampled in proportion to squared visits. A bid with ten visits is 100 times as likely to be picked as one with a single visit."
        if bid_temperature == 0.5
        else f"Bids are sampled in proportion to visits. A bid with one visit still has a {1 / trials:.2%} chance of being picked."
    )
    parts.append(f"""<h2>Which bids did search favor?</h2>
    <p>{sampling}
    The percentages below describe bids actually picked, including bids later overtaken.
    Training adds exploration noise. These rankings can differ from live recommendations.</p>
    <div class="scroll"><table><tr><th>Action</th><th>Picked</th>
    <th>Search favorite</th><th>One visit</th><th>Pass favored</th></tr>""")
    for group in ("Vraag", *voluntary_bids(split)):
        label = "Abondance (all levels)" if group == "Abondance" else group
        n = counts[group]
        cells = "".join(
            f"<td>{counts[group + suffix] / n:.1%}</td>" if n else "<td>—</td>"
            for suffix in ("_top", "_one", "_pass_top")
        )
        parts.append(f"<tr><td>{label}</td><td>{n:,}</td>{cells}</tr>")
    parts.append(
        """</table></div><small>Vraag alleen is the decision to accept after nobody joined. Pass is unavailable at that step. Solo pools five trump choices, including no trump.</small>"""
    )
    if split:
        parts.append(preference_report(counts))
    parts.append("""<h2>Contracts played</h2><p>Final games after the auction. The last two columns count individual declarers.
    Partnerships count once, with points per partner. Independent contracts can have several declarers.</p>
    <p><b>Mean points</b> shows the actual payout to a declarer when this contract was played.
    Defenders are excluded. Only the sum across all four seats must be zero.
    To check calibration, compare predictions with actual payouts on similar decisions.</p>
    <div class="scroll"><table><tr><th>Contract</th><th>Games</th><th>Share</th><th>Last batches</th>
    <th>Declarers won</th><th>Mean points</th></tr>""")
    recovered = Counter()
    for entry in (verified or {}).values():
        recovered.update(entry["auction"])
    recent = Counter()
    for row in training[-64:]:
        recent.update(row["contracts"])
    for contract, n in games.most_common():
        key = "Meegaan" if contract == "Vraag + meegaan" else contract
        sampled = not counts[key + "_played"] and recovered[key + "_played"]
        data = recovered if sampled else counts
        played = data[key + "_played"]
        wins = f"{data[key + '_won']:,} / {played:,}" if played else "—"
        points = f"{data[key + '_points'] / played:+.1f}" if played else "—"
        if sampled:
            wins += " (sample)"
            points += " (sample)"
        parts.append(f"""<tr><td>{escape(contract)}</td><td>{n:,}</td><td>{n / games.total():.2%}</td>
        <td>{recent[contract] / recent.total():.2%}</td><td>{wins}</td><td>{points}</td></tr>""")
    parts.append(f"""</table></div><small>Last batches cover {recent.total():,} deals.
    A dash means no declarer statistic was recorded.</small>""")
    if verified:
        total = sum(v["deals"] for v in verified.values())
        parts.append(f"""<p>Sample rows use {total:,} replayed deals from the first batch after each saved checkpoint.
        These batches matched the original contract counts, decision counts and bid statistics.
        Other rows use the full run. Redeals have no declarer.</p>""")
    return "".join(parts)


def render(directory, watch=False, related=None):
    settings = json.loads((directory / "settings.json").read_text())
    if settings.get("search") != "observer_puct_v1":
        raise ValueError("Expected an observer_puct_v1 run directory")
    training = list(rows(directory / "training.jsonl"))
    parts = [
        """<!doctype html><meta charset="utf-8"><title>Wiezen · Learning curve</title>
<style>
body{background:#f5f4ed;color:#17342f;font:16px/1.5 system-ui;max-width:1060px;margin:40px auto;padding:20px}
h1{font-size:38px;line-height:1.15}h2{font-size:21px;margin:32px 0 0;overflow-wrap:anywhere}
small,p{color:#48635e}p{margin:6px 0 14px}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
input{width:85px;margin:12px 15px 0 0}svg{margin-top:12px}td,th{border-bottom:1px solid #ced8d1;text-align:right;padding:8px}td:first-child,th:first-child{text-align:left}
tr:nth-child(even){background:#eaf0e8}.scroll{overflow:auto}
.funnel{display:flex;flex-wrap:wrap;gap:12px}.funnel div{flex:1;background:#e2eee5;padding:12px;min-width:130px}
strong{font-size:26px;display:block}progress{width:100%;height:14px;accent-color:#137663}b{color:#13584a}summary{cursor:pointer}details{margin-top:10px}
</style>"""
    ]
    if watch:
        parts.append('<meta http-equiv="refresh" content="10">')
    parts.append(
        "<small>WIEZEN &nbsp; / &nbsp; PYTORCH + RUST</small><h1>Learning curve</h1>"
    )
    temperature = settings.get("bid_temperature", 1.0)
    parts.append(
        f"<p><b>Bid temperature {temperature:g} · Card temperature 1</b> · {escape(directory.name)}</p>"
    )
    if related:
        other = json.loads((related / "settings.json").read_text())
        link = escape((related / "progress.html").resolve().as_uri())
        parts.append(
            f'<p><a href="{link}">View {escape(related.name)} · bid temperature {other.get("bid_temperature", 1.0):g}</a> · Separate training run</p>'
        )
    if training:
        last = training[-1]
        games = last["games"]
        n = settings["simulations"]
        counts = Counter()
        for record in training:
            counts.update(record["contracts"])
        if "trained_deals" in last:
            parts.append(f"""<h2>{last["trained_deals"]:,} total training deals</h2>
            <p>Started from {settings["previous_deals"]:,} deals · {last["updates"]:,} optimizer steps this run.
            All four seats use the latest network at the start of each batch.
            Training uses exploration noise. These counts do not measure playing strength.</p>""")
        parts.append(f"""<b>{games:,} self-play deals · {sum(r["decisions"] for r in training):,} training examples ·
        {last["seconds"]:.1f} seconds · {games / max(last["seconds"], 0.001):.1f} deals/s</b>
        <p>Only the {settings["parameters"]:,}-parameter PyTorch network trains. Rust runs the games.
        Self-play shares {n} trials across legal cards and {4 * n} across bids per decision.
        A trial stops at a new decision for the same seat or a fixed payout.</p>
        <details><summary>Self-play contracts · {counts["Redeal"] / games:.1%} redeals</summary>
        {escape(" · ".join(f"{k} {v:,}" for k, v in counts.most_common()))}</details>""")
        if "rounds" in settings:
            target = settings["rounds"] * settings["games"]
            parts.append(
                f'<progress value="{games}" max="{target}"></progress><small>{games:,} of {target:,} deals this run · {games / target:.1%}</small>'
            )
        if "practice" in last:
            parts.append(practice_report(training, 8 * n))
        if settings.get("active_bids"):
            parts.append(
                "<p><b>Experimental auction search</b> · Up to half the exploration budget follows the network’s preferences among bids other than Pass.</p>"
            )
        if "auction" in last:
            parts.append(redeal_trend(training))
            source = directory / "verified-outcomes.json"
            verified = json.loads(source.read_text()) if source.exists() else None
            parts.append(auction_report(training, 4 * n, verified, temperature))
        parts.append(chart(training))
    results = list(matches(directory))
    if results:
        parts.append("""<h2>Frozen checkpoints</h2><p>Each board is one deal played four ways.
    Points compare average seat scores per game. Higher favors the candidate.
    Elo counts ties as half a win and adds one draw. Brackets give 95% intervals from whole boards.
    Compare checkpoints within one table. Redeals count individual games.</p>""")
    previous = None
    status = ""
    for key, candidate, gaps, counts, balanced in results:
        if previous != key:
            if previous:
                parts.append(status)
            parts.append(comparison(key))
            parts.append("""<table><tr><th>Candidate</th><th>Boards</th><th>Won / tied / lost</th>
            <th>Redeals</th><th>Points gap</th><th>Δ Elo</th></tr>""")
            previous = key
        wins = sum(d > 0 for d in gaps)
        ties = gaps.count(0)
        n = len(gaps)
        parts.append(f"""<tr><td title="{escape(candidate)}">{label(candidate)}</td><td>{n}</td>
        <td>{wins} / {ties} / {n - wins - ties}</td><td>{counts["Redeal"] / (4 * n):.1%}</td>
        <td>{estimate(gaps, fmean)}</td><td>{estimate(gaps, elo_delta)}</td></tr>""")
        call = challenge_status(gaps, key[0] == "live")
        if min(key[4], key[6]) < 1000 or min(key[5], key[7]) < 15000:
            call = "Historical or fixed-work comparison. Use at least 1 s per card and 15 s per bid for strength tests."
        if n % 6 == 0 and not balanced:
            call = (
                "Seat orders are unbalanced. Complete all six layouts before comparing."
            )
        status = f"</table><p><b>Last row</b> · {call}</p>"
    parts.append(status)
    if results:
        parts.append("""<h2>When to try a tougher opponent</h2>
    <p>Use at least 100 balanced boards, at least 30 decisive boards, ≥70% decisive wins,
    and positive evidence for both wins and points. Keep the old comparison for overlap.
    Confirm on fresh boards. Only complete four-game boards are shown.</p>""")
    if training:
        rate = games / max(last["seconds"], 0.001)
        parts.append(f"""<details><summary>Estimate CPU training costs</summary>
        <label>USD per hour <input type=number min=.01 step=.01 id=price value=.25></label>
        <label>Deals/s <input type=number min=1 id=speed value={rate:.1f}></label>
        <label>USD budget <input type=number min=1 id=money value=5></label>
        <p id=result></p><small>Example price and local throughput. Enter measured cloud values.
        Excludes setup, evaluation, storage and tax. Strength is unknown.</small>
        <script>
        function estimate() {{
          const value = id => document.getElementById(id).valueAsNumber
          const hours = value("money") / value("price")
          const deals = Math.round(hours * 3600 * value("speed"))
          document.getElementById("result").textContent = isFinite(deals) && deals > 0 && hours > 0 ?
            hours.toFixed(1) + " hours, about " + deals.toLocaleString() + " training deals" : "Enter positive amounts"
        }}
        document.addEventListener("input", estimate)
        estimate()
        </script></details>""")
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--related", type=Path, help="Link to another local run dashboard"
    )
    parser.add_argument(
        "--until-trained",
        action="store_true",
        help="Refresh until the configured training run finishes",
    )
    args = parser.parse_args()
    output = args.directory / "progress.html"
    print(output.resolve(), flush=True)
    previous = None
    while True:
        sizes = {p: p.stat().st_size for p in args.directory.glob("*.json*")}
        if previous != sizes:
            if args.until_trained:
                settings = json.loads((args.directory / "settings.json").read_text())
                last = next(
                    reversed(list(rows(args.directory / "training.jsonl"))), None
                )
                args.watch = (
                    not last or last["games"] < settings["games"] * settings["rounds"]
                )
            tmp = output.with_suffix(".html.tmp")
            tmp.write_text(
                render(args.directory, args.watch, args.related), encoding="utf-8"
            )
            tmp.replace(output)
            previous = sizes
        if not args.watch:
            break
        time.sleep(5)


if __name__ == "__main__":
    main()
