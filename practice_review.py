"""Review completed deals in a separate process, checkpointing each estimate."""

import json
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
from collections import defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from statistics import fmean

import rules
import strategy

BID_SECONDS = 60
CARD_SECONDS = 10
OPPONENT_BID_SECONDS = 5
OPPONENT_CARD_SECONDS = 1
MIN_GAP = 0.5
HISTORY = Path(__file__).with_name("practice_history.sqlite3")


def manual_view(record):
    """Adapt a scored manual log to the end-of-table practice representation."""
    records = record["played_records"]
    played = {c for _, c in records}
    declaration = record.get("declaration")
    exchange = record.get("exchange")
    side = record.get("miserie_players") or [record["declarer"]]
    if record.get("partner") is not None:
        side = [*side, record["partner"]]
    exposed = {
        int(p): sorted(set(cards) - played)
        for p, cards in (record.get("open_hands") or {}).items()
    }
    hand = sorted(set(record["hand"]) - played)
    remaining = record.get("remaining")
    if remaining is None and len(records) < 52 and exposed:
        # Even an early settlement can identify the last hidden hand when
        # two opponents played open. Use the exact complement, never a guess.
        known = {**exposed, 0: hand}
        if len(known) >= 3:
            unseen = set(rules.DECK).difference(played, *known.values())
            remaining = {p: known.get(p, sorted(unseen)) for p in range(4)}
    return dict(
        phase="Done",
        source="manual",
        players=record.get("players", []),
        game_no=record.get("game_no"),
        dealer=record["dealer"],
        turned=record["turned_card"],
        declaration=declaration[:2] if declaration else None,
        hand=hand,
        bids=[(b["seat"], b["action"], b.get("trump")) for b in record["bids"]],
        contract=record["contract"],
        side=side,
        trump=record["trump"],
        records=records,
        open=exposed,
        exchange=exchange[1:] if exchange else None,
        refused=record.get("refused") or [],
        scores=record["score_changes"],
        remaining=remaining,
    )


def _snapshot(view, picks):
    if view["phase"] != "Done":
        raise ValueError("Finish the deal before saving it")
    fields = (
        "players",
        "game_no",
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
        "remaining",
    )
    game = {k: view[k] for k in fields if k in view}
    game.update(
        source=view.get("source", "practice"),
        opponents=picks,
        date=datetime.now().astimezone().isoformat(timespec="seconds"),
    )
    return json.dumps(game)


@contextmanager
def _write(path):
    # Serialize job claims and enqueue with the worker's final empty-queue check.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS deals
                    (id TEXT PRIMARY KEY, game TEXT NOT NULL, results TEXT NOT NULL DEFAULT '[]')""")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs
                    (id TEXT PRIMARY KEY REFERENCES deals(id), state TEXT NOT NULL, pid INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS estimates (
                    id TEXT NOT NULL REFERENCES deals(id),
                    seat INTEGER NOT NULL,
                    turn INTEGER NOT NULL,
                    fixed INTEGER NOT NULL,
                    result TEXT NOT NULL,
                    PRIMARY KEY(id, seat, turn, fixed)
                    ) WITHOUT ROWID""")
        yield db


def _insert(db, key, game):
    db.execute(
        "INSERT OR IGNORE INTO deals(id, game, results) VALUES(?, ?, '[]')",
        (key, game),
    )


def save(path, key, view, picks=()):
    game = _snapshot(view, picks)
    with _write(path) as db:
        _insert(db, key, game)


def archive_manual(key, view):
    """Preserve the replay even on a manual-only installation."""
    try:
        strategy.require_native()
    except RuntimeError:
        save(HISTORY, key, view)
    else:
        enqueue(HISTORY, key, view)


def summaries(path):
    """Project just the selector fields. The large estimate table stays closed."""
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        return {
            key: (date, source or "practice", contract, score)
            for key, date, source, contract, score in db.execute(
                """SELECT id, json_extract(game, '$.date'), json_extract(game, '$.source'),
                   json_extract(game, '$.contract'), json_extract(game, '$.scores[0]')
                   FROM deals ORDER BY rowid DESC"""
            )
        }


def _read(db, key=None, *, human_only=False):
    """Overlay per-turn checkpoints on any older inline estimates, without migration."""
    games = {}
    where, args = (" WHERE id=?", (key,)) if key is not None else ("", ())
    for deal, game, results in db.execute(
        "SELECT id, game, results FROM deals" + where + " ORDER BY rowid DESC", args
    ):
        data = json.loads(game)
        data.setdefault("source", "practice")
        if human_only:
            data.pop("others", None)
        elif "others" in data:
            data["others"] = {int(p): rows for p, rows in data["others"].items()}
        games[deal] = data, json.loads(results)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='estimates'").fetchone():
        return games

    if human_only:
        where += " AND seat=0" if where else " WHERE seat=0"
    for deal, seat, turn, fixed, result in db.execute(
        "SELECT id, seat, turn, fixed, result FROM estimates"
        + where
        + " ORDER BY id, seat, turn, fixed",
        args,
    ):
        game, rows = games[deal]
        if seat:
            rows = game.setdefault("others", {}).setdefault(seat, [])
        if fixed:
            rows[turn]["fixed"] = json.loads(result)
        elif turn == len(rows):
            rows.append(json.loads(result))
        else:
            # Old forced moves were saved as placeholders with no estimate.
            rows[turn].update(json.loads(result))
    return games


def history(path, *, human_only=False):
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        return _read(db, human_only=human_only)


def load_deal(path, key, *, human_only=False):
    """Read one snapshot and its estimates in a single consistent transaction."""
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        return _read(db, key, human_only=human_only)[key]


def status(path, key=None):
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone():
            return {}
        if key is not None:
            return dict(db.execute("SELECT id, state FROM jobs WHERE id=?", (key,)))
        return dict(db.execute("SELECT id, state FROM jobs"))


def _next(db):
    job = db.execute(
        "SELECT id FROM jobs WHERE state='queued' ORDER BY rowid LIMIT 1"
    ).fetchone()
    return job[0] if job else None


def _claim(db, key, pid):
    db.execute("UPDATE jobs SET state='running', pid=? WHERE id=?", (pid, key))


def _start(db, path):
    running = db.execute("SELECT id, pid FROM jobs WHERE state='running'").fetchone()
    if running:
        key, pid = running
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            db.execute("UPDATE jobs SET state='queued', pid=NULL WHERE id=?", (key,))
        else:
            return
    key = _next(db)
    if key is not None:
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "practice_review", str(Path(path).resolve())],
                cwd=Path(__file__).parent,
                env=dict(os.environ, RAYON_NUM_THREADS="1"),
            )
        except OSError as exc:
            # Preserve the just-archived deal even if Python cannot be started.
            db.execute("UPDATE jobs SET state=? WHERE id=?", (f"error: {exc}", key))
            return
        _claim(db, key, proc.pid)
        # Reap the child without tying the request or the worker to a UI session.
        threading.Thread(target=proc.wait, daemon=True).start()


def enqueue(path, key, view, picks=()):
    """Insert once. Repeated UI renders never rerun a completed or failed job."""
    game = _snapshot(view, picks)
    with _write(path) as db:
        _insert(db, key, game)
        db.execute("INSERT OR IGNORE INTO jobs(id,state) VALUES(?, 'queued')", (key,))
        _start(db, path)


def resume(path, keys):
    """Retry explicit jobs and restart interrupted workers, including on startup."""
    if not Path(path).exists():
        return
    with _write(path) as db:
        db.executemany(
            """INSERT INTO jobs(id,state) SELECT id, 'queued' FROM deals WHERE id=?
            ON CONFLICT(id) DO UPDATE SET state='queued',pid=NULL
            WHERE state LIKE 'error:%'""",
            ((key,) for key in keys),
        )
        _start(db, path)


def _worker(path):
    pid = os.getpid()
    # The parent commits the PID under a write lock after spawning us.
    with _write(path) as db:
        job = db.execute("SELECT id FROM jobs WHERE pid=?", (pid,)).fetchone()
    key = job[0] if job else None
    while key is not None:
        try:
            review_deal(path, key)
            state = "done"
        except Exception as exc:
            state = f"error: {type(exc).__name__}: {exc}"
        with _write(path) as db:
            db.execute("UPDATE jobs SET state=?,pid=NULL WHERE id=?", (state, key))
            key = _next(db)
            if key is not None:
                _claim(db, key, pid)


def bid_label(bid):
    name = bid["action"]
    if name.startswith("Abondance") or name == "Solo":
        return name + " " + (bid.get("trump") or "NT")
    return name


@dataclass
class Turn:
    label: str
    chosen: str | None
    context: str
    inputs: dict
    forced: bool = False
    actor: int = 0

    @property
    def card(self):
        return "trick" in self.inputs

    @property
    def seconds(self):
        if self.actor:
            return OPPONENT_CARD_SECONDS if self.card else OPPONENT_BID_SECONDS
        return CARD_SECONDS if self.card else BID_SECONDS


def _rotate(game, seat):
    """Put the actor at seat zero without adding any private facts to the prefix."""
    if seat not in (1, 2, 3) or not fixed_available(game):
        raise ValueError("Opponent review requires a complete deal")

    def rotate(p):
        return (int(p) - seat) % 4

    remaining = {rotate(p): cards for p, cards in (game.get("remaining") or {}).items()}
    declaration, exchange = game["declaration"], game["exchange"]
    exposed = {rotate(p): cards for p, cards in game.get("open", {}).items()}
    # A practice table omits the human's own exposed hand from its public map.
    if game["contract"] == "Miserie op tafel" and 0 in game["side"]:
        exposed[rotate(0)] = game["hand"]
    return dict(
        hand=remaining.get(0, []),
        dealer=rotate(game["dealer"]),
        turned=game["turned"],
        declaration=(declaration[0], rotate(declaration[1])) if declaration else None,
        contract=game["contract"],
        side=[rotate(p) for p in game.get("side", [])],
        trump=game.get("trump"),
        records=[(rotate(p), c) for p, c in game["records"]],
        bids=[(rotate(p), action, suit) for p, action, suit in game["bids"]],
        open=exposed,
        exchange=(exchange[0], rotate(exchange[1])) if exchange else None,
        refused=[(c, rotate(p)) for c, p in game["refused"]],
    )


def decisions(game, seat=0):
    """Recover one actor's hand and public prefix at each of their choices."""
    if seat:
        for turn in decisions(_rotate(game, seat)):
            yield replace(turn, actor=seat)
        return
    phase = game.get("phase", "Done")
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
    events = list(game["bids"])
    if phase == "Auction":
        events.append((0, None, None))
    for seat, name, suit in events:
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
                bid_label(bid) if name else None,
                context,
                dict(auction, bids=bids.copy(), phase="auction"),
                len(legal) == 1,
            )
        if name is None:
            return
        bids.append(bid)

    contract = game["contract"]
    partner = None
    if contract in ("Troel", "Troela"):
        partner = records[0][0] if records else game["leader"]
    spec = rules.resolve(bids, dealer, turned, declaration, caller, partner)
    if spec and spec["contract"] == "Vraag alleen" and spec["declarer"] == 0:
        yield Turn(
            "Unjoined Vraag",
            None if phase == "Alone" else contract,
            "Playing alone",
            dict(auction, bids=bids, phase="ask_alone"),
        )
    if contract == "Redeal" or phase == "Alone":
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
    if phase == "Play":
        records.append((0, None))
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
                if any(card[0] == trick[0][1][0] for card in remaining)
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
                ),
                forced,
            )
            if c is None:
                return
            remaining.remove(c)
        played.add(c)
        if i % 4 == 3:
            won[strategy.trick_winner(records[i - 3 : i + 1], trump)] += 1


def live_turn(view):
    """Build the pending human turn using the same public prefix as a replay."""
    if view["actor"] != 0 or view["phase"] not in ("Auction", "Alone", "Play"):
        raise ValueError("No human bidding or play decision is pending")
    return next(t for t in decisions(view) if t.chosen is None)


def search(turn, *, bid_seconds=None, card_seconds=None):
    seed = secrets.randbits(63)
    if turn.card:
        rows = strategy.recommend(
            **turn.inputs,
            samples=1,
            exhaust_candidates=turn.chosen is not None,
            time_budget_seconds=turn.seconds if card_seconds is None else card_seconds,
            seed=seed,
        )
    else:
        rows = strategy.auction_tree_advice(
            **turn.inputs,
            time_budget=turn.seconds if bid_seconds is None else bid_seconds,
            seed=seed,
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
    options = search(turn)
    result = compare(options, turn.chosen)
    result.update(options=options, seconds=turn.seconds, flag=False)
    if turn.forced:
        result["forced"] = True
    elif (
        not turn.actor and "fixed_hands" not in turn.inputs and result["gap"] >= MIN_GAP
    ):
        repeat = compare(search(turn), turn.chosen)
        result["repeat"] = repeat
        result["flag"] = repeat["best"] == result["best"] and repeat["gap"] >= MIN_GAP
    return result


def fixed_available(game):
    """A manual game that stopped early usually has no known opponent hands."""
    return game.get("remaining") is not None or len(game["records"]) == 52


def _fixed_turn(game, turn):
    # The archive has post-swap leftovers. Put back every card still held
    # at this decision, then undo the exchange for auction decisions only.
    hands = {int(p): set(h) for p, h in (game.get("remaining") or {}).items()}
    prefix = len(turn.inputs.get("played_records", ()))
    for p in range(4):
        hands.setdefault(p, set())
    for p, card in game["records"][prefix:]:
        hands[p].add(card)
    if not turn.card and game["exchange"]:
        wanted, owner = game["exchange"]
        dealer, turned = game["dealer"], game["turned"]
        hands[dealer].remove(wanted)
        hands[owner].remove(turned)
        hands[dealer].add(turned)
        hands[owner].add(wanted)
    fixed = {(p - turn.actor) % 4: sorted(cards) for p, cards in hands.items()}
    return replace(turn, inputs=dict(turn.inputs, fixed_hands=fixed))


def complete(game, results, seat=0):
    turns = list(decisions(game, seat))
    return len(turns) == len(results) and all(
        (not t.forced or "options" in r) and (not fixed_available(game) or "fixed" in r)
        for t, r in zip(turns, results)
    )


def all_complete(game, results):
    return complete(game, results) and (
        not fixed_available(game)
        or all(complete(game, game.get("others", {}).get(p, []), p) for p in (1, 2, 3))
    )


def _updates(game, seat, results):
    """Yield each missing estimate independently, including old forced placeholders."""
    for i, turn in enumerate(decisions(game, seat)):
        prior = results[i] if i < len(results) else {}
        if not prior or (turn.forced and "options" not in prior):
            yield i, False, review(turn)
        if fixed_available(game) and "fixed" not in prior:
            yield i, True, review(_fixed_turn(game, turn))


def review_deal(path, key):
    """Finish human estimates first. Hold a write lock only to save a checkpoint."""
    with _write(path) as db:
        game, human = _read(db, key)[key]
    with closing(sqlite3.connect(path)) as db:
        for seat in range(4) if fixed_available(game) else (0,):
            prior = game.get("others", {}).get(seat, []) if seat else human
            for index, fixed, result in _updates(game, seat, prior):
                with db:
                    inserted = db.execute(
                        """INSERT INTO estimates(id, seat, turn, fixed, result)
                           VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                        (key, seat, index, fixed, json.dumps(result)),
                    )
                    if not inserted.rowcount:
                        # Another reviewer already reached this decision.
                        return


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
    _worker(Path(sys.argv[1]))
