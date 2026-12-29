"""Refit anchored board Elo for frozen players on complete duplicate boards."""

import argparse
import time
from html import escape
from pathlib import Path
from statistics import fmean

import numpy as np
from evaluate import elo_delta, estimate, fingerprint
from match_dashboard import STYLE, completed, net
from player_names import LABELS, player_name
from progress import rows

ANCHOR = ("rust_a", "", 100, 2500)
LONG_ANCHOR = ("rust_a", "", 1000, 15000)
SCALE = 400 / np.log(10)
# Historical live players had no checkpoint. Frozen screening models did.
LIVE_MODES = {
    "rust_a",
    "contract_ranks",
    "inference",
    "follow_count",
    "ordered",
    "ordered_outer_v2",
    "ordered_outer_16_v1",
    "uniform",
    "incumbent_v1",
    "incumbent_v2",
}


def player(g, side):
    mode = g[side + "_mode"]
    prefix = "reference_" if side == "reference" else ""
    path = g[side]
    digest = g.get(side + "_hash") or fingerprint(path)
    if mode in LIVE_MODES:
        if path != "live" or digest:
            raise ValueError("Invalid live opponent")
        digest = ""
    elif not digest:
        raise ValueError(f"Missing frozen model identity for {path}")
    return mode, digest, g[prefix + "card_ms"], g[prefix + "bid_ms"]


def collect(paths):
    matches, seen, players = [], set(), {}
    rules = set()
    builds = set()
    for path in paths:
        games = list(rows(path))
        if not games:
            continue
        # A live log may contain only a prefix of its declared schedule.
        boards = completed(games, games[0].get("planned_boards", (len(games) + 3) // 4))
        if not boards:
            continue
        first = games[0]
        rules.add(first.get("auction_rules"))
        build = first.get("build", {})
        builds.add(
            (
                build.get("native"),
                build.get("scoring"),
                build.get("rayon"),
                first.get("workers"),
            )
        )
        if len(builds) > 1:
            raise ValueError(
                f"Different or unverified builds or worker settings in one rating pool at {path}"
            )
        if len(rules) > 1:
            raise ValueError(f"Different auction rules in one rating pool at {path}")
        if (
            first.get("simulations")
            or first["card_ms"] <= 0
            or first["reference_card_ms"] <= 0
        ):
            raise ValueError("Only timed matches enter the league")
        left, right = (player(first, k) for k in ("candidate", "reference"))
        if left == right:
            raise ValueError("Identical players")
        players[left] = first["candidate"]
        players[right] = first["reference"]
        points = []
        for board in boards:
            key = board[0]["seed"]
            if key in seen:
                raise ValueError(f"Repeated matchup or reused seed {key}")
            seen.add(key)
            points.append(sum(map(net, board)) / 4)
        matches.append((path, left, right, points))
    return matches, players


def fit(matches, anchor=ANCHOR):
    # A draw contributes half a win per side. One observation per board.
    # Fix the reference and exclude disconnected opponents.
    pool = {anchor}
    while True:
        before = len(pool)
        for _, a, b, _ in matches:
            if a in pool or b in pool:
                pool.update((a, b))
        if before == len(pool):
            break
    ids = sorted(pool - {anchor})
    result = {anchor: (1500.0, 0.0)}
    if not ids:
        return result
    design = []
    scores = []
    counts = []
    for _, a, b, x in matches:
        if a not in pool:
            continue
        design.append([int(p == a) - int(p == b) for p in ids])
        scores.append(sum((v > 0) + 0.5 * (v == 0) for v in x))
        counts.append(len(x))
    X = np.asarray(design, dtype=float)
    n = np.asarray(counts)
    # Weak zero-centered prior on Elo difference to the fixed anchor.
    precision = np.eye(len(ids)) * (SCALE / 350) ** 2
    r = np.zeros(len(ids))
    for _ in range(60):
        prob = 1 / (1 + np.exp(-X @ r))
        info = X.T @ ((n * prob * (1 - prob))[:, None] * X) + precision
        delta = np.linalg.solve(info, X.T @ (scores - n * prob) - precision @ r)
        r += delta
        if np.max(np.abs(delta)) < 1e-8:
            break
    else:
        raise ValueError("Rating fit failed to converge")
    radius = 1.96 * SCALE * np.sqrt(np.diag(np.linalg.inv(info)))
    result.update(zip(ids, zip(1500 + SCALE * r, radius, strict=True), strict=True))
    return result


def render(paths, watch=False, anchor=ANCHOR):
    matches, players = collect(paths)
    ratings = fit(matches, anchor)

    def name(p):
        mode, digest, card, bid = p
        tag = f" · {digest[:8]}" if digest else ""
        return f"{player_name(mode, players[p])}{tag} · {card}/{bid} ms"

    refresh = '<meta http-equiv="refresh" content="30">' if watch else ""
    page = [
        f"""<!doctype html><meta charset="utf-8">{refresh}<title>Wiezen league</title><style>{STYLE}td:first-child,.matches td:nth-child(2){{white-space:normal;text-align:left;min-width:170px}}p{{overflow-wrap:anywhere}}</style>
    <header>WIEZEN / FROZEN PLAYERS <span>{sum(len(m[3]) for m in matches)} paired boards</span></header>
    <h1>Search league</h1><p>{LABELS[anchor[0]]} at {anchor[2]:,} / {anchor[3]:,} ms is fixed at 1,500. Each four-game board counts once. Ties count half. Higher is better.</p>
    <div><table><tr><th>Player · card/bid</th><th>Boards</th><th>W / D / L</th><th>Elo</th><th>Approx. 95% range</th></tr>"""
    ]
    for p in sorted(players, key=lambda p: -ratings.get(p, (0,))[0]):
        x = [
            v if p == a else -v
            for _, a, b, points in matches
            if p in (a, b)
            for v in points
        ]
        w = sum(v > 0 for v in x)
        t = x.count(0)
        value, margin = ratings.get(p, (None, None))
        score = "Unlinked" if value is None else f"{value:.0f}"
        ci = f"{value - margin:.0f}–{value + margin:.0f}" if margin else "—"
        page.append(
            f'<tr><td title="{escape(players[p])}">{name(p)}</td><td>{len(x)}</td><td>{w} / {t} / {len(x) - w - t}</td><td>{score}</td><td>{ci}</td></tr>'
        )
    page.append("""</table></div><p>Legacy logs without build metadata assume stable engine identities. Verify their revisions separately. Provisional Bradley–Terry ratings with a 350 Elo standard deviation prior and approximate model intervals. Small samples and repeated hands across opponents limit precision. Unlinked groups need a match to the anchor pool.</p>
    <h2>Frozen comparisons</h2><p>Each row compares the candidate directly with its opponent. Brackets show 95% intervals from resampling complete four-game boards. An interval is unavailable when the sample lacks variation. Results are provisional while games are running.</p>
    <div><table class="matches"><tr><th>Candidate</th><th>Opponent</th><th>Boards</th><th>Points per seat gap</th><th>ΔElo</th><th>Report</th></tr>""")
    for path, a, b, x in reversed(matches):
        report = escape(path.with_name("index.html").resolve().as_uri())
        page.append(
            f'<tr><td>{name(a)}</td><td>{name(b)}</td><td>{len(x)}</td><td>{estimate(x, fmean)}</td><td>{estimate(x, elo_delta)}</td><td><a href="{report}">Match</a></td></tr>'
        )
    page.append("</table></div><h2>Weights</h2>")
    for p, path in players.items():
        if p[1]:
            page.append(f"<p><b>{name(p)}</b> · {escape(path)}</p>")
    return "".join(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--history", type=Path, nargs="*", default=[])
    parser.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--long", action="store_true", help="Anchor a separate 1000/15000 ms league"
    )
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    target = args.directory / "index.html"
    last = None
    while True:
        paths = args.history + sorted(
            args.directory.glob("*/games.jsonl"), key=lambda p: p.stat().st_mtime
        )
        sizes = [(p, p.stat().st_size) for p in paths]
        if sizes != last:
            tmp = target.with_suffix(".tmp")
            tmp.write_text(
                render(paths, args.watch, LONG_ANCHOR if args.long else ANCHOR)
            )
            tmp.replace(target)
            last = sizes
        if not args.watch:
            break
        time.sleep(20)


if __name__ == "__main__":
    main()
