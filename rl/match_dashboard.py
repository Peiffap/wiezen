"""Live dashboard for one timed duplicate matchup."""

import argparse
import time
from collections import Counter
from html import escape
from itertools import accumulate
from pathlib import Path
from statistics import fmean

from evaluate import ENGINES, elo_delta, estimate, rotations
from player_names import LABELS as LABELS
from player_names import player_name
from progress import rows

STYLE = """
body{margin:auto;max-width:1080px;padding:32px 22px;background:#f6f5ee;color:#153a34;font:16px/1.5 system-ui;font-variant-numeric:tabular-nums}
header,section{display:flex;gap:12px;flex-wrap:wrap;justify-content:space-between}
header{font-weight:650;font-size:14px;letter-spacing:1px}h1{font-size:clamp(25px,4vw,40px);margin:12px 0}
h2{font-size:20px;margin:26px 0 6px}p,small{color:#49645f;margin:6px 0 14px}
article{flex:1;background:#e1eee7;border-radius:10px;padding:14px;min-width:145px}
strong{font-size:28px;display:block}progress{width:100%;accent-color:#147465;height:12px;margin:12px 0}
table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{text-align:right;padding:8px 10px;border-bottom:1px solid #d5dfd9}
td:first-child,th:first-child{text-align:left}th{font-size:14px;background:#e6ede7}
.win{color:#077052}.loss{color:#a04021}div{overflow:auto}svg{display:block;width:100%;height:auto}
a{color:#09634f}
"""


RATED_MODES = {"rust_a", *ENGINES.values()}


def completed(games, target):
    """Validate all four rotations before assigning any points to a board."""
    if target < 1:
        raise ValueError("Expected a positive board count")
    if not games:
        return []
    first = games[0]
    fields = (
        "auction_rules",
        "candidate",
        "reference",
        "candidate_mode",
        "reference_mode",
        "candidate_hash",
        "reference_hash",
        "reference_card_ms",
        "reference_bid_ms",
        "simulations",
        "card_ms",
        "bid_ms",
    )
    boards = []
    for i, g in enumerate(games):
        b, r = divmod(i, 4)
        seats = list(rotations(b))[r]
        if (
            b >= target
            or (g["board"], g["rotation"], g["seed"]) != (b, r, first["seed"] + b)
            or g["mask"] != sum(1 << seat for seat in seats[:2])
            or len(g["scores"]) != 4
            or sum(g["scores"]) != 0
            or any(g.get(k) != first.get(k) for k in fields)
            or g["reference_mode"] not in RATED_MODES
            or g["candidate_mode"] not in RATED_MODES
            or g.get("simulations", 0) != 0
            or min(
                g["card_ms"], g["bid_ms"], g["reference_card_ms"], g["reference_bid_ms"]
            )
            <= 0
        ):
            raise ValueError(f"Inconsistent paired match at game {i + 1}")
        if r == 3:
            boards.append(games[i - 3 : i + 1])
    return boards


def candidate_scores(g):
    return [s for p, s in enumerate(g["scores"]) if g["mask"] & (1 << p)]


def net(g):
    return sum(candidate_scores(g))


def forecasts(games):
    """Pair a chosen action's estimated seat points with that same seat's payout."""
    groups = {}
    for game in games:
        for seat, action, legal, _, _, prediction in game.get("trace", []):
            # Exchange requests also use card IDs but offer more than 13 choices.
            if legal < 2 or action == 82 or (action < 52 and legal > 13):
                continue
            side = "Candidate" if game["mask"] & (1 << seat) else "Reference"
            phase = "Card" if action < 52 else "Bid"
            groups.setdefault((side, phase), []).append(
                (prediction, game["scores"][seat])
            )
    for (side, phase), pairs in sorted(groups.items()):
        measured = [(v, y) for v, y in pairs if v is not None]
        if measured:
            yield (
                side,
                phase,
                len(measured),
                len(pairs),
                fmean(v for v, _ in measured),
                fmean(y for _, y in measured),
                fmean(abs(v - y) for v, y in measured),
            )


def signed(n):
    color = "win" if n > 0 else "loss" if n < 0 else ""
    return f'<b class="{color}">{n:+g}</b>'


def chart(running, target):
    scale = 66 / max(1, *map(abs, running))
    coords = [(12 + 960 * i / target, 78 - n * scale) for i, n in enumerate(running)]
    line = " ".join(f"{x:.2f},{y:.2f}" for x, y in coords)
    dots = "".join(
        f'<circle cx="{x}" cy="{y}" r="4" fill="#126c59"><title>Board {i} · {running[i]:+g}</title></circle>'
        for i, (x, y) in enumerate(coords)
    )
    return f"""<svg viewBox="0 0 990 156" role="img" aria-label="Cumulative candidate points">
    <path d="M12 78H980" stroke="#869891" stroke-dasharray="5 5"/>
    <polyline points="{line}" fill="none" stroke="#126c59" stroke-width="3"/>{dots}</svg>"""


def render(games, target):
    boards = completed(games, target)
    n = len(boards)
    refresh = '<meta http-equiv="refresh" content="5">' if n < target else ""
    left = (
        player_name(games[0]["candidate_mode"], games[0]["candidate"])
        if games
        else "Candidate"
    )
    right = (
        player_name(games[0]["reference_mode"], games[0]["reference"])
        if games
        else "Reference"
    )
    body = [
        f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">{refresh}
    <title>Wiezen · Duplicate match</title><style>{STYLE}</style>
    <header>WIEZEN / DUPLICATE MATCH <span>{"LIVE" if refresh else "FINAL"} · {n} / {target} BOARDS</span></header>
    <h1>{left} vs {right}</h1>
    <progress max="{target}" value="{n}"></progress>"""
    ]
    if games and "inference" in (
        games[0]["candidate_mode"],
        games[0]["reference_mode"],
    ):
        body.append(
            "<p>Bid and card inference weights legal hands using observed bids, passes, "
            "overcalls and earlier card choices. Uniform legal hands uses only known cards "
            "and hard constraints. Both observe the auction and follow the same rules. "
            "The original full rollout player separately discounts implausible bids during bidding.</p>"
        )
    if games and "contract_ranks" in (
        games[0]["candidate_mode"],
        games[0]["reference_mode"],
    ):
        body.append(
            "<p>Consecutive rank grouping searches one representative of consecutive private cards in the same suit. It applies to simulated play during bidding and to card decisions. Public cards remain distinct.</p>"
        )
    if games and games[0]["candidate_mode"] == "incumbent_v1":
        body.append(
            "<p>Bidding follows the reference. During play the candidate tests the leading card first and drops cards that consistently score worse on the same hidden hands.</p>"
        )
    if games and games[0]["candidate_mode"] == "incumbent_v2":
        body.append(
            "<p>The candidate drops weak cards during play and inside simulated bids. It also drops weak bids while protecting Pass and the three leading alternatives.</p>"
        )
    if len(games) % 4:
        body.append(
            f"<h2>Board {n + 1} in progress</h2><p>These games enter the standings after all four rotations finish.</p>"
        )
        for g in games[4 * n :]:
            detail = f" · {sum(g['visits']):,} visits" if "visits" in g else ""
            if g.get("screen") and g["candidate_mode"].startswith("incumbent_"):
                work = Counter()
                for seat, record in enumerate(g["screen"]):
                    if g["mask"] & (1 << seat):
                        work.update(record)
                detail += f" · {work['eliminated']:,} cards eliminated · {work['capped']:,} cut mid-play"
            body.append(
                f"<p>Game {g['rotation'] + 1} · {escape(g['contract'])} · {left} {signed(net(g))}{detail}</p>"
            )
    if not boards:
        return (
            "".join(body)
            + "Waiting for the first four rotations. Results publish in board order."
        )
    first = games[0]
    points = [sum(map(net, b)) for b in boards]
    gaps = [p / 4 for p in points]
    running = list(accumulate(points, initial=0))
    match_points = running[-1]
    wins = sum(p > 0 for p in points)
    ties = points.count(0)
    contracts = Counter(g["contract"] for b in boards for g in b)
    if first.get("screen"):
        for inside, label in [(True, left), (False, right)]:
            work = Counter()
            for b in boards:
                for g in b:
                    for p, r in enumerate(g["screen"]):
                        if bool(g["mask"] & (1 << p)) == inside:
                            work.update(r)
            mode = first["candidate_mode" if inside else "reference_mode"]
            if work["bids"]:
                body.append(f"""<h2>{label} · bidding</h2>
                    <p>{work["bids"]:,} choices · {work["bid_draws"] / work["bids"]:,.1f} initial hands per bid · {work["bid_confirmations"] / work["bids"]:,.1f} confirmation hands per bid · {work["bid_us"] / work["bids"] / 1e6:.2f} s per bid</p>""")
                if mode == "incumbent_v2":
                    body.append(
                        f"""<p>{work["bid_eliminated"]:,} bids eliminated · {work["bid_skipped"]:,} bid evaluations skipped · {work["bid_private_skips"]:,} private card trials skipped</p>"""
                    )
            if mode.startswith("incumbent_") or (
                mode in ("rust_a", "contract_ranks", "uniform", "inference")
                and work["plays"]
            ):
                body.append(f"""<h2>{label} · card search</h2>
                <p>{work["plays"]:,} choices · {work["full"]:,} completed continuations · {work["eliminated"]:,} cards eliminated</p>""")
                if mode.startswith("incumbent_"):
                    body.append(
                        f"<p>{work['capped']:,} cut mid-play · {work['skipped']:,} later continuations skipped</p>"
                    )
                if mode == "contract_ranks":
                    body.append(
                        f"<p>{work['grouped_cards']:,} legal cards reused a representative's search at the root.</p>"
                    )
                if work["plays"] and work["play_us"]:
                    body.append(
                        f"""<p>{work["draws"] / work["plays"]:,.1f} hidden hands per choice · {work["play_us"] / work["plays"] / 1000:,.1f} ms per choice · {work["play_visits"] * 1e6 / work["play_us"]:,.0f} tree visits/s</p>"""
                    )
            elif work["decisions"]:
                body.append(
                    f"""<p>{label} · {work["decisions"]:,} screened decisions · {work["short"]:,} short readings · {work["full"]:,} full evaluations · {work["capped"]:,} capped · {work["skipped"]:,} skipped · {work["rechecks"]:,} rechecks · {work["restored"]:,} restorations</p>"""
                )
    estimates = list(forecasts(g for board in boards for g in board))
    if estimates:
        body.append(
            "<h2>Selected moves · seat points</h2><p>One observation per choice with a recorded forecast. "
            "Longer hands contribute more card decisions. Forced moves and exchanges are excluded.</p>"
            "<div><table><tr><th>Player</th><th>Phase</th><th>Recorded / choices</th>"
            "<th>Mean estimate</th><th>Mean payout</th><th>Mean absolute error</th></tr>"
        )
        for side, phase, count, choices, predicted, actual, error in estimates:
            label = left if side == "Candidate" else right
            body.append(
                f"<tr><td>{label}</td><td>{phase}</td><td>{count:,} / {choices:,}</td>"
                f"<td>{predicted:+.2f}</td><td>{actual:+.2f}</td><td>{error:.2f}</td></tr>"
            )
        body.append("</table></div>")
    body.append("<h2>All decisions including bids</h2>")
    for inside, label in [(True, left), (False, right)]:
        visits = sum(
            g["visits"][i]
            for b in boards
            for g in b
            for i in range(4)
            if bool(g["mask"] & (1 << i)) == inside and "visits" in g
        )
        seconds = sum(
            g["seconds"][i]
            for b in boards
            for g in b
            for i in range(4)
            if bool(g["mask"] & (1 << i)) == inside and "seconds" in g
        )
        if seconds:
            body.append(
                f"<p>{label} · {visits:,} visits · {visits / seconds:,.0f}/s · {seconds:,.1f} search seconds</p>"
            )
    body.append(f"""<p>Checkpoint {escape(first["candidate"])} · {first["card_ms"]} ms per card · {first["bid_ms"]:,} ms per bid · {right} {first["reference_card_ms"]} / {first["reference_bid_ms"]:,} ms · {escape(first["reference"])}</p>
    <section><article>{left} points<strong>{signed(match_points)}</strong>{match_points / (8 * n):+.2f} per seat</article>
    <article>{right} points<strong>{signed(-match_points)}</strong>{-match_points / (8 * n):+.2f} per seat</article>
    <article>{left} W / D / L<strong>{wins} / {ties} / {n - wins - ties}</strong>By complete board</article>
    <article>Games scored<strong>{n * 4} / {target * 4}</strong>{contracts["Redeal"]} redeals included</article></section>
    <h2>Cumulative candidate points</h2>{chart(running, target)}
    <p>Each deal is played four times. Each of the four players gets every hand once.
    Dashed line marks zero. Hover over a point for the running total.</p>
    <p><b>{left} advantage per seat</b> {estimate(gaps, fmean)} points · <b>Provisional Δ Elo</b> {estimate(gaps, elo_delta)}</p>
    <small>95% intervals resample complete boards. Elo gives ties half credit and adds one draw. Small samples are uncertain.
    {"The final block of six seat layouts is incomplete." if n % 6 else ""}</small>
    <h2>Board results</h2><p>Each game shows the combined points for {left} with both seat payouts underneath.
    In a partnership game the two seats can be opponents and their payouts can cancel.
    Hover for all four seats. The latest complete board appears first.</p>
    <div><table><tr><th>Board</th><th>Game 1</th><th>Game 2</th><th>Game 3</th><th>Game 4</th><th>Board total</th><th>Running total</th></tr>""")
    for i in reversed(range(n)):
        body.append(f'<tr><td title="Deal seed {boards[i][0]["seed"]}">{i + 1}</td>')
        for g in boards[i]:
            seats = ", ".join(
                f"Seat {p + 1} · {left if g['mask'] & 1 << p else right} {s:+g}"
                for p, s in enumerate(g["scores"])
            )
            a, b = candidate_scores(g)
            detail = (
                ""
                if g["contract"] == "Redeal"
                else f"<br><small>{a:+g} / {b:+g}</small>"
            )
            body.append(
                f'<td title="{seats}">{escape(g["contract"])} {signed(a + b)}{detail}</td>'
            )
        body.append(
            f"<td>{signed(points[i])}</td><td>{signed(running[i + 1])}</td></tr>"
        )
    body.append(
        f"</table></div><h2>Contracts played</h2><p>Includes all completed rotations. Points include both declaring and defending.</p><div><table><tr><th>Contract</th><th>Games</th><th>{left}</th><th>{right}</th></tr>"
    )
    for name, count in contracts.most_common():
        p = sum(net(g) for b in boards for g in b if g["contract"] == name)
        body.append(
            f"<tr><td>{escape(name)}</td><td>{count}</td><td>{signed(p)}</td><td>{signed(-p)}</td></tr>"
        )
    body.append(
        '</table></div><p><a href="games.jsonl">Per-game data</a> · <a href="run.log">Evaluation log</a></p>'
    )
    return "".join(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--boards", required=True, type=int)
    args = parser.parse_args()
    log = args.directory / "games.jsonl"
    output = args.directory / "index.html"
    print(output.resolve(), flush=True)
    previous = -1
    while True:
        games = list(rows(log)) if log.exists() else []
        if len(games) != previous:
            tmp = output.with_suffix(".tmp")
            tmp.write_text(render(games, args.boards), encoding="utf-8")
            tmp.replace(output)
            previous = len(games)
        if len(games) >= 4 * args.boards:
            break
        time.sleep(3)


if __name__ == "__main__":
    main()
