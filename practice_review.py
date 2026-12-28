"""Private-view practice reviews. Only finished public tables go to disk."""

import json
import secrets
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import fmean

import rules
import strategy

BID_SECONDS = 60
CARD_SECONDS = 10
MIN_GAP = 0.5
HISTORY = Path(__file__).with_name("practice_history.sqlite3")


def save(path, key, view, picks):
    if view["phase"] != "Done":
        raise ValueError("Finish the deal before saving it")
    fields = (
        "dealer",
        "turned",
        "declaration",
        "contract",
        "side",
        "trump",
        "hand",
        "bids",
        "records",
        "open",
        "exchange",
        "refused",
        "scores",
    )
    game = {k: view[k] for k in fields if k in view}
    game.update(
        opponents=picks, date=datetime.now().astimezone().isoformat(timespec="seconds")
    )
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS deals
                    (id TEXT PRIMARY KEY, game TEXT NOT NULL, results TEXT NOT NULL DEFAULT '[]')""")
        db.execute(
            "INSERT OR IGNORE INTO deals(id, game) VALUES(?, ?)",
            (key, json.dumps(game)),
        )


def history(path):
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        return {
            key: (json.loads(game), json.loads(results))
            for key, game, results in db.execute(
                "SELECT id, game, results FROM deals ORDER BY rowid DESC"
            )
        }


def bid_label(bid):
    name = bid["action"]
    if name.startswith("Abondance") or name == "Solo":
        return name + " " + (bid.get("trump") or "NT")
    return name


@dataclass
class Turn:
    label: str
    chosen: str
    context: str
    inputs: dict
    forced: bool = False

    @property
    def card(self):
        return "trick" in self.inputs


def decisions(game):
    """Recover the acting hand and public prefix before each human choice."""
    dealer, turned = game["dealer"], game["turned"]
    records = [(p, c) for p, c in game["records"]]
    remaining = set(game["hand"]) | {c for p, c in records if p == 0}
    original = remaining.copy()
    exchange = (turned, *game["exchange"]) if game["exchange"] else None
    if exchange:
        _, requested, owner = exchange
        if dealer == 0:
            original.remove(requested)
            original.add(turned)
        elif owner == 0:
            original.remove(turned)
            original.add(requested)
    declaration, caller = game["declaration"] or (None, None)
    auction = dict(
        hand=sorted(original),
        dealer=dealer,
        turned_card=turned,
        troel_overcall=bool(declaration),
        base_contract=declaration,
        base_declarer=caller,
    )
    bids = []
    asker = None
    for seat, name, suit in game["bids"]:
        bid = dict(seat=seat, action=name, trump=suit)
        if name == "Vraag":
            asker = seat
        if name == "Meegaan":
            bid["joins"] = asker
        if seat == 0:
            legal = rules.legal_actions(bids, turned, declaration)
            context = (
                "Responding to Vraag"
                if "Meegaan" in legal
                else "Opening auction"
                if "Vraag" in legal
                else "Facing a higher bid"
            )
            yield Turn(
                f"Bid {len(bids) + 1}",
                bid_label(bid),
                context,
                dict(auction, bids=bids.copy(), phase="auction"),
                len(legal) == 1,
            )
        bids.append(bid)

    contract = game["contract"]
    partner = records[0][0] if contract in ("Troel", "Troela") else None
    spec = rules.resolve(bids, dealer, turned, declaration, caller, partner)
    if spec and spec["contract"] == "Vraag alleen" and spec["declarer"] == 0:
        yield Turn(
            "Unjoined Vraag",
            contract,
            "Playing alone",
            dict(auction, bids=bids, phase="ask_alone"),
        )
    if contract == "Redeal":
        return
    if (
        contract == "Miserie"
        and dealer not in game["side"]
        and dealer in (spec.get("miserie_players") or [spec["declarer"]])
    ):
        spec = rules.withdraw_dealer(spec, dealer)
    if not spec or spec["contract"] != contract:
        raise ValueError("Practice contract disagrees with the auction")
    trump = game["trump"]
    exposed = {int(p): set(cards) for p, cards in game.get("open", {}).items()}
    for p, c in records:
        if p in exposed:
            exposed[p].add(c)
    won = [0] * 4
    played = set()
    for i, (p, c) in enumerate(records):
        if p == 0:
            trick = records[i - i % 4 : i]
            forced = (partner is not None and i == 0) or len(
                strategy.legal_cards(remaining, trick, trump)
            ) == 1
            task = (
                "Leading"
                if not trick
                else "Following suit"
                if c[0] == trick[0][1][0]
                else "Void in lead suit"
            )
            role = "declaring" if 0 in game["side"] else "defending"
            yield Turn(
                f"Trick {i // 4 + 1}",
                c,
                f"{contract} · {task} · {role}",
                dict(
                    hand=sorted(remaining),
                    played=sorted(played),
                    played_records=records[:i],
                    trick=trick,
                    tricks_won=won.copy(),
                    seat=0,
                    leader=records[i - i % 4][0],
                    trump=trump,
                    voids={},
                    contract=contract,
                    target=spec["target"],
                    declarer=spec["declarer"],
                    partner=spec["partner"],
                    bids=bids,
                    dealer=dealer,
                    turned_card=turned,
                    declaration=(declaration, caller, partner) if declaration else None,
                    miserie_players=spec.get("miserie_players"),
                    open_hands={s: sorted(h - played) for s, h in exposed.items()},
                    exchange=exchange,
                    refused=game["refused"],
                    exhaust_candidates=True,
                ),
                forced,
            )
            remaining.remove(c)
        played.add(c)
        if i % 4 == 3:
            won[strategy.trick_winner(records[i - 3 : i + 1], trump)] += 1


def search(turn):
    seed = secrets.randbits(63)
    if turn.card:
        rows = strategy.recommend(
            **turn.inputs, time_budget_seconds=CARD_SECONDS, seed=seed
        )
    else:
        rows = strategy.auction_tree_advice(
            **turn.inputs, time_budget=BID_SECONDS, seed=seed
        )
    options = []
    for row in rows:
        options.append(
            dict(
                name=row["card"] if turn.card else bid_label(row),
                ev=row["expected_score"],
                positive=row[
                    "positive_probability" if turn.card else "success_probability"
                ],
                samples=row["samples"],
                initial=row.get("initial_score"),
                confirmed=row.get("confirmed"),
                stands=row.get("stands_probability"),
                success=row.get("contract_probability"),
                standing_points=row.get("contract_expected_score"),
            )
        )
    return options


def compare(options, chosen):
    """Compare on a common sample if the chosen bid missed the shortlist."""
    best = options[0]
    actual = next(option for option in options if option["name"] == chosen)
    field = "initial" if actual["confirmed"] is False else "ev"
    return dict(
        best=best["name"],
        actual=actual[field],
        preferred=best[field],
        gap=best[field] - actual[field],
        initial=field == "initial",
    )


def review(turn):
    if turn.forced:
        return dict(forced=True)
    options = search(turn)
    result = compare(options, turn.chosen)
    result.update(
        options=options, seconds=CARD_SECONDS if turn.card else BID_SECONDS, flag=False
    )
    if result["gap"] >= MIN_GAP:
        repeat = compare(search(turn), turn.chosen)
        result["repeat"] = repeat
        result["flag"] = repeat["best"] == result["best"] and repeat["gap"] >= MIN_GAP
    return result


def review_deal(path, key):
    """Checkpoint after each decision. Never replace a completed estimate on resume."""
    with closing(sqlite3.connect(path)) as db:
        game, done = db.execute(
            "SELECT game, results FROM deals WHERE id=?", (key,)
        ).fetchone()
        results = json.loads(done)
        for turn in list(decisions(json.loads(game)))[len(results) :]:
            results.append(review(turn))
            replacement = json.dumps(results)
            with db:
                updated = db.execute(
                    "UPDATE deals SET results=? WHERE id=? AND results=?",
                    (replacement, key, done),
                )
                if not updated.rowcount:
                    return
            done = replacement


def lesson(turn, result):
    chosen, best = turn.chosen, result["best"]
    if not turn.card:
        if turn.label == "Unjoined Vraag":
            return (
                "Playing alone too often"
                if best == "Redeal"
                else "Declining playable Vraag hands"
            )
        if chosen == "Pass":
            return f"Passing instead of {best}"
        if best == "Pass":
            return f"Choosing {chosen} over a pass"
        return f"Choosing {chosen} over {best}"
    trump = turn.inputs["trump"]
    if chosen[0] == best[0]:
        return (
            "Playing higher than suggested"
            if strategy.CARD_RANK[chosen] > strategy.CARD_RANK[best]
            else "Playing lower than suggested"
        )
    if chosen[0] == trump:
        return "Spending a trump instead of keeping it"
    if best[0] == trump:
        return "Keeping a trump instead of playing it"
    return "Choosing a different suit"


def patterns(games):
    """Count a tendency once per deal, even when it recurs on several tricks."""
    opportunities = defaultdict(set)
    flags = defaultdict(dict)
    for key, (game, results) in games.items():
        if not results:
            continue
        for turn, r in zip(decisions(game), results):
            if turn.forced:
                continue
            context = turn.context
            opportunities[context].add(key)
            if r["flag"]:
                category = (context, lesson(turn, r))
                previous = flags[category].get(key)
                if previous is None or r["gap"] > previous[0]:
                    flags[category][key] = (r["gap"], turn.label)
    return sorted(
        [
            dict(
                context=c,
                lesson=advice,
                count=len(items),
                total=len(opportunities[c]),
                gap=fmean(v[0] for v in items.values()),
                examples=items,
            )
            for (c, advice), items in flags.items()
            if len(items) >= 3
        ],
        key=lambda p: (-p["count"], -p["gap"]),
    )


if __name__ == "__main__":
    for key in sys.argv[2:]:
        review_deal(Path(sys.argv[1]), key)
