"""Durable review snapshots and immutable per-decision SQLite checkpoints."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path


def snapshot(view, picks):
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
def write(path):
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


def insert(db, key, game):
    db.execute(
        "INSERT OR IGNORE INTO deals(id, game, results) VALUES(?, ?, '[]')",
        (key, game),
    )


def save(path, key, view, picks=()):
    game = snapshot(view, picks)
    with write(path) as db:
        insert(db, key, game)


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


def _read(db, key=None, *, human_only=False, patterns=False):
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
        rows = json.loads(results)
        if patterns:
            # Older archives embed both views in each human row.
            for row in rows:
                for field in ("options", "fixed"):
                    if field in row:
                        row[field] = None
        games[deal] = data, rows
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='estimates'").fetchone():
        return games

    if human_only:
        where += " AND seat=0" if where else " WHERE seat=0"
    # Patterns need the presence of options and hindsight for progress,
    # never their values. Avoid even parsing a fixed-deal checkpoint.
    result_sql = (
        "CASE WHEN fixed THEN 'null' ELSE json_replace(result, '$.options', NULL) END"
        if patterns
        else "result"
    )
    for deal, seat, turn, fixed, result in db.execute(
        f"SELECT id, seat, turn, fixed, {result_sql} FROM estimates"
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


def _load(path, key=None, *, human_only=False, patterns=False):
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        return _read(db, key, human_only=human_only, patterns=patterns)


def pattern_history(path, key=None):
    """Human coaching and completion only. Options and fixed values are omitted."""
    return _load(path, key, human_only=True, patterns=True)


def history(path, *, human_only=False):
    return _load(path, human_only=human_only)


def load_deal(path, key, *, human_only=False):
    """Read one snapshot and its estimates in a single consistent transaction."""
    return _load(path, key, human_only=human_only)[key]


def status(path, key=None):
    if not Path(path).exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone():
            return {}
        if key is not None:
            return dict(db.execute("SELECT id, state FROM jobs WHERE id=?", (key,)))
        return dict(db.execute("SELECT id, state FROM jobs"))


def checkpoint(path, key, updates):
    """Read legacy or current data, then commit each new estimate independently."""
    with write(path) as db:
        game, human = _read(db, key)[key]
    with closing(sqlite3.connect(path)) as db:
        for seat, index, fixed, result in updates(game, human):
            with db:
                inserted = db.execute(
                    """INSERT INTO estimates(id, seat, turn, fixed, result)
                       VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                    (key, seat, index, fixed, json.dumps(result)),
                )
                if not inserted.rowcount:
                    # Another reviewer already reached this decision.
                    return
