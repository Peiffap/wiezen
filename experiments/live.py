"""Write a self-refreshing, local scoreboard beside a duplicate log."""

from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

from experiments import behavior


def summary(game):
    seats = game["agent_by_seat"]
    totals = [0] * 4
    for seat, points in enumerate(game["score_changes"]):
        totals[seats[seat]] = points
    bids = [b["analysis"] for b in game["bids"]]
    bids.extend(b["unjoined"]["analysis"] for b in game["bids"] if "unjoined" in b)
    plays = [r for r in game["card_searches"] if r]

    def count(rows):
        if any(r.get("tree_visits") is None for r in rows):
            return None
        return sum(r["tree_visits"] for r in rows)

    work = [None] * 4
    for p, agent in enumerate(seats):
        offers = [
            d["analysis"]
            for b in game["bids"]
            if b["seat"] == p
            for d in (b, b.get("unjoined"))
            if d
        ]
        cards = [
            r
            for (seat, _), r in zip(
                game["played_records"], game["card_searches"], strict=True
            )
            if r and seat == p
        ]
        work[agent] = (count(offers), count(cards), len(offers), len(cards))
    name = game["contract"]
    if name != "Redeal":
        declarers = game.get("miserie_players") or [game["declarer"]]
        partner = game.get("partner")
        labels = []
        for p in declarers:
            team = [p] if partner is None else [p, partner]
            players = "+".join(f"P{seats[i] + 1}" for i in team)
            tricks = sum(game["tricks"][i] for i in team)
            labels.append(f"{players} {tricks} trick{'s' if tricks != 1 else ''}")
        name += " · " + ", ".join(labels)
        if (n := sum(game["tricks"])) < 13:
            name += f" · ended T{n}"
    return game["game"], name, totals, count(bids), count(plays), work


def render(meta, finished):
    total = meta["boards"] * 4
    refresh = '<meta http-equiv="refresh" content="3">' if len(finished) < total else ""
    totals = [sum(row[2][i] for row in finished) for i in range(4)]

    def number(n):
        return "—" if n is None else f"{n:,}"

    def score(n, counts):
        return f'<td class="{"win" if n > 0 else "loss" if n < 0 else ""}">{n:+}<small>{number(counts[0])} / {number(counts[1])}</small></td>'

    def averages(i):
        work = [r[5][i] for r in finished]

        def avg(j):
            n = sum(w[j + 2] for w in work)
            if not n or any(w[j] is None for w in work):
                return "—"
            return number(round(sum(w[j] for w in work) / n))

        return f"<small>{avg(0)} visits/bid · {avg(1)} visits/card</small>"

    players = "".join(
        f"<article>P{i + 1} · {escape(config['name'])}<b>{totals[i]:+} pts</b>"
        f"{config['budget'] * 1000:g} ms play · {config['bid_budget'] * 1000:g} ms bid{averages(i)}</article>"
        for i, config in enumerate(meta["players"])
    )
    notes = "".join(
        f"<div><strong>{escape(label)}</strong> {escape(note)}</div>"
        for label, note in behavior.match_notes(meta).items()
    )
    games = "".join(
        f"<tr><td>{index}</td><td>{(index - 1) // 4 + 1}</td><td>{escape(name)}</td>"
        f"{''.join(map(score, points, work))}<td>{number(bids)}</td><td>{number(plays)}</td></tr>"
        for index, name, points, bids, plays, work in reversed(finished)
    )
    status = "Live · refreshes every 3 seconds" if refresh else "Complete"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">{refresh}
<title>Wiezen · {len(finished)}/{total}</title>
<style>
body{{margin:3vw auto;width:94%;max-width:1180px;background:#102625;color:#e5efea;font:15px system-ui;font-variant-numeric:tabular-nums}}
h1{{margin:.4em 0}}p,th{{color:#b2cdc5}}section{{display:flex;flex-wrap:wrap;gap:12px}}
article{{background:#1b3b38;flex:1;padding:16px;border-radius:10px;font-size:13px}}b{{display:block;font-size:24px;padding:8px 0}}
aside{{line-height:1.5;margin:16px 0}}aside div{{margin:6px 0}}strong{{color:#74dfab;margin-right:.45em}}
progress{{width:100%;margin-bottom:20px;accent-color:#74dfab}}table{{width:100%;border-collapse:collapse;white-space:nowrap}}
td,th{{border-bottom:1px solid #33524e;padding:10px;text-align:right}}th{{position:sticky;top:0;background:#102625}}td:nth-child(3),th:nth-child(3){{text-align:left}}
small{{display:block;color:#b2cdc5;margin-top:5px}}.win{{color:#73efbe}}.loss{{color:#ffac91}}tr:first-child td{{background:#1b3b38}}
</style>
<p>WIEZEN &nbsp; / &nbsp; Seed {meta["seed"]} &nbsp; / &nbsp; {status}</p>
<h1>{len(finished)} of {total} games</h1><progress value="{len(finished)}" max="{total}"></progress>
<section>{players}</section>
<aside>{notes}</aside>
<p>Newest result first. Under each score are bidding / card visits for that game. Averages exclude forced cards without search. Counts show inner Rust tree visits, including repeats and interrupted searches. A dash means unavailable.</p>
<table><thead><tr><th>Game</th><th>Board</th><th>Contract · declarers</th><th>P1</th><th>P2</th><th>P3</th><th>P4</th><th>Bid visits</th><th>Play visits</th></tr></thead>
<tbody>{games}</tbody></table></html>"""


def publish(path, meta, finished):
    with NamedTemporaryFile(
        mode="w", dir=path.parent, encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(render(meta, finished))
    Path(tmp.name).replace(path)
